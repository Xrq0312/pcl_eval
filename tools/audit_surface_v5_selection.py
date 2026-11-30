"""Offline selection/root-cause audit. No GT is passed to the detector."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from evaluate import pred_surface_distances,proposal_support

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix',type=Path,default=Path('results/surface_refine_v5/root_trace/out'))
    parser.add_argument('--reference',type=Path,default=Path('results/surface_refine_v4/audit_final/scene_000065/out_primitives.json'))
    parser.add_argument('--sample',type=Path,default=Path('results/abc_geometry_v3_algorithm/validation_samples/scene_000065'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/selection_root_cause.json'))
    args=parser.parse_args();current=json.loads(Path(str(args.prefix)+'_primitives.json').read_text())
    old=json.loads(args.reference.read_text());events=current['diagnostics']['candidate_audit']
    with (args.sample/'gt_labels.csv').open(newline='') as stream:
        reader=csv.reader(stream);next(reader);gt=np.fromiter((int(r[1]) for r in reader),dtype=np.int32)
    cloud=np.loadtxt(str(args.prefix)+'_labels.csv',delimiter=',',skiprows=1,usecols=(1,2,3,4,5,6))
    observations=cloud[:,:3]
    primitives={p['instance_id']:p for p in json.loads((args.sample/'gt_primitives.json').read_text())['primitives']}
    candidates=old['diagnostics']['proposals'];records=[]
    for model in candidates:
        if model['type']!='cylinder':continue
        identifier=model['audit_id'];metrics={}
        legal=proposal_support(model,observations,cloud[:,3:],old['config'])
        support_size=int(legal.sum())
        for g in [46,48]:
            target=observations[gt==g];errors=pred_surface_distances(target,'cylinder',model['coefficients'])
            intersection=int(np.count_nonzero(legal & (gt==g)));total=int(np.count_nonzero(gt==g))
            metrics[str(g)]={'radius_error_mm':1000*abs(model['coefficients'][6]-primitives[g]['radius']),
                'gt_only_rmse_mm':1000*float(np.sqrt(np.mean(errors**2))),
                'geometric_coverage':float(np.mean(errors<=model['fit_threshold'])),
                'legal_coverage':intersection/total,'legal_purity':intersection/max(1,support_size),
                'legal_iou':intersection/max(1,total+support_size-intersection)}
        record={'id':identifier,'support':model['points'],'support_rmse_mm':1000*model['rmse'],
                'rank_score':model['score']/np.sqrt(model['points']),
                'fit_threshold_mm':1000*model['fit_threshold'],'metrics':metrics,
                'selection_events':[e['event'] for e in events if e['id']==identifier and e['event'].startswith('selection_')],
                'winning_support':[{'event':e['event'],'points':e['winning_support']} for e in events if e['id']==identifier and e.get('winning_support',-1)>=0]}
        records.append(record)
    assignment_groups=[];group=[];last=None
    for event in events:
        tag=event['event']
        if tag in ('initial_assignment','joint_assignment'):
            if last!=tag and group:assignment_groups.append(group);group=[]
            group.append(event)
        elif group:assignment_groups.append(group);group=[]
        last=tag
    if group:assignment_groups.append(group)
    stages=[]
    for group in assignment_groups:
        stage={'event':group[0]['event'],'models':[],'gt_assignments':{}}
        for entry in group:
            model=entry['model'];stage['models'].append({'id':entry['id'],'type':model['type'],
                'coefficients':model['coefficients'],'rmse_mm':1000*model['rmse'],
                'threshold_mm':1000*model['fit_threshold'],'winning_support':entry['winning_support']})
        for g in [46,48]:
            pts=cloud[gt==g,:3];normals=cloud[gt==g,3:];costs=[]
            for entry in group:
                model=entry['model'];c=np.asarray(model['coefficients']);delta=pts-c[:3]
                if model['type']=='plane':normal=np.tile(c[:3],(len(pts),1))
                elif model['type']=='sphere':normal=delta
                else:normal=delta-np.outer(delta@c[3:6],c[3:6])
                normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-12)
                alignment=np.abs(np.sum(normal*normals,axis=1))
                legal=proposal_support(model,pts,normals,current['config'])
                cost=pred_surface_distances(pts,model['type'],c)/model['fit_threshold']+.2*(1-alignment)-current['config']['joint_support_prior']*np.log1p(model['points'])
                costs.append(np.where(legal,cost,np.inf))
            costs=np.asarray(costs);owner=costs.argmin(axis=0);owner[np.isinf(costs.min(axis=0))]=-1
            ids,counts=np.unique(owner,return_counts=True)
            stage['gt_assignments'][str(g)]=[{'id':group[i]['id'] if i>=0 else -1,'points':int(n)} for i,n in zip(ids,counts)]
        stages.append(stage)
    report={'scope':'GT only computes offline diagnostics; radius error is never an input to selection.',
            'assignment_stages':stages,
            'qualified_gt46_candidates':[r for r in records if r['metrics']['46']['legal_iou']>=.3],
            'candidates':records,'focus':{str(i):next((r for r in records if r['id']==i),None) for i in [257,2183]}}
    args.output.write_text(json.dumps(report,indent=2));print(json.dumps(report['focus'],indent=2))
if __name__=='__main__':main()
