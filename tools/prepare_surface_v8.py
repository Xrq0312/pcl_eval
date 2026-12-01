"""Prepare offline fitter diagnostics and public reference tests; never imported by detection."""
import gzip,json,hashlib
from pathlib import Path
import numpy as np
from run_surface_v7_r2 import cases
from surface_v6_offline import cached_gt
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v8'
def main():
    BASE.mkdir(parents=True,exist_ok=True)
    old=json.load(gzip.open(ROOT/'docs/artifacts/surface_refine_v6/all_faces.json.gz','rt'))
    missing=[r for r in old if r['method']=='lm' and not r['complete']]
    mapping={(c['name'],c['seed']):c for c in cases('all',[1337,2027,7331],None)};jobs=[]
    for name,seed in sorted({(r['sample'],r['seed']) for r in missing}):
        case=mapping[name,seed];sample=case['sample'];gt=cached_gt(sample)
        reference=Path(next(r['path'] for r in missing if r['sample']==name and r['seed']==seed)).parent
        labels=np.load(reference/'labels.npz')['labels'];meta=json.loads((reference/'out_primitives.json').read_text());truth={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']};faces=[]
        for r in missing:
            if r['sample']!=name or r['seed']!=seed:continue
            pred=r['pred'];faces.append(dict(gt=r['gt'],type=r['type'],truth=truth[r['gt']],gt_indices=np.flatnonzero(gt==r['gt']).tolist(),final_indices=np.flatnonzero(labels==pred).tolist() if pred>=0 else [],final_coefficients=meta['models'][pred]['coefficients'] if pred>=0 and meta['models'][pred]['type']==r['type'] else None))
        jobs.append(dict(sample=str(sample),seed=seed,noise=.1*meta['config']['distance'],candidate_file=str(case['reference']/'out_primitives.json'),faces=faces))
    (BASE/'diagnostic_jobs.json').write_text(json.dumps(jobs));print('Missing B2-LM faces',len(missing),'scene/seed jobs',len(jobs))
    jobs=[]
    for kind in ['Plane','Sphere','Cylinder']:
        for p in sorted((BASE/'references/nist'/kind).glob('*.ds')):
            points=np.loadtxt(p,skiprows=1);reference=np.loadtxt(p.with_suffix('.fit'));job=dict(id='nist/'+kind+'/'+p.stem,type=kind.lower(),points=points.tolist(),noise=max(1e-6,float(np.ptp(points,axis=0).max())*.001),reference=reference.tolist())
            jobs.append(job)
    rng=np.random.default_rng(1337)
    for seed in [1337,2027,7331]:
        rng=np.random.default_rng(seed)
        for kind in ['sphere','cylinder']:
            for arc in [.15,.6,2.5]:
                for mode in ['clean','noise','nonuniform','missing','mesh','bad_normals']:
                    theta=np.tile(np.linspace(-arc/2,arc/2,80),15);z=np.repeat(np.linspace(-1,1,15),80)
                    if mode=='nonuniform':theta=arc*((theta/arc+.5)**3-.5)
                    if mode=='missing':mask=(theta<-.05*arc)|(theta>.1*arc);theta=theta[mask];z=z[mask]
                    r=np.sqrt(np.maximum(0,1-.2*z*z)) if kind=='sphere' else np.ones(len(z));zz=np.sqrt(.2)*z if kind=='sphere' else z
                    normal=np.column_stack((r*np.cos(theta),r*np.sin(theta),zz if kind=='sphere' else np.zeros(len(z))))
                    points=normal.copy() if kind=='sphere' else np.column_stack((r*np.cos(theta),r*np.sin(theta),zz))
                    if mode=='mesh':
                        step=.1;lo=np.floor(theta/step)*step;w=(theta-lo)/step;points[:,0]=r*((1-w)*np.cos(lo)+w*np.cos(lo+step));points[:,1]=r*((1-w)*np.sin(lo)+w*np.sin(lo+step))
                    sigma=1e-8 if mode=='clean' else .002;points+=rng.normal(0,sigma,points.shape)
                    if mode=='bad_normals':normal=normal@np.array([[1,0,0],[0,np.cos(.12),-np.sin(.12)],[0,np.sin(.12),np.cos(.12)]])
                    for scale,offset in [(1.,np.zeros(3)),(1e-3,np.array([1e3,-2e3,3e3])),(1e3,np.array([1e8,-2e8,3e8]))]:
                        jobs.append(dict(id=f'synthetic/{kind}/{seed}/{arc}/{mode}/{scale}',type=kind,points=(points*scale+offset).tolist(),normals=normal.tolist(),noise=max(1e-12,sigma*scale),reference=(offset.tolist()+[scale]) if kind=='sphere' else offset.tolist()+[0,0,1,scale],seed=seed,arc=arc,mode=mode,scale=scale))
    (BASE/'fit_jobs.json').write_text(json.dumps(jobs));print('Reference / synthetic fit inputs',len(jobs))
    files=[BASE/'references/nist.zip',BASE/'fit_jobs.json',BASE/'diagnostic_jobs.json'];(BASE/'input_sha256.json').write_text(json.dumps({str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files},indent=2))
if __name__=='__main__':main()
