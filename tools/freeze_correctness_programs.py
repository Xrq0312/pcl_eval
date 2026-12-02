"""Install frozen executables with identical, verified app-local runtime DLLs."""
import hashlib,json,shutil
from pathlib import Path
BASE=Path('results/correctness_regression')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=BASE/'programs.json';programs=json.loads(p.read_text());runtime={}
    for version in ['before','after']:
        source=BASE/'before/build/Release' if version=='before' else Path('build-native/Release');dest=BASE/version/'bin';dest.mkdir(exist_ok=True,parents=True)
        shutil.copy2(source/'native_primitive_fit.exe',dest/'native_primitive_fit.exe');runtime[version]={}
        for file in source.glob('*.dll'):shutil.copy2(file,dest/file.name);runtime[version][file.name]=sha(file)
        programs[version]['exe_sha256']=sha(dest/'native_primitive_fit.exe');programs[version]['manifest_sha256']=sha(BASE/version/'sources.json')
    assert runtime['before']==runtime['after'],'dynamic runtime differs'
    (BASE/'runtime.json').write_text(json.dumps(runtime,indent=2));p.write_text(json.dumps(programs,indent=2));print('Frozen programs and identical DLL runtime',len(runtime['after']))
if __name__=='__main__':main()
