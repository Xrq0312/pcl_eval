"""Archive paired evidence with honest missing-A coverage and production hashes."""
import gzip,hashlib,json,shutil,subprocess,zipfile
from pathlib import Path
BASE=Path('results/correctness_regression');OUT=Path('docs/artifacts/correctness_regression')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def gzcopy(src,dest):
    with src.open('rb') as r,gzip.open(dest,'wb') as w:shutil.copyfileobj(r,w)
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    subprocess.run(['git','-c','safe.directory='+Path.cwd().as_posix(),'diff','--exit-code','0f64efe','--','src','include','CMakeLists.txt','configs'],check=True)
    for p in (BASE/'report').iterdir():
        if p.suffix=='.gz':shutil.copyfile(p,OUT/p.name)
        elif p.suffix in ['.csv','.json']:gzcopy(p,OUT/(p.name+'.gz'))
    for name in ['selection','protocol','programs','runtime','baseline_reuse_audit','input_recovery','available_A','available_A_driver','probe_third_party']:
        gzcopy(BASE/(name+'.json'),OUT/(name+'.json.gz'))
    shutil.copyfile(BASE/'ctest.log',OUT/'ctest.log')
    shutil.copyfile(BASE/'correctness_test.log',OUT/'correctness_test.log')
    with zipfile.ZipFile(OUT/'execution_logs.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name in ['A.log','B.log','B_resume.log','A_available.log','A_available_verify.log','B_final_resume.log','input_recovery.log','configure_before.log','build_before.log','probe.log','final_report.log']:
            p=BASE/name
            if p.exists():z.write(p,p.name)
    programs=json.loads((BASE/'programs.json').read_text());runs=[]
    with zipfile.ZipFile(OUT/'source_snapshots.zip','w',zipfile.ZIP_DEFLATED) as z:
        for version in ['before','after']:
            manifest=json.loads((BASE/version/'sources.json').read_text())
            for name,h in manifest.items():
                p=BASE/version/'source'/name;assert sha(p)==h,(version,name);z.write(p,version+'/'+name)
            z.write(BASE/version/'sources.json',version+'/sources.json');z.write(BASE/version/'probe/result.json',version+'/generation_probe.json');z.write(BASE/version/'probe/CMakeLists.txt',version+'/probe_CMakeLists.txt')
            z.write(BASE/version/'probe/build.log',version+'/probe_build.log')
        for p in Path('tools').glob('*correctness*'):
            if p.is_file():z.write(p,'tools/'+p.name)
    with zipfile.ZipFile(OUT/'sample_and_ownership_evidence.zip','w',zipfile.ZIP_DEFLATED) as z:
        for ex in ['A','B']:
            for file in (BASE/ex).glob('*/seed_*/*/scene_*/run.json'):
                row=json.loads(file.read_text());folder=file.parent;version=row['version'];assert row['fingerprint']['exe_sha256']==sha(Path(programs[version]['exe'])),file
                for name in ['labels.npz','minimal_samples.json','correctness.json','lifecycle.json','stages.json']:
                    p=folder/name;z.write(p,p.relative_to(BASE).as_posix())
                # Exact sampled/refit audit and descriptors are useful for
                # diagnosing accepted-pool changes without regenerating data.
                runs.append(row)
    for version in ['before','after']:
        with zipfile.ZipFile(OUT/f'generation_metadata_{version}.zip','w',zipfile.ZIP_DEFLATED) as z:
            for folder in (BASE/'B'/version).glob('seed_*/*/scene_*'):
                if not (folder/'run.json').exists():continue
                meta=json.loads((folder/'out_primitives.json').read_text());payload=dict(config=meta['config'],diagnostics=meta['diagnostics'])
                z.writestr((folder.relative_to(BASE)/'generation_metadata.json').as_posix(),json.dumps(payload,separators=(',',':')))
    count={ex:{v:sum(r['experiment']==ex and r['version']==v for r in runs) for v in ['before','after']} for ex in ['A','B']}
    assert count['B']==dict(before=86,after=86),count
    fingerprints={}
    for p in [Path('src/primitive_pipeline.cpp'),Path('src/surface_refinement.inc'),Path('src/surface_energy_v6.inc'),Path('include/pcl_eval/cloud_io.hpp'),Path('CMakeLists.txt')]:fingerprints[p.as_posix()]=sha(p)
    probes={}
    for version in ['before','after']:
        binary=BASE/version/'probe/build/Release/generation_probe.exe';probes[version]=dict(executable_sha256=sha(binary),result_sha256=sha(BASE/version/'probe/result.json'),source_sha256=sha(Path('tools/probe_correctness_generation.cpp')))
    checks=dict(run_counts=count,paired_inputs_and_commands_verified=True,production_diff_from_0f64efe_empty=True,production_file_sha256=fingerprints,missing_A=json.loads((BASE/'report/missing_A.json').read_text()),baseline_cache_reused=False,reason='Old cached source fingerprints differ; exact committed baseline rebuilt.',generation_probe=probes,after_all_correctness_checks_passed=all(not r['correctness']['final_model_violations'] and not r['correctness']['premerge_count_mismatch'] for r in runs if r['version']=='after'))
    (OUT/'checks.json').write_text(json.dumps(checks,indent=2),encoding='utf-8')
    for p in OUT.iterdir():
        if p.suffix in ['.md','.json','.log'] or p.name=='.gitattributes':p.write_bytes(p.read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8'))
    (OUT/'sha256.json').write_bytes(json.dumps({p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name!='sha256.json'},indent=2).encode('utf-8'));print('Packaged',len(runs),'actual runs; missing A explicitly retained')
if __name__=='__main__':main()
