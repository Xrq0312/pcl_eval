"""Offline replay of selected-model costs on one GT support, with/without prior."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from evaluate import pred_surface_distances, proposal_support


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample',type=Path,required=True);parser.add_argument('--prefix',type=Path,required=True)
    parser.add_argument('--gt',type=int,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with (args.sample/'gt_labels.csv').open(newline='') as stream:
        reader=csv.reader(stream);next(reader);gt=np.fromiter((int(row[1]) for row in reader),dtype=np.int32)
    observations=np.loadtxt(str(args.prefix)+'_labels.csv',delimiter=',',skiprows=1,usecols=(1,2,3,4,5,6))[gt==args.gt]
    points,normals=observations[:,:3],observations[:,3:]
    meta=json.loads(Path(str(args.prefix)+'_primitives.json').read_text());models=meta['diagnostics']['selected_models']
    costs=[]
    for model in models:
        c=np.asarray(model['coefficients']);delta=points-c[:3]
        if model['type']=='plane':expected=np.tile(c[:3],(len(points),1))
        elif model['type']=='sphere':expected=delta
        else:expected=delta-np.outer(delta@c[3:6],c[3:6])
        expected/=np.maximum(np.linalg.norm(expected,axis=1)[:,None],1e-12)
        alignment=np.abs(np.sum(expected*normals,axis=1))
        legal=proposal_support(model,points,normals,meta['config'])
        cost=pred_surface_distances(points,model['type'],c)/model['fit_threshold']+.2*(1-alignment)
        costs.append(np.where(legal,cost,np.inf))
    geometric=np.asarray(costs);report={}
    for name,weight in [('configured_prior',.4),('prior_disabled',0.)]:
        objective=geometric-weight*np.log1p([m['points'] for m in models])[:,None]
        owner=objective.argmin(axis=0);owner[np.isinf(objective.min(axis=0))]=-1
        ids,counts=np.unique(owner,return_counts=True)
        report[name]=[{'model_index':int(i),'points':int(n),'fraction':float(n/len(points)),
                       'model':models[i] if i>=0 else None} for i,n in zip(ids,counts)]
    args.output.write_text(json.dumps({'gt':args.gt,'gt_points':len(points),'scope':'Offline first-assignment counterfactual only; not a full detector rerun.','assignments':report},indent=2),encoding='utf-8')
    print(json.dumps({key:[{'id':r['model']['audit_id'] if r['model'] else -1,'type':r['model']['type'] if r['model'] else 'unassigned','points':r['points']} for r in rows] for key,rows in report.items()},indent=2))


if __name__=='__main__':main()
