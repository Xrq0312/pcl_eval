"""Offline input/CAD alias attribution; outputs never feed detection or parameter selection."""
import argparse,json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from surface_v6_offline import cached_gt,same_analytic,signed_gt_distance
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v6'

def audit(sample):
 meta=json.loads((sample/'metadata.json').read_text());points=read_binary_xyz_ply(sample/'points.ply').astype(np.float64);gt=cached_gt(sample)
 primitives=json.loads((sample/'gt_primitives.json').read_text())['primitives'];truth={g['instance_id']:g for g in primitives};scale=np.prod(meta['resolution'])/1024**2;large=50000*scale;rows=[];pairs=[]
 with (sample/'pixel_map.txt').open() as stream:
  w,h=map(int,stream.readline().split());image=np.loadtxt(stream,dtype=np.int32).reshape(h,w)
 # Pixel neighbors give observed adjacency; a Euclidean gap gate prevents image occlusion boundaries being declared continuous.
 steps=[];links=[]
 for a,b in [(image[:,:-1],image[:,1:]),(image[:-1,:],image[1:,:])]:
  mask=(a>=0)&(b>=0);x=a[mask];y=b[mask];d=np.linalg.norm(points[x]-points[y],axis=1);steps.append(d);links.append((x,y,d))
 pitch=float(np.median(np.concatenate(steps)))
 counts=dict(zip(*np.unique(gt,return_counts=True)))
 for g in primitives:
  n=int(counts.get(g['instance_id'],0))
  if g['type'] not in ('plane','sphere','cylinder') or n<large:continue
  r=signed_gt_distance(points[gt==g['instance_id']],g);rows.append({'sample':sample.name,'gt':g['instance_id'],'type':g['type'],'points':n,'area_scaled_primary_cutoff':large,'signed_mean_mm':float(1000*np.mean(r)),'rmse_mm':float(1000*np.sqrt(np.mean(r*r))),'p95_abs_mm':float(1000*np.quantile(abs(r),.95)),'max_abs_mm':float(1000*max(abs(r)))})
 for i,a in enumerate(primitives):
  for b in primitives[i+1:]:
   if max(counts.get(a['instance_id'],0),counts.get(b['instance_id'],0))<large or not same_analytic(a,b):continue
   number=0;close=0;minimum=None
   for x,y,d in links:
    mask=((gt[x]==a['instance_id'])&(gt[y]==b['instance_id']))|((gt[y]==a['instance_id'])&(gt[x]==b['instance_id']))
    if np.any(mask):
     dd=d[mask];number+=len(dd);close+=int(np.count_nonzero(dd<=4*pitch));value=float(np.min(dd));minimum=value if minimum is None else min(minimum,value)
   pairs.append({'sample':sample.name,'a':a['instance_id'],'b':b['instance_id'],'type':a['type'],'points_a':int(counts.get(a['instance_id'],0)),'points_b':int(counts.get(b['instance_id'],0)),'pixel_neighbor_pairs':number,'near_neighbor_pairs':close,'minimum_gap_mm':None if minimum is None else 1000*minimum,'pixel_pitch_mm':1000*pitch,'interpretation':'same analytic surface, observed continuous seam: no analytic/normal boundary evidence' if close else 'same analytic surface, no observed near-neighbor seam; do not assume one instance'})
 return rows,pairs

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--samples',type=Path,nargs='*');p.add_argument('--output',type=Path,default=BASE/'input_geometry_audit.json');a=p.parse_args()
 if a.samples:samples=[s for root in a.samples for s in sorted(root.glob('scene_*')) if (s/'points.ply').exists()]
 else:
  mapping={'train':'results/surface_refine_v5/train_samples','validation':'results/abc_geometry_v3_algorithm/validation_samples','test':'results/surface_refine_v5/test_samples'}
  samples=[ROOT/mapping[s['split']]/s['scene_id'] for s in json.loads((ROOT/'datasets/abc_geometry_v3_manifest.json').read_text())['scenes']]
 rows=[];aliases=[]
 for sample in samples:
  r,pairs=audit(sample);rows.extend(r);aliases.extend(pairs)
 result={'scope':'Offline attribution only; official GT, completeness definitions and detection tolerances unchanged','scenes':len(samples),'primary_faces':len(rows),'rows':rows,'same_analytic_pairs':aliases}
 a.output.write_text(json.dumps(result,indent=2));print('Audited',len(samples),'scenes,',len(rows),'primary faces,',len(aliases),'analytic alias pairs; continuous',sum(r['near_neighbor_pairs']>0 for r in aliases))
if __name__=='__main__':main()