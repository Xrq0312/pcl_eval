"""Offline final-support conditioning and parameter errors (GT never fits models)."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply

def final_condition(points,model):
    c=np.asarray(model['coefficients']);kind=model['type'];q=points-c[:3]
    if len(points)>4096:points=points[::int(np.ceil(len(points)/4096))];q=points-c[:3]
    if len(points)<12:return None
    scale=max(np.linalg.norm(points-points.mean(axis=0),axis=1).max(),1e-12)
    if kind=='sphere':
        length=np.maximum(np.linalg.norm(q,axis=1),1e-12);jac=np.column_stack((-q/length[:,None],-np.ones(len(q))))
    elif kind=='cylinder':
        axis=c[3:6];origin=c[:3]+axis*np.dot(axis,points.mean(axis=0)-c[:3]);q=points-origin
        helper=np.eye(3)[np.argmin(np.abs(axis))];u=np.cross(axis,helper);u/=np.linalg.norm(u);v=np.cross(axis,u)
        t=q@axis;radial=q-np.outer(t,axis);radial/=np.maximum(np.linalg.norm(radial,axis=1)[:,None],1e-12)
        x=radial@u;y=radial@v;jac=np.column_stack((-x,-y,-t*x/scale,-t*y/scale,-np.ones(len(q))))
    else:return None
    singular=np.linalg.svd(jac,compute_uv=False)
    return float((singular[0]/max(singular[-1],1e-15))**2)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path('results/surface_refine_v5/controlled'))
    p.add_argument('--samples',type=Path,default=Path('results/abc_geometry_v3_algorithm/validation_samples'))
    p.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/report/geometry.json'));a=p.parse_args();clouds={};primitives={};rows=[]
    for file in sorted(a.root.glob('seed_*/*/scene_*/faces.json')):
        name=file.parent.name
        if name not in clouds:
            clouds[name]=read_binary_xyz_ply(a.samples/name/'points.ply').astype(float)
            primitives[name]={p['instance_id']:p for p in json.loads((a.samples/name/'gt_primitives.json').read_text())['primitives']}
        labels=np.load(file.with_name('labels.npz'))['labels'];meta=json.loads(file.with_name('out_primitives.json').read_text())
        for row in json.loads(file.read_text()):
            if row['gt_points']<50000 or row['pred']<0:continue
            model=meta['models'][row['pred']];gt=primitives[name][row['gt']];c=np.asarray(model['coefficients'])
            record={'case':str(file.parent.relative_to(a.root)),'gt':row['gt'],'pred_type':model['type'],
                'final_support_condition':final_condition(clouds[name][labels==row['pred']],model),
                'condition_scope':'Unweighted normalized Hessian on final support; not the LM training Hessian.',
                'model':model,'parameter_trajectory':[{'event':e['event'],'winning_support':e.get('winning_support',-1),'model':e['model']}
                    for e in meta['diagnostics']['candidate_audit'] if e['id']==model['audit_id'] and
                    not e['event'].startswith(('b1_no_','selection_rank_'))]}
            if gt['type']==model['type']=='cylinder':
                axis=np.asarray(gt['axis_direction']);point=np.asarray(gt['axis_point']);delta=c[:3]-point
                record.update(radius_error_mm=1000*abs(c[6]-gt['radius']),axis_angle_radians=float(np.arccos(np.clip(abs(c[3:6]@axis),0,1))),
                    canonical_axis_point_offset_mm=float(1000*np.linalg.norm(np.cross(delta,axis))))
            elif gt['type']==model['type']=='sphere':record.update(radius_error_mm=1000*abs(c[3]-gt['radius']),center_error_mm=float(1000*np.linalg.norm(c[:3]-gt['center'])))
            rows.append(record)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    import gzip
    target=a.output.with_suffix('.json.gz')
    with gzip.open(target,'wt') as f:json.dump(rows,f)
    print('Analyzed',len(rows),'paired final-support geometries and candidate parameter trajectories.')
if __name__=='__main__':main()
