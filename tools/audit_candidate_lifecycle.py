"""Offline GT attribution of input-only candidate traces; never used by detection."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import time

import numpy as np
from evaluate import proposal_support


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample',type=Path,required=True)
    parser.add_argument('--prefix',type=Path,required=True)
    parser.add_argument('--gt',type=int,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with (args.sample/'gt_labels.csv').open(newline='') as stream:
        reader=csv.reader(stream);next(reader);gt=np.fromiter((int(row[1]) for row in reader),dtype=np.int32)
    observations=np.loadtxt(str(args.prefix)+'_labels.csv',delimiter=',',skiprows=1,usecols=(1,2,3,4,5,6))
    points,normals=observations[:,:3],observations[:,3:]
    target=gt==args.gt;n=int(target.sum())
    primitives=json.loads((args.sample/'gt_primitives.json').read_text())['primitives']
    kind=next(p['type'] for p in primitives if p['instance_id']==args.gt)
    meta=json.loads(Path(str(args.prefix)+'_primitives.json').read_text())
    entries=meta['diagnostics']['candidate_audit']
    sampled=[e for e in entries if e['event'] in ('sampled','invalid_model')]
    if not sampled or any(e['id']<0 for e in sampled) or len({e['id'] for e in sampled})!=len(sampled):
        raise ValueError('Missing/ambiguous hypothesis IDs')
    evaluation_cache={};stages={};pure_samples=[];lineages={};assignments={};begin=time.perf_counter()
    for index,entry in enumerate(entries):
        model=entry['model'];identifier=entry['id'];event=entry['event']
        if model['type']!=kind:continue
        lineages.setdefault(identifier,[]).append(event)
        if entry.get('winning_support',-1)>=0:
            assignments.setdefault(str(identifier),[]).append({'event':event,'winning_support':entry['winning_support']})
        if entry['sample'] and all(gt[i]==args.gt for i in entry['sample']):pure_samples.append({'id':identifier,'event':event,'source':model['proposal_source']})
        coefficients=model['coefficients']
        if not coefficients or any(v is None for v in coefficients):continue
        key=(kind,tuple(coefficients),model['fit_threshold'],json.dumps(model.get('local_scope_center')),model.get('local_scope_radius'))
        if key not in evaluation_cache:
            support=proposal_support(model,points[target],normals[target],meta['config'])
            intersection=int(support.sum());coverage=intersection/n
            # IoU <= GT coverage; below .30 cannot be a qualified candidate.
            if coverage>=.30:
                full=proposal_support(model,points,normals,meta['config']);size=int(full.sum())
                value={'coverage':coverage,'purity':intersection/size if size else 0,
                       'iou':intersection/(n+size-intersection),'pred_points':size}
            else:value={'coverage':coverage,'purity':None,'iou':None,'pred_points':None}
            evaluation_cache[key]=value
        value=evaluation_cache[key]
        stage=stages.setdefault(event,{'events':0,'best_coverage':0.,'best_iou':0.,'qualified_ids':[]})
        stage['events']+=1
        if value['coverage']>stage['best_coverage']:stage.update(best_coverage=value['coverage'],best_coverage_id=identifier)
        if value['iou'] is not None and value['iou']>stage['best_iou']:
            stage.update(best_iou=value['iou'],best_id=identifier,best=value,model=model)
        if value['iou'] is not None and value['iou']>=.30:stage['qualified_ids'].append(identifier)
        if index%1000==0:print(f'Audit {index}/{len(entries)}, unique models {len(evaluation_cache)}',flush=True)
    for stage in stages.values():stage['qualified_ids']=sorted(set(stage['qualified_ids']))
    qualified=set(identifier for stage in stages.values() for identifier in stage['qualified_ids'])
    report={'gt':args.gt,'type':kind,'gt_points':n,'scope':'Offline only. Exact GT coverage; full-cloud IoU evaluated whenever coverage >=0.30.',
            'qualifying_iou':.30,'stages':stages,'pure_minimal_samples':pure_samples,
            'qualified_lineages':{str(i):lineages[i] for i in sorted(qualified)},
            'qualified_assignment_counts':{str(i):assignments.get(str(i),[]) for i in sorted(qualified)},
            'trace_events':len(entries),'unique_geometries':len(evaluation_cache),'elapsed_seconds':time.perf_counter()-begin}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({event:{k:v for k,v in value.items() if k not in ('model','qualified_ids')} for event,value in stages.items()},indent=2))


if __name__=='__main__':main()
