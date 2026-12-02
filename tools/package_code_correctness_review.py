"""Package reproducible correctness checks, not segmentation research scores."""
import hashlib,json,shutil
from pathlib import Path
BASE=Path('results/code_correctness_review');OUT=Path('docs/artifacts/code_correctness_review')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    for name in ['before.log','after.log','ctest.log','scene_checks.json']:
        p=BASE/name;assert p.exists(),p;(OUT/name).write_bytes(p.read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8'))
    assert 'FAILED 9 / 10' in (OUT/'before.log').read_text();assert 'FAILED 0 / 10' in (OUT/'after.log').read_text()
    assert '100% tests passed' in (OUT/'ctest.log').read_text()
    scenes=json.loads((OUT/'scene_checks.json').read_text());assert len(scenes)==24 and all(r['consistent'] for r in scenes)
    exe=Path('build-native/Release/native_primitive_fit.exe');assert all(r['executable_sha256']==sha(exe) for r in scenes)
    files=[Path('CMakeLists.txt'),Path('tests/test_code_correctness.cpp'),Path('tests/test_surface_invariants.cpp')]+list(Path('include/pcl_eval').glob('*.hpp'))+[Path('src/primitive_pipeline.cpp')]+list(Path('src').glob('*.inc'))+list(Path('tools').glob('*code_correctness*.py'))
    record=dict(base_commit='34c22ba',baseline_sources=json.loads((BASE/'baseline/manifest.json').read_text()),fixed_sources={p.as_posix():sha(p) for p in files},
        executables={p:sha(Path('build-native/Release')/p) for p in ['code_correctness_baseline.exe','code_correctness_tests.exe','native_primitive_fit.exe']},scope='10 before/after cases, full CTest, 24 input-only scene/seed/profile output checks; no GT or segmentation score selection')
    (OUT/'provenance.json').write_bytes(json.dumps(record,indent=2).encode('utf-8'))
    for p in OUT.iterdir():
        if p.suffix in ('.md','.json','.log') or p.name=='.gitattributes':p.write_bytes(p.read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8'))
    (OUT/'sha256.json').write_bytes(json.dumps({p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name!='sha256.json'},indent=2).encode('utf-8'));print('Packaged correctness evidence')
if __name__=='__main__':main()
