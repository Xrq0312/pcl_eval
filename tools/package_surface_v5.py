"""Archive compact, hash-checked v5 research evidence without raw point clouds."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import shutil

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path('results/surface_refine_v5'))
    p.add_argument('--output',type=Path,default=Path('docs/artifacts/surface_refine_v5'));a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    expected={'controlled':360,'train_reference':70,'train_b2_lm':140,'test_reference':135,'test_b2_lm':90};cases=[]
    for phase,count in expected.items():
        files=sorted((a.root/phase).glob('seed_*/*/scene_*/run.json'))
        if len(files)!=count:raise ValueError('Incomplete '+phase)
        for f in files:
            run=json.loads(f.read_text());fp=run['fingerprint'];parts=f.relative_to(a.root/phase).parts
            cases.append({'phase':phase,'seed':parts[0],'method':parts[1],'sample':parts[2],
                'input_sha256':fp['input'],'candidate_sha256':fp.get('candidate_file','generated_from_fixed_input'),
                'label_csv_sha256':run['prediction_csv_sha256'],'model_csv_sha256':run['model_csv_sha256'],
                'reference_byte_identical':run.get('reference_byte_identical')})
    if not all(r['reference_byte_identical'] for r in cases if r['phase'] in ('controlled','train_b2_lm','test_b2_lm') and r['method']=='control'):
        raise ValueError('Baseline replay changed')
    for name,count in [('validation_legality.json',360),('train_legality.json',140),('test_legality.json',90)]:
        rows=json.loads((a.root/name).read_text())
        if len(rows)!=count or any(r['illegal_support'] or r['illegal_domain'] or r['count_errors'] or r['rmse_error']>1e-9 for r in rows):raise ValueError('Support invariant failed')
    freeze=json.loads((a.root/'test_freeze.json').read_text())
    for path,value in freeze['source_sha256'].items():
        if sha(path)!=value:raise ValueError('Post-freeze source changed: '+path)
    mappings={p.name:p for p in (a.root/'report').iterdir() if p.is_file()}
    for name in ['selection_root_cause.json','synthetic_fit_cases.json','test_freeze.json','development_done.json',
                 'generation_invariance.json','gt_sources_verified.json','validation_legality.json','train_legality.json','test_legality.json',
                 'final_ctest.log','python_tests.log']:
        mappings[name]=a.root/name
    mappings['frozen_sources.json']=a.root/'controlled/frozen_sources.json'
    for phase in ['train_reference','train_b2_lm','test_reference','test_b2_lm']:
        path=a.root/phase/('dataset_plan.json' if phase in ['train_reference','test_reference'] else 'frozen_sources.json')
        mappings[phase+'_'+path.name]=path
    for path in (a.root/'references').glob('*manifest.json'):mappings['reference_'+path.name]=path
    for name,path in mappings.items():shutil.copyfile(path,a.output/name)
    with (a.output/'formal_cases.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(cases[0]));w.writeheader();w.writerows(cases)
    # Preserve the exact candidate decision/update trace for the two focus faces' scene.
    traces={}
    for path in sorted((a.root/'controlled').glob('seed_*/*/scene_000065/out_primitives.json')):
        meta=json.loads(path.read_text());traces[str(path.parent.relative_to(a.root/'controlled'))]=meta['diagnostics']['candidate_audit']
    with gzip.GzipFile(filename=str(a.output/'focus_candidate_traces.json.gz'),mode='wb',mtime=0) as f:f.write(json.dumps(traces,separators=(',',':')).encode())
    sources=[Path(p) for p in ['src/primitive_pipeline.cpp','src/surface_refinement.inc','src/surface_geometric_v5.inc',
        'src/surface_competition_v5.inc','src/main.cpp','include/pcl_eval/primitive_pipeline.hpp','include/pcl_eval/cloud_io.hpp',
        'CMakeLists.txt','tests/test_surface_v5.cpp','tools/package_surface_v5.py','datasets/abc_geometry_v3_manifest.json',
        'README.md','docs/PROJECT_ALGORITHM_SUMMARY.md','docs/SURFACE_REFINE_V5_REVIEW.md','docs/SURFACE_REFINE_V5_REFERENCES.md']]
    sources+=sorted(Path('tools').glob('*surface_v5*.py'))+sorted(Path('configs').glob('surface_refine_v5*.json'))
    evidence=[p for p in a.output.iterdir() if p.name!='manifest.json']
    manifest={'base_commit':'3317486da962ba48ce9c8ceda7f0e3a42a7d3d5a','formal_case_runs':len(cases),
        'unique_abc_scenes':100,'large_visible_face_instances':167,'synthetic_clouds':54,'synthetic_fitting_records':216,
        'acceptance':'Correct type, coverage>=.95 and purity>=.95. GT only in offline evaluation/attribution.',
        'result':'No new production profile promoted; preserve v4. B2-LM remains an opt-in research branch with paired gains and regressions.',
        'sources_sha256':{str(p):sha(p) for p in sources},'evidence_sha256':{p.name:sha(p) for p in evidence}}
    (a.output/'manifest.json').write_text(json.dumps(manifest,indent=2));print('Packaged',len(evidence),'files;',len(cases),'formal scene/method/seed runs; 100 distinct ABC scenes.')
if __name__=='__main__':main()
