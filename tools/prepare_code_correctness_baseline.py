"""Materialize exact committed sources for the review's before/after tests."""
import hashlib,json,subprocess
from pathlib import Path
BASE='34c22ba'
def main():
    git=['git','-c','safe.directory='+Path.cwd().as_posix()];root=Path('results/code_correctness_review/baseline');root.mkdir(parents=True,exist_ok=True)
    files=subprocess.check_output(git+['ls-tree','-r','--name-only',BASE,'src','include']).decode().splitlines();manifest={}
    for name in files:
        if not (name.endswith('.inc') or name.endswith('.hpp') or name=='src/primitive_pipeline.cpp'):continue
        data=subprocess.check_output(git+['show',BASE+':'+name]);target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data);manifest[name]=hashlib.sha256(data).hexdigest()
    (root/'manifest.json').write_text(json.dumps(dict(commit=BASE,sources=manifest),indent=2));print('Prepared exact baseline',BASE,len(manifest),'files')
if __name__=='__main__':main()
