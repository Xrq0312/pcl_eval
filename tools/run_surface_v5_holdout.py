"""Wait for the recorded development decision, then run the frozen holdout diagnostic."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

def main():
    root=Path(__file__).resolve().parents[1];base=root/'results/surface_refine_v5'
    freeze=json.loads((base/'test_freeze.json').read_text())
    while not (base/'development_done.json').exists() or len(list((base/'test_reference').glob('seed_*/recommended/scene_*/run.json')))!=45:
        time.sleep(10)
    for path,expected in freeze['source_sha256'].items():
        if hashlib.sha256((root/path).read_bytes()).hexdigest()!=expected:raise ValueError('Frozen holdout source changed: '+path)
    command=[sys.executable,str(root/'tools/run_surface_v5.py'),'--output',str(base/'test_b2_lm'),
        '--samples',str(base/'test_samples'),'--reference',str(base/'test_reference'),
        '--variants','b2_lm,control','--workers','3']
    subprocess.run(command,cwd=root,check=True)
if __name__=='__main__':main()
