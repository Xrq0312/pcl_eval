"""Package integration acceptance separately from immutable round02/history evidence."""
import collections,csv,gzip,hashlib,json,shutil,subprocess,zipfile
from pathlib import Path
from round03_diagnostics import read_json,sha,write_text
BASE=Path('results/integration_round02_round03');OUT=Path('docs/artifacts/round03_integration')
ROOT=Path.cwd();GIT=['git','-c','safe.directory='+ROOT.as_posix()]
def gzcopy(a,b):
    with a.open('rb') as r,gzip.open(b,'wb') as w:shutil.copyfileobj(r,w)
def main():
    OUT.mkdir(exist_ok=True,parents=True)
    subprocess.run(GIT+['diff','--exit-code','0f64efe','--','src','include','configs','CMakeLists.txt'],check=True)
    for name,h in read_json(Path('docs/artifacts/correctness_regression/sha256.json')).items():
        if sha(Path('docs/artifacts/correctness_regression')/name)!=h:raise ValueError('Round02 changed')
    for name in ['normalized_attribution.json.gz','summary.json','formal_input_seal.json','producer_consistency.json','paired_faces.csv','stage_metrics.csv','failure_attribution.csv','attribution_report.md']:
        src=BASE/'formal'/name;dst=OUT/(name if name.endswith('.gz') or name.endswith('.md') or name=='summary.json' else name+'.gz')
        if dst.suffix=='.gz' and src.suffix!='.gz':gzcopy(src,dst)
        else:shutil.copyfile(src,dst)
    for src,name in [(BASE/'formal_summary/current_primary_failures.csv','current_primary_failures.csv.gz'),(BASE/'formal_summary/summary.json','failure_observations.json'),(BASE/'native_compatibility.json','native_compatibility.json'),(BASE/'corrected_round02/failure_attribution.json','corrected_round02_attribution.json.gz'),(BASE/'corrected_round02/failure_attribution.csv','corrected_round02_attribution.csv.gz'),(BASE/'inventory_before.json','inventory_before.json')]:
        if name.endswith('.gz'):gzcopy(src,OUT/name)
        else:shutil.copyfile(src,OUT/name)
    for name in ['round03_initial_tests.log','round03_tests.log','integration_tests.log','ctest.log','native_compat.log','history_recheck.log']:shutil.copyfile(BASE/name,OUT/name)
    with zipfile.ZipFile(OUT/'compatibility_manifest.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name in ['native_compat_plan.json','native_compat_sealed.json']:z.write(BASE/name,name)
    matrix=read_json(Path('docs/artifacts/round03/strategy_evidence.json'));fields=['strategy','topic','confirmed_problems','source_locations','trigger_conditions','historical_experiments_and_negative_results','existing_mechanisms','unresolved_questions','evidence_strength','independent_experiment','controls_and_acceptance','interactions','evidence_files','requires_round02']
    assert [r['strategy'] for r in matrix]==list('ABCDEFGHI')
    assert all(all(r.get(k) for k in fields) for r in matrix)
    rows=list(csv.DictReader((BASE/'formal/paired_faces.csv').open(encoding='utf-8-sig')));assert len(rows)==1020 and all(r['status']=='paired' for r in rows)
    formal=read_json(BASE/'formal/normalized_attribution.json.gz');assert len(formal['records'])==2040
    prior=read_json(BASE/'corrected_round02/failure_attribution.json');assert len(prior)==16 and all(r['support_prior_before']==0 and r['support_prior_after']==0 for r in prior)
    compat=read_json(BASE/'native_compatibility.json');assert compat['runs']==24 and compat['compared_face_records']==176
    for name in ['round03_tests.log','integration_tests.log']:assert (BASE/name).read_text().rstrip().endswith('OK')
    assert '100% tests passed' in (BASE/'ctest.log').read_text()
    scripts=[Path('tools/round03_diagnostics.py'),Path('tools/round03_native_outputs.py'),Path('tools/round03_round02_archive.py'),Path('tools/check_round03_round02_compatibility.py'),Path('tools/summarize_round03_formal.py'),Path('tools/write_round03_integration.py'),Path('tools/package_round03_integration.py'),Path('tools/test_round03_diagnostics.py'),Path('tools/test_round03_integration.py'),Path('tools/attribute_correctness_regression.py')]
    verification=dict(round02_commit='a34f06a6235c42180401578fd59cd95d486698f0',round03_commit='56fafb174557c72a958ea75deb28a07857f607fa',common_base='0f64efe4803278e8bec1e8a68d5df2bb59ce2a21',merge_commit=subprocess.check_output(GIT+['rev-parse','58ce788']).decode().strip(),branch='codex/integrate-round02-round03',round02_evidence_admitted=True,complete100_detection_quality_accepted=False,missing_A_scene_seed=236,text_conflicts=0,production_diff_empty=True,formal_runs=428,face_records=2040,paired_faces=1020,current_primary_failures=107,python_tests=dict(diagnostics=28,integration=8),ctest_passed=9,native_compat_runs=24,native_compat_face_records=176,strategy_matrix=dict(entries=9,required_nonempty_fields=14,complete=True),causal_correction='joint_support_prior is zero; stale counts do not establish an active support-prior cause',source_sha256={p.as_posix():sha(p) for p in scripts})
    write_text(OUT/'verification.json',json.dumps(verification,ensure_ascii=False,indent=2)+'\n')
    for p in OUT.iterdir():
        if p.suffix in ('.json','.log','.md') or p.name=='.gitattributes':p.write_bytes(p.read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8'))
    write_text(OUT/'sha256.json',json.dumps({p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name!='sha256.json'},indent=2)+'\n')
    print('Packaged formal integration:428 runs,2040 records,1020 pairs; production unchanged')
if __name__=='__main__':main()
