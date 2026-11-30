"""Offline reliability-core audit using saved input-only frontend geometry."""
import json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from evaluate import pred_surface_distances
from surface_v6_offline import cached_gt
ROOT=Path(__file__).resolve().parents[1];B=ROOT/'results/surface_refine_v6'

def alignment(points,normals,kind,c):
 c=np.asarray(c)
 if kind=='plane':return abs(normals@c[:3])
 q=points-c[:3]
 if kind=='cylinder':q-=np.outer(q@c[3:6],c[3:6])
 q/=np.maximum(np.linalg.norm(q,axis=1),1e-30)[:,None]
 return abs(np.sum(normals*q,axis=1))

def main():
 rows=[]
 for seed in [1337,2027,7331]:
  for name,focus in [('scene_000045',[41]),('scene_000065',[46,48]),('scene_000067',[1])]:
   sample=ROOT/('results/abc_geometry_v3_algorithm/validation_samples' if name=='scene_000065' else 'results/surface_refine_v5/test_samples')/name
   points=read_binary_xyz_ply(sample/'points.ply').astype(np.float64);gt=cached_gt(sample);front=B/f'frontend/seed_{seed}'/name
   normals=np.fromfile(str(front)+'.normals.bin',dtype=np.float64).reshape(-1,3);valid=np.fromfile(str(front)+'.normal_valid.bin',dtype=np.uint8).astype(bool);physical=np.fromfile(str(front)+'.components.bin',dtype=np.int32)
   folder=B/f'r5_final_root/seed_{seed}/c1_sweep'/name;config=json.loads((folder/'out_primitives.json').read_text())['config'];T=config['distance'];cosine=np.cos(config['normal_angle_deg']*np.pi/540.)
   for state in ['v4','lm','curve']:
    prefix=folder/f'out_{state}_stage_surface_transaction_final';models=json.loads(Path(str(prefix)+'.json').read_text());labels=np.fromfile(str(prefix)+'.labels.bin',dtype=np.int32);model_components=[physical[np.flatnonzero(labels==m)[0]] if np.any(labels==m) else -1 for m in range(len(models))]
    for m,model in enumerate(models):
     indices=np.flatnonzero(labels==m)
     if not any(np.count_nonzero(gt[indices]==g)>=.05*np.count_nonzero(gt==g) for g in focus):continue
     p=points[indices];r=pred_surface_distances(p,model['type'],model['coefficients']);a=alignment(p,normals[indices],model['type'],model['coefficients']);other=np.full(len(indices),np.inf)
     for j,competitor in enumerate(models):
      if j!=m and model_components[j]==model_components[m]:other=np.minimum(other,pred_surface_distances(p,competitor['type'],competitor['coefficients']))
     core=(r<=min(.25*T,.5*model['fit_threshold']))&(~valid[indices]|(a>=cosine))&(r+.1*T<other)&(r<=.5*other)
     values,counts=np.unique(gt[indices][core],return_counts=True);sources=[{'gt':int(g),'points':int(n),'fraction':float(n/max(1,core.sum()))} for g,n in zip(values,counts)]
     rows.append({'seed':seed,'sample':name,'state':state,'label':m,'audit_id':model['id'],'type':model['type'],'support':len(indices),'core':int(core.sum()),'core_gt_sources':sources,'core_source_scope':'GT attached only after reconstructing input-only core predicate; not detection input','focus_coverage':{str(g):float(np.count_nonzero(gt[indices]==g)/np.count_nonzero(gt==g)) for g in focus}})
 (B/'core_attribution.json').write_text(json.dumps(rows,indent=2));print('Attributed',len(rows),'core/model states without feeding GT into fitting')
if __name__=='__main__':main()