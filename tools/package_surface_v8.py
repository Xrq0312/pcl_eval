"""Validate completed matrices and archive sources, diagnostics and paired evidence."""
import gzip,hashlib,json,shutil,zipfile
from pathlib import Path
BASE=Path('results/surface_refine_v8');OUT=Path('docs/artifacts/surface_refine_v8')
def sha(data):return hashlib.sha256(data).hexdigest()
def main():
    matrices={'r1_regression':{'lm':300,'final':300},'r2_regression':{'axis':300},'r2_focus':{'lm':18,'types':18,'support':18,'joint':18,'faithful':18,'axis':18},'measurement_regression':{'measurement':300},'independent/predictions':{'v4':18,'lm':18,'measurement':18}}
    checks=[];inputs={};runs=[]
    for name,expected in matrices.items():
        root=BASE/name;files=sorted(root.glob('seed_*/*/scene_*/run.json'))
        counts={}
        for file in files:counts[file.parents[1].name]=counts.get(file.parents[1].name,0)+1
        for method,count in expected.items():
            if counts.get(method)!=count:raise ValueError(f'incomplete {name}/{method}: {counts.get(method)}/{count}')
        manifest=json.loads((root/'frozen_sources.json').read_text())
        with zipfile.ZipFile(root/'source_snapshot.zip') as archive:
            for path,h in manifest.items():
                if sha(archive.read(path.replace('\\','/')))!=h:raise ValueError('source snapshot mismatch '+path)
        for f in files:
            run=json.loads(f.read_text());fp=run['fingerprint'];key=(f.parent.name,f.parents[2].name);identity=(fp['input'],fp['pixels'],fp['candidates'])
            if key in inputs and inputs[key]!=identity:raise ValueError('accepted/input mismatch '+str(key))
            inputs[key]=identity
            if fp['sources']!=manifest:raise ValueError('run source mismatch '+str(f))
            runs.append(dict(path=str(f),**run))
        checks.append(dict(matrix=name,completed=len(files),method_counts=counts,required_complete_profiles=expected,source_snapshot_verified=True))
    OUT.mkdir(parents=True,exist_ok=True)
    for folder in ['r1_report','r2_report','r2_focus_report','measurement_report','independent_report']:
        for p in (BASE/folder).iterdir():
            if p.name=='summary.json':shutil.copyfile(p,OUT/(folder+'_summary.json'))
            elif p.name in ['faces.json.gz','paired_faces.json.gz','run_fingerprints.json.gz']:shutil.copyfile(p,OUT/(folder+'_'+p.name))
    for name in ['fit_accuracy','diagnosis_attribution','stage_attribution','memory','input_sha256','measurement_consistency','measurement_input_confidence','independent_input_confidence','fitter_run_fingerprint','final_replay_checks','final_parameter_replay','candidate_attribution','independent/final_freeze','independent/manifest','independent/generation']:
        p=BASE/(name+'.json')
        if not p.exists():raise ValueError('missing '+str(p))
        with gzip.open(OUT/(name.replace('/','_')+'.json.gz'),'wt',encoding='utf-8') as out:out.write(p.read_text())
    with zipfile.ZipFile(OUT/'source_snapshots.zip','w',zipfile.ZIP_DEFLATED) as out:
        for name in matrices:
            with zipfile.ZipFile(BASE/name/'source_snapshot.zip') as archive:
                for entry in archive.infolist():
                    if not entry.filename.endswith('.exe'):out.writestr(name+'/'+entry.filename,archive.read(entry))
        for p in sorted(Path('tools').glob('*v8*.py')):out.write(p,'final_tools/'+p.name)
        for p in sorted(Path('tests').glob('*v8*')):out.write(p,'final_tests/'+p.name)
    with gzip.open(OUT/'fit_inputs.json.gz','wt') as out:out.write((BASE/'fit_jobs.json').read_text())
    with gzip.open(OUT/'fits_final.json.gz','wt') as out:out.write((BASE/'fits_final.json').read_text())
    with zipfile.ZipFile(OUT/'evaluation_drivers.zip','w',zipfile.ZIP_DEFLATED) as out:
        for name in matrices:
            for pattern in ['runtime_driver*.json','*reader_change.json','stopping_decision.json']:
                for p in (BASE/name).glob(pattern):out.write(p,name+'/'+p.name)
        for p in Path('tools').glob('*v8*resume*.py'):out.write(p,p.name)
    shutil.copyfile(BASE/'references/nist.zip',OUT/'nist_reference_pairs.zip')
    sources={p.name:dict(sha256=sha(p.read_bytes()),bytes=p.stat().st_size) for p in (BASE/'references').iterdir() if p.is_file()};(OUT/'reference_sources.json').write_text(json.dumps(sources,indent=2))
    shutil.copyfile(BASE/'ctest_final.log',OUT/'ctest_final.log')
    (OUT/'checks.json').write_text(json.dumps(dict(matrices=checks,identical_input_seed_groups=len(inputs),baseline_byte_identical=sum(r.get('baseline_byte_identical') is True for r in runs)),indent=2))
    # Preserve evidence hashes across Windows/Linux checkouts; local attributes
    # force LF for these text artifacts while scientific source ZIPs stay exact.
    for p in OUT.iterdir():
        if p.is_file() and (p.suffix in ('.json','.log','.md') or p.name=='.gitattributes'):
            p.write_bytes(p.read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8'))
    (OUT/'sha256.json').write_bytes(json.dumps({p.name:sha(p.read_bytes()) for p in OUT.iterdir() if p.is_file() and p.name!='sha256.json'},indent=2).encode('utf-8'));print('Packaged detections',len(runs))
if __name__=='__main__':main()
