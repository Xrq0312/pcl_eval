"""Input-only final-state invariants; no GT import and no candidate/parameter tuning."""
import argparse,json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from evaluate import pred_surface_distances
ROOT=Path(__file__).resolve().parents[1]

def validate(folder,points):
 meta=json.loads((folder/'out_primitives.json').read_text());models=meta['models']
 with np.load(folder/'labels.npz') as archive:labels=archive['labels']
 if labels.shape!=(len(points),) or labels.dtype.kind!='i' or np.any((labels < -1)|(labels>=len(models))):raise ValueError('invalid labels '+str(folder))
 v6=meta['config'].get('v6',{});domain_required=v6.get('observed_domains',False) or v6.get('surface_transaction',False)
 row={'case':str(folder.resolve().relative_to(ROOT)),'points':len(points),'models':len(models),'illegal_support':0,'illegal_domain':0,'count_errors':0,'coefficient_errors':0,'rmse_error':0.,'largest_gate_over_search':0.}
 for m,model in enumerate(models):
  c=np.asarray(model['coefficients']);kind=model['type'];tau=model['fit_threshold'];support=points[labels==m]
  valid=np.all(np.isfinite(c)) and np.isfinite(tau) and tau>0
  if kind=='cylinder':valid=valid and len(c)==7 and c[6]>0 and abs(np.linalg.norm(c[3:6])-1)<1e-8
  elif kind=='sphere':valid=valid and len(c)==4 and c[3]>0
  elif kind=='plane':valid=valid and len(c)==4 and abs(np.linalg.norm(c[:3])-1)<1e-8
  else:valid=False
  row['coefficient_errors']+=not valid;row['count_errors']+=len(support)!=model['points'] or not len(support)
  if not len(support):continue
  distances=pred_surface_distances(support,kind,c)
  row['illegal_support']+=int(np.count_nonzero(~np.isfinite(distances)|(distances>tau+1e-11)))
  row['rmse_error']=max(row['rmse_error'],abs(float(np.sqrt(np.mean(distances**2)))-model['rmse']))
  row['largest_gate_over_search']=max(row['largest_gate_over_search'],tau/meta['config']['distance'])
  if domain_required:
   if 'local_scope_center' not in model or 'local_scope_radius' not in model:row['illegal_domain']+=len(support)
   else:row['illegal_domain']+=int(np.count_nonzero(np.linalg.norm(support-np.asarray(model['local_scope_center']),axis=1)>model['local_scope_radius']+1e-11))
 if any(row[k] for k in ['illegal_support','illegal_domain','count_errors','coefficient_errors']) or row['rmse_error']>1e-9:raise ValueError(str(row))
 return row

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--predictions',type=Path,nargs='+',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
 jobs={}
 for root in a.predictions:
  for f in root.glob('seed_*/*/scene_*/run.json'):
   command=json.loads(f.read_text())['fingerprint']['command'];cloud=Path(command[command.index('--input')+1]);jobs.setdefault(cloud,[]).append(f.parent)
 report=[]
 for cloud,folders in sorted(jobs.items()):
  points=read_binary_xyz_ply(cloud).astype(np.float64)
  for folder in folders:report.append(validate(folder,points))
 if not report:raise ValueError('No finished compact predictions')
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps({'scope':'GT-free point legality, finite domains, coefficients, label counts and RMSE; one cloud at a time, no NxM matrix','cases':len(report),'rows':report},indent=2));print('Validated',len(report),'cases; all final-state invariants agree.')
if __name__=='__main__':main()