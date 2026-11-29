"""Matched-input native/CGAL benchmark with content-validated run caches."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import evaluate as ev
from evaluate_large_surfaces import analyze_labels, summarize


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--methods', default='joint_opt,surface_split,surface_refine,surface_regions,cgal')
    parser.add_argument('--distance-ratio', type=float, default=0.005)
    parser.add_argument('--cluster-ratio', type=float, default=0.01)
    parser.add_argument('--probability', type=float, default=0.01)
    parser.add_argument('--min-points', type=int, default=1000)
    parser.add_argument('--seed', type=int, default=1337)
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--original-normals', action='store_true')
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--timeout', type=float, default=240)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    methods = args.methods.split(',')
    allowed = {'joint_opt','surface_split','surface_refine','surface_regions','cgal'}
    if any(method not in allowed for method in methods):
        parser.error('methods must be a comma-separated list of supported stages or cgal')
    samples = sorted(p for p in args.samples.iterdir() if p.is_dir() and (p/'gt_labels.csv').exists())
    if args.limit: samples = samples[:args.limit]
    if not samples: raise ValueError('empty sample set')
    executables = {method: root/'build-native/Release'/('cgal_primitive_fit.exe' if method == 'cgal' else 'native_primitive_fit.exe') for method in methods}
    code_files = [Path(__file__), root/'tools/evaluate.py', root/'tools/evaluate_large_surfaces.py']
    code_hashes = {str(p): sha(p) for p in code_files}
    exe_hashes = {method: sha(path) for method, path in executables.items()}
    summary, face_rows = {}, []
    args.results.mkdir(parents=True, exist_ok=True)
    # Deliberately serial: quality and algorithm timings are not collected while
    # different fitting methods contend for CPU in this runner.
    for method in methods:
        all_rows, sample_rows = [], []
        for sample in samples:
            metadata = json.loads((sample/'metadata.json').read_text(encoding='utf-8'))
            diagonal = metadata['bbox_diagonal']
            folder = args.results/method/sample.name
            folder.mkdir(parents=True, exist_ok=True)
            prefix = folder/'out'
            point_file = next(sample/name for name in ('points.ply','points.pcd','points.txt') if (sample/name).exists())
            command = [str(executables[method]), '--input', str(point_file.resolve()), '--output-prefix', str(prefix.resolve()),
                       '--distance', str(args.distance_ratio*diagonal), '--min-points', str(args.min_points),
                       '--threads', str(args.threads), '--seed', str(args.seed)]
            if (sample/'pixel_map.txt').exists(): command += ['--pixel-map', str((sample/'pixel_map.txt').resolve())]
            if not args.original_normals: command += ['--repair-invalid-normals']
            if method == 'cgal': command += ['--cluster-distance', str(args.cluster_ratio*diagonal), '--probability', str(args.probability)]
            else: command += ['--stage', method]
            inputs = {name: sha(sample/name) for name in (point_file.name,'metadata.json','gt_labels.csv','gt_primitives.json','pixel_map.txt') if (sample/name).exists()}
            fingerprint = {'command': command, 'exe_sha256': exe_hashes[method], 'inputs': inputs, 'evaluation_code': code_hashes}
            cache = folder/'run.json'
            previous = json.loads(cache.read_text(encoding='utf-8')) if cache.exists() else {}
            ready = (folder/'evaluation.json').exists() and (folder/'large_faces.json').exists() and previous.get('fingerprint') == fingerprint
            if not ready or args.force:
                start = time.perf_counter()
                with (folder/'fit.log').open('w', encoding='utf-8') as log:
                    subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=args.timeout)
                wall = time.perf_counter()-start
                evaluation = ev.evaluate_sample(str(sample), str(prefix), include_failure_attribution=False)
                gt, _, primitives = ev.load_gt(str(sample))
                _, _, predicted, meta = ev.load_pred(str(prefix))
                width, height = metadata['resolution']
                rows = analyze_labels(gt, predicted, {p['instance_id']:p['type'] for p in primitives}, ev.pred_type_of(meta,'final'), 10000*width*height/(1024*1024))
                rows = [{'sample':sample.name, 'method':method, **row} for row in rows]
                (folder/'large_faces.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
                (folder/'evaluation.json').write_text(json.dumps(evaluation, indent=2), encoding='utf-8')
                # Publish the fingerprint only after every result exists.
                cache.write_text(json.dumps({'fingerprint': fingerprint, 'wall_seconds': wall}, indent=2), encoding='utf-8')
            else:
                evaluation = json.loads((folder/'evaluation.json').read_text(encoding='utf-8'))
                rows = json.loads((folder/'large_faces.json').read_text(encoding='utf-8'))
                wall = previous['wall_seconds']
            all_rows.extend(rows)
            large = [r for r in rows if r['gt_points'] >= 50000]
            sample_rows.append({'sample':sample.name, **summarize(large), 'models':evaluation['final_instance']['num_pred'],
                                'algorithm_seconds':evaluation['timing_seconds']['total'], 'wall_seconds':wall,
                                'instance_precision':evaluation['final_instance']['detection_target_precision']})
            print(f"{method} {sample.name}: >=50k complete {sum(r['complete'] for r in large)}/{len(large)}", flush=True)
        summary[method] = {'samples': len(samples), 'overall_10k': summarize(all_rows),
            'primary_50k': summarize([r for r in all_rows if r['gt_points'] >= 50000]),
            'by_size': {name:summarize([r for r in all_rows if low <= r['gt_points'] < high])
                        for name, low, high in [('10k_50k',10000,50000),('50k_100k',50000,100000),('100k_plus',100000,float('inf'))]},
            'algorithm_seconds_median': float(np.median([r['algorithm_seconds'] for r in sample_rows])),
            'algorithm_seconds_mean': float(np.mean([r['algorithm_seconds'] for r in sample_rows])),
            'models_total':sum(r['models'] for r in sample_rows), 'sample_rows':sample_rows}
        face_rows.extend(all_rows)
        (args.results/'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    if face_rows:
        with (args.results/'faces.csv').open('w', newline='', encoding='utf-8') as stream:
            writer=csv.DictWriter(stream, fieldnames=list(face_rows[0])); writer.writeheader(); writer.writerows(face_rows)
    print(json.dumps({method:{'primary_50k':value['primary_50k'],'by_size':value['by_size'],
                            'algorithm_seconds_median':value['algorithm_seconds_median']} for method,value in summary.items()}, indent=2))


if __name__ == '__main__':
    main()
