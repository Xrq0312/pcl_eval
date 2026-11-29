"""Package compact v4 evidence without raw point clouds or prediction arrays."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import shutil

from run_surface_refine_ablation import sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('results/surface_refine_v4'))
    parser.add_argument('--output', type=Path, default=Path('docs/artifacts/surface_refine_v4'))
    args = parser.parse_args()
    report = args.root / 'final_report'
    args.output.mkdir(parents=True, exist_ok=True)
    verification = json.loads((args.root / 'final_verification/verification.json').read_text())
    if len(verification) != 60 or not all(r['identical'] and r['retained_candidate_index_bytes'] == 0 for r in verification):
        raise ValueError('Incomplete final storage/profile verification')
    legality = json.loads((args.root / 'recommended_support_legality.json').read_text())
    if len(legality) != 15 or any(r['illegal_support_points'] or r['support_count_mismatches'] for r in legality):
        raise ValueError('Final support invariant failed')
    pairs = json.loads((report / 'paired_faces.json').read_text())
    for profile, key in [('completeness', 'interactions/{seed}/guard_prior_connected'),
                         ('conservative', 'finite_safety/{seed}/safe_connectivity')]:
        rows = []
        for seed in (1337, 2027, 7331):
            for pair in pairs[key.format(seed=seed)]:
                row = {'seed': seed, 'sample': pair['sample'], 'gt': pair['gt'], 'type': pair['type']}
                for side in ('before', 'after'):
                    row.update({side + '_' + field: pair[side][field] for field in (
                        'gt_points', 'pred_points', 'coverage', 'purity', 'iou', 'correct_type', 'complete',
                        'typed_detected_iou_0_5', 'substantial_prediction_fragments', 'no_support',
                        'merged_with_other_gt')})
                row.update(coverage_change=pair['coverage_change'], purity_change=pair['purity_change'])
                rows.append(row)
        with (args.output / (profile + '_paired_faces.csv')).open('w', newline='', encoding='utf-8') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    with gzip.GzipFile(filename=str(args.output / 'all_paired_faces.json.gz'), mode='wb', mtime=0) as stream:
        stream.write(json.dumps(pairs, separators=(',', ':')).encode())
    mappings = {name: report / name for name in (
        'summary.csv', 'summary.json', 'stability.json', 'axis_regressions.json',
        'remaining_failures.json', 'frozen_source_checks.json', 'cases.png')}
    mappings.update({name: args.root / source for name, source in {
        'candidate_lifecycle.json': 'gt46_lifecycle_final.json',
        'candidate_competition.json': 'gt46_competition.json',
        'memory.json': 'memory.json', 'input_equivalence.json': 'input_equivalence.json',
        'storage_verification.json': 'final_verification/verification.json',
        'support_legality.json': 'recommended_support_legality.json',
        'ctest.log': 'final_ctest.log', 'python_tests.log': 'python_tests.log',
    }.items()})
    for name, path in mappings.items():
        shutil.copyfile(path, args.output / name)
    audit = args.root / 'audit_final/scene_000065'
    baseline = Path('results/v3_surface_lab/validation/native_common/surface_refine/scene_000065')
    audit_equivalence = {name: sha(audit / name) == sha(baseline / name)
                         for name in ('out_labels.csv', 'out_models.csv')}
    if not all(audit_equivalence.values()):
        raise ValueError('Auditing changed baseline output')
    sources = [Path(p) for p in ('src/main.cpp', 'src/primitive_pipeline.cpp', 'src/surface_refinement.inc',
               'include/pcl_eval/primitive_pipeline.hpp', 'include/pcl_eval/cloud_io.hpp',
               'tests/test_surface_invariants.cpp', 'tests/test_core.cpp', 'CMakeLists.txt',
               'tools/evaluate_large_surfaces.py', 'tools/run_surface_refine_ablation.py',
               'tools/report_surface_refine_v4.py', 'tools/audit_candidate_lifecycle.py',
               'tools/verify_surface_v4_profiles.py', 'tools/package_surface_v4_evidence.py')]
    sources += sorted(Path('configs').glob('surface_refine_v4*.json'))
    evidence = [p for p in args.output.iterdir() if p.name != 'manifest.json']
    manifest = {'baseline_commit': '7d6e4d37a7fafde42e3746554ec4d0dbd7f1e67f',
                'dataset': 'v3 validation15; 26 faces >= 50k points; test15 untouched',
                'acceptance': 'Correct type, coverage >= .95 and purity >= .95; original evaluator unchanged.',
                'audit_output_identical': audit_equivalence,
                'sources_sha256': {str(p): sha(p) for p in sources},
                'evidence_sha256': {p.name: sha(p) for p in evidence}}
    (args.output / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print('Packaged', len(evidence), 'evidence files and', len(pairs), 'paired methods/seeds.')


if __name__ == '__main__':
    main()
