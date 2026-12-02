"""Input-only output consistency smoke tests; no GT or detection score evaluation."""
import concurrent.futures,hashlib,json,subprocess,time
from pathlib import Path
import numpy as np
import pandas as pd
BASE=Path('results/code_correctness_review')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def run(job):
    seed,scene,method=job;ref=Path(f'results/surface_refine_v8/r1_regression/seed_{seed}/lm/{scene}/run.json')
    command=json.loads(ref.read_text())['fingerprint']['command'];command[0]=str(Path('build-native/Release/native_primitive_fit.exe').resolve());folder=BASE/'scenes'/f'seed_{seed}'/method/scene;folder.mkdir(parents=True,exist_ok=True);command[command.index('--output-prefix')+1]=str((folder/'out').resolve())
    if method=='v4':
        idx=next(i for i,x in enumerate(command) if x=='b2_lm');assert command[idx-1]=='--surface-experiment';del command[idx-1:idx+1]
    if '--trace-stages' in command:command.remove('--trace-stages')
    start=time.perf_counter()
    with (folder/'run.log').open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
    metadata=json.loads((folder/'out_primitives.json').read_text());points=pd.read_csv(folder/'out_labels.csv',usecols=['x','y','z','primitive_id']);labels=points['primitive_id'].to_numpy();xyz=points[['x','y','z']].to_numpy();models=pd.read_csv(folder/'out_models.csv');counts=np.bincount(labels[labels>=0].astype(int),minlength=len(models));assert len(metadata['models'])==len(models);assert np.all((labels>=-1)&(labels<len(models)))
    for i,m in enumerate(metadata['models']):
        assert m['id']==i and m['points']==models.iloc[i]['points']==counts[i];assert m['score']==counts[i]
        q=xyz[labels==i];c=np.asarray(m['coefficients'])
        if m['type']=='plane':r=q@c[:3]+c[3]
        elif m['type']=='sphere':r=np.linalg.norm(q-c[:3],axis=1)-c[3]
        else:
            q=q-c[:3];r=np.linalg.norm(q-np.outer(q@c[3:6],c[3:6]),axis=1)-c[6]
        rms=float(np.sqrt(np.mean(r*r))) if len(r) else 0.
        assert abs(rms-m['rmse'])<1e-9,(job,i,rms,m['rmse']);assert abs(models.iloc[i]['rmse']-m['rmse'])<1e-10
    row=dict(seed=seed,scene=scene,method=method,command=command,seconds=time.perf_counter()-start,points=len(labels),models=len(models),consistent=True,
        executable_sha256=sha(Path(command[0])),input_sha256=sha(Path(command[command.index('--input')+1])),accepted_sha256=sha(Path(command[command.index('--accepted-candidates')+1])))
    (folder/'check.json').write_text(json.dumps(row,indent=2));return row
def main():
    jobs=[(seed,f'scene_{scene:06d}',method) for seed in [1337,2027,7331] for scene in [14,21,67,100] for method in ['v4','lm']]
    with concurrent.futures.ThreadPoolExecutor(3) as pool:rows=list(pool.map(run,jobs))
    (BASE/'scene_checks.json').write_text(json.dumps(rows,indent=2));print('Verified 24 scene/seed/profile outputs, without GT or detection scoring')
if __name__=='__main__':main()
