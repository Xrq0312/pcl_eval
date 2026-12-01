"""Conditional model confidence from saved predictions, never a detector predicate."""
import argparse,json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply

def confidence(points,c,kind,search):
    if len(points)<12:return dict(status='insufficient support')
    p=points.astype(float);origin=c[:3];pivot=p.mean(axis=0);scale=max(search,np.linalg.norm(p-pivot,axis=1).max())
    if kind=='plane':
        axis=c[:3];q=p-pivot
    elif kind=='cylinder':
        axis=c[3:6];origin=origin+axis*((pivot-origin)@axis);q=p-origin
    else:axis=np.array([0.,0.,1.]);q=p-origin
    u=np.cross(axis,[1.,0.,0.] if abs(axis[0])<.8 else [0.,1.,0.]);u/=np.linalg.norm(u);v=np.cross(axis,u)
    if kind=='cylinder':
        z=q@axis;rad=q-z[:,None]*axis;length=np.linalg.norm(rad,axis=1);rad/=np.maximum(1e-15,length[:,None]);a=rad@u;b=rad@v;j=np.column_stack((-a,-b,-z*a/scale,-z*b/scale,-np.ones(len(p))));res=length-c[6]
    elif kind=='sphere':
        length=np.linalg.norm(q,axis=1);j=np.column_stack((-q/np.maximum(1e-15,length[:,None]),-np.ones(len(p))));res=length-c[3]
    else:j=np.column_stack((q@u/scale,q@v/scale,np.ones(len(p))));res=p@axis+c[3]
    extent=np.maximum(np.ptp(p,axis=0),1e-12);blocks=np.minimum(3,((p-p.min(axis=0))/extent*3.999).astype(int));neff=len(np.unique(blocks,axis=0));h=j.T@j;values,vectors=np.linalg.eigh(h);observable=values>1e-6*max(values[-1],1e-30);rank=int(observable.sum())
    noise=max(.01*search,1.4826*np.median(abs(res-np.median(res))));inv=np.zeros_like(values);inv[observable]=1/values[observable];cov=noise**2*max(1.,len(p)/max(1,neff))*(vectors*inv)@vectors.T
    null=vectors[:,~observable];radius_sigma=None
    if kind!='plane' and (null.shape[1]==0 or np.linalg.norm(null[-1])<1e-6):radius_sigma=float(np.sqrt(max(0,cov[-1,-1])))
    return dict(status='low confidence; unresolved directions have unbounded intervals' if rank<j.shape[1] else 'local linearized estimate; spatial blocks approximate correlation',rank=rank,dimension=j.shape[1],effective_blocks=neff,representatives=len(p),noise=noise,condition=float(values[-1]/max(values[0],1e-30)),eigenvalues=values.tolist(),null_directions=null.T.tolist(),observable_covariance=cov.tolist(),rotation_parameter_scale=scale,radius_sigma=radius_sigma,visible_rmse=float(np.sqrt(np.mean(res**2))))

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();rows=[]
    for file in sorted(a.root.glob('seed_*/*/scene_*/run.json')):
        folder=file.parent;run=json.loads(file.read_text());sample=Path(run['fingerprint']['command'][2]).parent
        points=read_binary_xyz_ply(sample/'points.ply');labels=np.load(folder/'labels.npz')['labels'];meta=json.loads((folder/'out_primitives.json').read_text());faces=json.loads((folder/'faces.json').read_text());wanted={r['pred'] for r in faces if r['gt_points']>=50000 and r['pred']>=0}
        for label in sorted(wanted):
            model=meta['models'][label];support=np.flatnonzero(labels==label);sampled=support[::max(1,(len(support)+4095)//4096)]
            evidence=confidence(points[sampled],np.asarray(model['coefficients']),model['type'],meta['config']['distance'])
            rows.append(dict(sample=folder.name,seed=int(folder.parents[1].name.split('_')[1]),method=folder.parent.name,label=label,coefficients=model['coefficients'],type=model['type'],support=len(support),evidence=evidence))
    a.output.write_text(json.dumps(rows,indent=2));print('Confidence records',len(rows))
if __name__=='__main__':main()
