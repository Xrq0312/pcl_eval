"""Freeze exact committed programs and the original paired regression protocol."""
import hashlib,json,shutil,subprocess
from pathlib import Path
BASE=Path('results/correctness_regression');ROOT=Path.cwd()
COMMITS={'before':'34c22ba','after':'0f64efe4803278e8bec1e8a68d5df2bb59ce2a21'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def git(*args):return subprocess.check_output(['git','-c','safe.directory='+ROOT.as_posix(),*args])
def main():
    BASE.mkdir(parents=True,exist_ok=True);commits={k:git('rev-parse',v).decode().strip() for k,v in COMMITS.items()};sources={}
    for version,commit in commits.items():
        files=git('ls-tree','-r','--name-only',commit,'src','include','tests','third_party','CMakeLists.txt').decode().splitlines();source=BASE/version/'source';manifest={}
        for name in files:
            p=source/name;p.parent.mkdir(parents=True,exist_ok=True);data=git('show',commit+':'+name);p.write_bytes(data);manifest[name]=hashlib.sha256(data).hexdigest()
        (BASE/version/'sources.json').write_text(json.dumps(manifest,indent=2));sources[version]=dict(commit=commit,source=str(source),manifest_sha256=sha(BASE/version/'sources.json'))
    # Fixed executable already built for the isolated correctness commit.
    proven=json.loads(Path('docs/artifacts/code_correctness_review/provenance.json').read_text());exe=Path('build-native/Release/native_primitive_fit.exe')
    assert sha(exe)==proven['executables']['native_primitive_fit.exe']
    for name,h in proven['fixed_sources'].items():
        if name.startswith(('src/','include/')):assert sha(Path(name))==h,name
    dest=BASE/'after/bin/native_primitive_fit.exe';dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(exe,dest);sources['after']['exe']=str(dest);sources['after']['exe_sha256']=sha(dest);sources['after']['provenance']='docs/artifacts/code_correctness_review/provenance.json'
    before=BASE/'before/bin/native_primitive_fit.exe';sources['before']['exe']=str(before)
    failed=json.loads(Path('results/surface_refine_v8/diagnosis_attribution.json').read_text());focus=json.loads(Path('results/surface_refine_v8/stage_attribution.json').read_text())['stages']
    assert len(failed)==41 and len(focus)==54
    failed_records=[dict(sample=Path(r['sample']).name,seed=r['seed'],gt=r['gt'],type=r['type']) for r in failed]
    selected=sorted({(r['sample'],r['seed']) for r in failed_records}|{(r['sample'],r['seed']) for r in focus})
    selection=dict(original_failed_faces=failed_records,original_focus_records=[dict(sample=r['sample'],seed=r['seed'],original_method=r['method']) for r in focus],unique_scene_seed=[dict(sample=s,seed=k) for s,k in selected],profiles=['v4','lm'],rule='All 95 original records retained as lineage; duplicate scene/seed records evaluated once per current profile, no experimental type/joint flags.')
    (BASE/'selection.json').write_text(json.dumps(selection,indent=2))
    protocol=json.loads(Path('configs/surface_refine_v8_final.json').read_text());protocol['commits']=commits;protocol['profiles']={m:protocol['variants'][m] for m in ['v4','lm']};protocol.pop('variants');protocol['scope']='A: frozen accepted candidates,100 scenes,3 seeds,2 profiles,2 commits. B: full generation on selected original failure/focus union, both profiles and commits. No production changes.'
    (BASE/'protocol.json').write_text(json.dumps(protocol,indent=2));(BASE/'programs.json').write_text(json.dumps(sources,indent=2))
    audit=[]
    for name in ['r1_regression','independent/predictions']:
        root=Path('results/surface_refine_v8')/name;frozen=json.loads((root/'frozen_sources.json').read_text());mismatch=[]
        for path,h in frozen.items():
            normalized=path.replace('\\','/')
            if normalized.startswith(('src/','include/')) and normalized in json.loads((BASE/'before/sources.json').read_text()):
                original=git('show',commits['before']+':'+normalized).replace(b'\r\n',b'\n')
                # Historical snapshots retain native newlines; compare normalized
                # actual bytes, not only hashes with platform line-ending noise.
                import zipfile
                with zipfile.ZipFile(root/'source_snapshot.zip') as z:data=z.read(normalized).replace(b'\r\n',b'\n')
                if data!=original:mismatch.append(normalized)
        audit.append(dict(root=str(root),source_mismatches=mismatch,eligible=False,reason='source mismatch' if mismatch else 'independent CAD input mismatch; no old100 runs'))
    (BASE/'baseline_reuse_audit.json').write_text(json.dumps(audit,indent=2));print('Frozen',commits,'B union',len(selected),'scene/seed pairs; fixed executable verified')
if __name__=='__main__':main()
