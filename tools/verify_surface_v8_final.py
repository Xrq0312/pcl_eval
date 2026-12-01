"""Replay the frozen independent protocol after removing rejected production branches."""
import concurrent.futures,hashlib,json,subprocess,time
from pathlib import Path
BASE=Path('results/surface_refine_v8');ROOT=Path.cwd()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    root=BASE/'independent/predictions';out=BASE/'final_replay';out.mkdir(exist_ok=True);rows=[]
    # The replay is a code-cleanup equivalence check, never another independent
    # selection opportunity. All flags and numerical decisions stay frozen.
    deadline=time.monotonic()+7200
    while len(list(root.glob('seed_*/*/scene_*/run.json')))<54:
        if time.monotonic()>deadline:raise TimeoutError('independent runs incomplete')
        time.sleep(2)
    def run(file):
        previous=json.loads(file.read_text());parts=file.relative_to(root).parts;folder=out.joinpath(*parts[:-1]);folder.mkdir(parents=True,exist_ok=True);marker=folder/'check.json'
        if marker.exists():return json.loads(marker.read_text())
        command=previous['fingerprint']['command'].copy();command[0]=str((ROOT/'build-native/Release/native_surface_refine_v8_final.exe').resolve());prefix=(folder/'out').resolve();command[command.index('--output-prefix')+1]=str(prefix)
        with (folder/'fit.log').open('w') as stream:subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=7200)
        labels=Path(str(prefix)+'_labels.csv');models=Path(str(prefix)+'_models.csv');same=sha(labels)==previous['prediction_csv_sha256'] and sha(models)==previous['model_csv_sha256']
        row=dict(sample=parts[2],seed=parts[0],method=parts[1],byte_identical=same,exe_sha256=sha(Path(command[0])))
        if not same:raise ValueError('cleanup replay mismatch '+str(file))
        marker.write_text(json.dumps(row,indent=2));labels.unlink();return row
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for row in pool.map(run,sorted(root.glob('seed_*/*/scene_*/run.json'))):rows.append(row)
    (BASE/'final_replay_checks.json').write_text(json.dumps(rows,indent=2));print('Final cleanup byte-identical replays',len(rows))
if __name__=='__main__':main()
