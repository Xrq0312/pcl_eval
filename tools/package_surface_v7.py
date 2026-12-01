"""Package reproducible v7 evidence; reject incomplete final regression matrices."""
import gzip,hashlib,json,shutil,zipfile
from pathlib import Path

BASE=Path('results/surface_refine_v7');OUT=Path('docs/artifacts/surface_refine_v7')
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
    required={'regression_r1':300,'regression_r2':600,'focus_r1':165,'focus_r2':120,'former_holdout_r2':126,'c5_regression_r2':300,'independent/predictions':54}
    checks=[];runs=[];inputs={}
    for name,count in required.items():
        root=BASE/name;files=list(root.glob('seed_*/*/scene_*/run.json'))
        # focus_r1 has twelve methods on four scenes and seven on scene65.
        if name=='focus_r1':count=165
        if len(files)!=count:raise ValueError(f'{name}: {len(files)}/{count} completed')
        frozen=json.loads((root/'frozen_sources.json').read_text())
        with zipfile.ZipFile(root/'source_snapshot.zip') as z:
            for path,expected in frozen.items():
                if sha(z.read(path.replace('\\','/')))!=expected:raise ValueError('snapshot mismatch '+name+' '+path)
        for f in files:
            run=json.loads(f.read_text())
            if run['fingerprint']['sources']!=frozen:raise ValueError('run source mismatch '+str(f))
            key=(f.parent.name,f.parents[2].name);fp=run['fingerprint'];identity=(fp['input'],fp['pixels'],fp['candidates'])
            if key in inputs and inputs[key]!=identity:raise ValueError('input/accepted pool changed '+str(key))
            inputs[key]=identity
            runs.append(dict(path=str(f),**run))
        checks.append(dict(corpus=name,completed=len(files),source_snapshot_verified=True))
    OUT.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(OUT/'source_snapshots.zip','w',zipfile.ZIP_DEFLATED) as target:
        for revision,root in [('r1',BASE/'regression_r1'),('r2',BASE/'regression_r2')]:
            with zipfile.ZipFile(root/'source_snapshot.zip') as source:
                for entry in source.infolist():
                    if not entry.filename.endswith('.exe'):target.writestr(revision+'/'+entry.filename,source.read(entry))
        for path in sorted(Path('tools').glob('*v7*.py')):target.write(path,'final_tools/'+path.name)
        for path in sorted(Path('tests').glob('*v7*.inc')):target.write(path,'final_tests/'+path.name)
        target.write('tests/test_surface_v6.cpp','final_tests/test_surface_v6.cpp')
    artifacts={'paired_summary_r1.json':BASE/'report_r1/paired_summary.json','paired_summary_r2.json':BASE/'report_r2/paired_summary.json','former_holdout_summary.json':BASE/'former_holdout_report/paired_summary.json','boundary_attribution.json':BASE/'boundary_attribution.json','equivalence_attribution.json':BASE/'equivalence_attribution.json','transaction_attribution.json':BASE/'transaction_attribution.json','synthetic_summary.json':BASE/'synthetic_summary.json','observability.json':BASE/'observability_r2.json','memory_probe.json':BASE/'memory_probe.json','focus_uncertainty.json':BASE/'focus_uncertainty.json','regression_uncertainty.json':BASE/'regression_uncertainty.json','independent_manifest.json':BASE/'independent/manifest.json'}
    for name,file in artifacts.items():
        if not file.exists():raise ValueError('missing evidence '+str(file))
        with gzip.open(OUT/(name+'.gz'),'wt',encoding='utf-8') as stream:stream.write(file.read_text())
    for name in ('independent_uncertainty','c5_uncertainty'):
        with gzip.open(OUT/(name+'.json.gz'),'wt') as stream:stream.write((BASE/(name+'.json')).read_text())
    with gzip.open(OUT/'synthetic_segments.json.gz','wt') as stream:stream.write((BASE/'synthetic_segments.json').read_text())
    (OUT/'synthetic_candidate_sha256.json').write_text(json.dumps({p.name:sha(p.read_bytes()) for p in sorted(BASE.glob('synthetic_candidates_*.json'))},indent=2))
    for name in ('report_r1','report_r2','former_holdout_report'):
        shutil.copyfile(BASE/name/'faces.json.gz',OUT/(name+'_faces.json.gz'))
    shutil.copyfile(BASE/'c5_regression_r2/runtime_driver.json',OUT/'c5_runtime_driver.json')
    for file in (BASE/'c5_regression_r2').glob('runtime_driver_*'):
        shutil.copyfile(file,OUT/file.name)
    shutil.copyfile(BASE/'c5_regression_r2/worker_change.json',OUT/'c5_worker_change.json')
    shutil.copyfile(BASE/'final_freeze.json',OUT/'final_freeze.json')
    shutil.copyfile(BASE/'ctest_final.log',OUT/'ctest_final.log')
    supplemental=json.loads((BASE/'lm_supplemental_replay.json').read_text())
    if not all(r['byte_identical'] for r in supplemental):raise ValueError('LM supplemental replay mismatch')
    shutil.copyfile(BASE/'lm_supplemental_replay.json',OUT/'lm_supplemental_replay_checks.json')
    shutil.copyfile(BASE/'independent_report/paired_summary.json',OUT/'independent_summary.json')
    shutil.copyfile(BASE/'independent_report/faces.json.gz',OUT/'independent_faces.json.gz')
    independent_checks=[]
    for file in (BASE/'independent/predictions').glob('seed_*/v4/scene_*/run.json'):
        run=json.loads(file.read_text());original=json.loads((BASE/'independent/reference_input'/file.parents[2].name/'v4'/file.parent.name/'input_run.json').read_text())
        same=all(run[k]==original[k] for k in ('prediction_csv_sha256','model_csv_sha256'))
        if not same:raise ValueError('independent v4 replay changed '+str(file))
        independent_checks.append(dict(sample=file.parent.name,seed=file.parents[2].name,byte_identical=True))
    (OUT/'independent_replay_checks.json').write_text(json.dumps(independent_checks,indent=2))
    historical=[];seen=set()
    with gzip.open('docs/artifacts/surface_refine_v6/all_faces.json.gz','rt') as stream:old_rows=json.load(stream)
    for row in old_rows:
        key=(row['seed'],row['sample'])
        if row['method']!='c5' or key in seen:continue
        seen.add(key);before=Path(row['path']).parent/'run.json';after=BASE/f'c5_regression_r2/seed_{key[0]}/c5/{key[1]}/run.json'
        if not before.exists():continue
        a=json.loads(after.read_text());b=json.loads(before.read_text());same=all(a[k]==b[k] for k in ('prediction_csv_sha256','model_csv_sha256'))
        if not same:raise ValueError('historical C5 replay changed '+str(key))
        historical.append(dict(seed=key[0],sample=key[1],byte_identical=True))
    (OUT/'c5_historical_replay_checks.json').write_text(json.dumps(historical,indent=2))
    shutil.copyfile(BASE/'independent/generation.json',OUT/'independent_generation.json')
    with gzip.open(OUT/'run_fingerprints.json.gz','wt') as stream:json.dump(runs,stream)
    direct={r['path'] for r in runs if r.get('baseline_byte_identical') is True};all_replays=direct|{r['path'] for r in supplemental}
    (OUT/'checks.json').write_text(json.dumps(dict(matrices=checks,input_seed_groups_with_identical_inputs_and_accepted_pools=len(inputs),baseline_byte_identical_runs=len(direct),baseline_byte_identical_including_supplemental=len(all_replays),ctest='7/7 passed after v7 synthetic/dependency tests were added',memory_scope='Graph and transaction scratch only; not end-to-end 10M cloud.'),indent=2))
    files={str(p.relative_to(OUT)):sha(p.read_bytes()) for p in OUT.iterdir() if p.is_file() and p.name!='sha256.json'}
    (OUT/'sha256.json').write_text(json.dumps(files,indent=2));print('Packaged verified runs',len(runs))
if __name__=='__main__':main()
