"""Attribute failed large faces to actual point owners; GT is evaluation-only."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path

import numpy as np


def same_surface(a,b,tolerance):
    if a['type']!=b['type']:return False
    if a['type']=='plane':
        na,nb=np.asarray(a['normal']),np.asarray(b['normal'])
        return bool(abs(np.dot(na,nb))>1-1e-10 and abs(np.dot(na,np.asarray(a['point'])-np.asarray(b['point'])))<tolerance)
    if a['type']=='sphere':
        return bool(np.linalg.norm(np.asarray(a['center'])-b['center'])<tolerance and abs(a['radius']-b['radius'])<tolerance)
    if a['type']=='cylinder':
        va,vb=np.asarray(a['axis_direction']),np.asarray(b['axis_direction'])
        delta=np.asarray(a['axis_point'])-b['axis_point']
        return bool(abs(np.dot(va,vb))>1-1e-10 and np.linalg.norm(np.cross(va,delta))<tolerance and abs(a['radius']-b['radius'])<tolerance)
    return False


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,default=Path('results/v3_surface_lab/validation'))
    parser.add_argument('--output',type=Path,default=Path('results/v3_surface_lab/comparison/failure_attribution.json'))
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    report=[]
    for title,folder in [('refine_common',args.experiment/'native_common/surface_refine'),('cgal_tuned',args.experiment/'cgal_tuned/cgal')]:
        for path in sorted(folder.glob('*/large_faces.json')):
            failed=[r for r in json.loads(path.read_text()) if r['gt_points']>=50000 and not r['complete']]
            if not failed:continue
            sample=root/'results/abc_geometry_v3_algorithm/validation_samples'/path.parent.name
            metadata=json.loads((sample/'metadata.json').read_text())
            with np.load(Path(metadata['source_render'])/'point_labels.npz') as data:gt=data['instance_id'].astype(np.int32)
            primitives={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
            with (path.parent/'out_labels.csv').open(newline='') as stream:
                predicted=np.fromiter((int(r['primitive_id']) for r in csv.DictReader(stream)),dtype=np.int32)
            models=json.loads((path.parent/'out_primitives.json').read_text())['models']
            for row in failed:
                gid=row['gt']
                owners,counts=np.unique(predicted[gt==gid],return_counts=True)
                order=np.argsort(-counts)
                owners_top=[{'prediction':int(owners[i]),'points':int(counts[i])} for i in order[:5]]
                pid=row['pred']
                if pid<0:
                    available=[i for i in order if owners[i]>=0]
                    pid=int(owners[available[0]]) if available else -1
                contributors=[]
                if pid>=0:
                    other,number=np.unique(gt[predicted==pid],return_counts=True)
                    for i in np.argsort(-number):
                        other_id=int(other[i]);share=int(number[i])/int(number.sum())
                        if share<.01:continue
                        contributors.append({'gt':other_id,'points':int(number[i]),'prediction_share':share,
                            'same_analytic_surface_as_target':same_surface(primitives[gid],primitives[other_id],1e-7*metadata['bbox_diagonal']),
                            'primitive':primitives[other_id]})
                report.append({'method':title,'sample':path.parent.name,'face_metrics':row,
                               'target_primitive':primitives[gid],'point_owners':owners_top,'inspected_prediction':pid,
                               'model':models[pid] if pid>=0 else None,'prediction_contributors':contributors})
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Audited failed large faces: '+str(len(report)))


if __name__=='__main__':main()
