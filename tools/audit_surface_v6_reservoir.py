"""Inspect the entire accepted cylinder reservoir using input-only relations.
GT is used in a separate reporting section to label which modes were missed.
"""
import json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
ROOT=Path(__file__).resolve().parents[1]

def main():
 result=[];sample=ROOT/'results/abc_geometry_v3_algorithm/validation_samples/scene_000065'
 points=read_binary_xyz_ply(sample/'points.ply').astype(float);pilot=points[::max(1,int(np.ceil(len(points)/8192)))];threshold=.005*json.loads((sample/'metadata.json').read_text())['bbox_diagonal']
 for seed in [1337,2027,7331]:
  path=ROOT/f'results/surface_refine_v4/final_verification/seed_{seed}/recommended/scene_000065/out_primitives.json'
  meta=json.loads(path.read_text());models=[m for m in meta['diagnostics']['proposals'] if m['type']=='cylinder'];c=np.array([m['coefficients'] for m in models]);angles=[];pairs=[]
  for a in range(len(c)):
   axis=c[a,3:6];dot=c[a+1:,3:6]@axis;near=np.flatnonzero(np.abs(dot)>np.cos(np.deg2rad(5)))+a+1
   for b in near:
    other=c[b,3:6]*(1 if axis@c[b,3:6]>=0 else -1);shared=(axis+other);shared/=np.linalg.norm(shared);delta=c[b,:3]-c[a,:3];offset=np.linalg.norm(delta-shared*(delta@shared));separation=abs(c[b,6]-c[a,6])
    if offset>threshold or separation<=.3*threshold:continue
    pairs.append((int(a),int(b),float(offset),float(separation),float(np.arccos(np.clip(abs(dot[b-a-1]),0,1)))))
  # No point-by-model matrix. Inspect one descriptor pair and two O(pilot) masks.
  detailed=[]
  for a,b,offset,separation,angle in pairs:
   if min(models[a]['points'],models[b]['points'])<1000:continue
   if len(detailed)>=512:break
   supports=[];losses=[]
   for j in [a,b]:
    q=pilot-c[j,:3];z=q@c[j,3:6];radial=np.linalg.norm(q-np.outer(z,c[j,3:6]),axis=1);error=np.abs(radial-c[j,6]);mask=error<=min(threshold,models[j]['fit_threshold'])
    if 'local_scope_center' in models[j]:mask &= np.linalg.norm(pilot-models[j]['local_scope_center'],axis=1)<=models[j]['local_scope_radius']
    supports.append(mask);losses.append(float(np.median(error[mask])) if mask.any() else None)
   overlap=int(np.count_nonzero(supports[0]&supports[1]));exclusive=[int(np.count_nonzero(supports[k]&~supports[1-k])) for k in [0,1]]
   if min(exclusive)<12:continue
   detailed.append({'ids':[models[a]['audit_id'],models[b]['audit_id']],'axis_offset':offset,'radius_separation':separation,'axis_angle':angle,'independent_pilot_support':exclusive,'overlap':overlap,'pilot_median_residual':losses,'radii':[float(c[a,6]),float(c[b,6])]})
  # Offline attribution only: classify reservoir descriptors by CAD parameters.
  truth={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']};focus={}
  for gid in [46,48]:
   g=truth[gid];axis=np.asarray(g['axis_direction']);point=np.asarray(g['axis_point']);radius=g['radius'];dot=np.abs(c[:,3:6]@axis);offset=np.linalg.norm(np.cross(c[:,:3]-point,axis),axis=1);radius_error=np.abs(c[:,6]-radius)
   focus[str(gid)]={'cad_radius':radius,'descriptor_matches':int(np.count_nonzero((dot>np.cos(np.deg2rad(5)))&(offset<threshold)&(radius_error<threshold))), 'closest_radius_error':float(radius_error.min())}
  g,h=truth[46],truth[48];u=np.asarray(g['axis_direction']);v=np.asarray(h['axis_direction']);delta=np.asarray(g['axis_point'])-h['axis_point']
  result.append({'seed':seed,'accepted_cylinders':len(models),'near_coaxial_different_radius_descriptor_pairs':len(pairs),'examined_pairs_limit':512,'pairs_with_independent_input_support':detailed,'offline_focus':focus,'offline_GT_pair_axis_angle':float(np.arccos(np.clip(abs(u@v),0,1))),'offline_GT_pair_axis_offset':float(np.linalg.norm(np.cross(delta,u))),'distance_threshold':threshold})
 out=ROOT/'results/surface_refine_v6/coaxial_reservoir.json';out.write_text(json.dumps(result,indent=2));print([(r['seed'],r['accepted_cylinders'],r['near_coaxial_different_radius_descriptor_pairs'],len(r['pairs_with_independent_input_support'])) for r in result])
if __name__=='__main__':main()
