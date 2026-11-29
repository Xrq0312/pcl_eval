"""Run the frozen v3 large-surface protocol serially on validation15."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol', type=Path, default=Path('configs/v3_surface_benchmark.json'))
    parser.add_argument('--output', type=Path, default=Path('results/v3_surface_lab/validation'))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    protocol = json.loads(args.protocol.read_text(encoding='utf-8'))
    if protocol['evaluation_split'] != 'validation':
        raise ValueError('This frozen experiment does not consume test15')
    samples = root/'results/abc_geometry_v3_algorithm/validation_samples'
    manifest = json.loads((root/protocol['dataset_manifest']).read_text(encoding='utf-8'))
    expected = sorted(s['scene_id'] for s in manifest['scenes'] if s['split']=='validation')
    actual = sorted(p.name for p in samples.iterdir() if p.is_dir() and (p/'gt_labels.csv').exists())
    if actual != expected or len(expected)!=15: raise ValueError('validation sample IDs differ from manifest')
    for scene in expected:
        metadata = json.loads((samples/scene/'metadata.json').read_text(encoding='utf-8'))
        if metadata['resolution'] != [1024,1024]:
            raise ValueError('The frozen face-size bins require 1024x1024 inputs')
    args.output.mkdir(parents=True, exist_ok=True)
    variants = [
        ('native_common', 'joint_opt,'+protocol['native_stage'], protocol['native_distance_ratio'], protocol['common_min_points'], True),
        ('native_legacy_frontend', protocol['native_stage'], protocol['native_distance_ratio'], protocol['legacy_min_points'], False),
        ('cgal_matched', 'cgal', protocol['cgal_matched_distance_ratio'], protocol['common_min_points'], True),
        ('cgal_tuned', 'cgal', protocol['cgal_tuned_distance_ratio'], protocol['common_min_points'], True),
    ]
    commands = []
    for name, methods, distance, minimum, repaired in variants:
        command = [sys.executable, '-u', str(root/'tools/run_surface_benchmark.py'), '--samples', str(samples),
                   '--results', str(args.output/name), '--methods', methods, '--distance-ratio', str(distance),
                   '--min-points', str(minimum), '--seed', str(protocol['seed']), '--threads', str(protocol['threads']),
                   '--cluster-ratio', str(protocol['cgal_cluster_ratio']), '--probability', str(protocol['cgal_probability'])]
        if not repaired: command += ['--original-normals']
        commands.append({'name':name,'command':command})
    files = [args.protocol, root/protocol['dataset_manifest'], root/'src/primitive_pipeline.cpp',
             root/'src/surface_refinement.inc',root/'src/cgal_main.cpp', root/'include/pcl_eval/cloud_io.hpp',
             root/'build-native/Release/native_primitive_fit.exe',root/'build-native/Release/cgal_primitive_fit.exe']
    fingerprint = {'protocol':protocol,'samples':expected,'commands':commands,
                   'files':{str(path):hashlib.sha256(path.read_bytes()).hexdigest() for path in files}}
    (args.output/'experiment_fingerprint.json').write_text(json.dumps(fingerprint,indent=2),encoding='utf-8')
    with (args.output/'experiment.log').open('a',encoding='utf-8',buffering=1) as log:
        for variant in commands:
            print('RUN '+variant['name'],file=log,flush=True)
            subprocess.run(variant['command'],cwd=root,stdout=log,stderr=subprocess.STDOUT,check=True)
    print('FROZEN VALIDATION COMPARISON COMPLETE')


if __name__=='__main__': main()
