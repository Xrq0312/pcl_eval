"""Per-face paired v5 reporting; complete counts never hide coverage swaps."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment
from evaluate_large_surfaces import summarize
from run_surface_refine_ablation import sha

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path('results/surface_refine_v5/controlled'))
    p.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/report'))
    p.add_argument('--partial',action='store_true');a=p.parse_args()
    protocol=json.loads(Path('configs/surface_refine_v5_experiments.json').read_text());summaries=[];paired={};traces={};input_checks=[]
    for seed in protocol['seeds']:
        control=a.root/f'seed_{seed}'/'control'
        before={(r['sample'],r['gt']):r for file in control.glob('scene_*/faces.json') for r in json.loads(file.read_text())}
        for method in protocol['variants']:
            folder=a.root/f'seed_{seed}'/method;files=list(folder.glob('scene_*/faces.json'))
            if len(files)!=15:
                if a.partial:continue
                raise ValueError('Incomplete '+str(folder))
            if len(list(control.glob('scene_*/faces.json')))!=15:
                if a.partial:continue
                raise ValueError('Incomplete anchor')
            rows=[r for f in files for r in json.loads(f.read_text())];large=[r for r in rows if r['gt_points']>=50000]
            changes=[];events={};ownership=[]
            for file in files:
                run=json.loads(file.with_name('run.json').read_text());base_run=json.loads((control/file.parent.name/'run.json').read_text())
                same=all(run['fingerprint'][k]==base_run['fingerprint'][k] for k in ('input','pixels','candidate_file'))
                input_checks.append({'method':method,'seed':seed,'sample':file.parent.name,'same_input_and_candidates':same})
                if not same:raise ValueError('Candidate/input mismatch')
                meta=json.loads(file.with_name('out_primitives.json').read_text());audit=meta['diagnostics']['candidate_audit']
                for event in audit:events[event['event']]=events.get(event['event'],0)+1
                # Match final models by shared original point indices before counting label changes.
                new=np.load(file.with_name('labels.npz'))['labels'];old=np.load(control/file.parent.name/'labels.npz')['labels']
                valid=(old>=0)&(new>=0);no=int(old.max())+1;nn=int(new.max())+1
                if no and nn:
                    intersection=np.bincount(old[valid].astype(np.int64)*nn+new[valid],minlength=no*nn).reshape(no,nn)
                    oi,ni=linear_sum_assignment(-intersection)
                    consistent=sum(int(intersection[i,j]) for i,j in zip(oi,ni))
                else:consistent=0
                ownership.append({'sample':file.parent.name,'changed_after_model_matching':len(old)-consistent-int(np.count_nonzero((old<0)&(new<0))),
                    'became_unassigned':int(np.count_nonzero((old>=0)&(new<0))),
                    'became_assigned':int(np.count_nonzero((old<0)&(new>=0)))})
            for row in large:
                old=before[row['sample'],row['gt']]
                changes.append({'sample':row['sample'],'gt':row['gt'],'type':row['type'],'before':old,'after':row,
                    'coverage_change':row['coverage']-old['coverage'],'purity_change':row['purity']-old['purity']})
            key=f'{method}/{seed}';paired[key]=changes;traces[key]={'events':events,'ownership':ownership}
            summary={'method':method,'seed':seed,**summarize(large)}
            summary.update(gained=sum(not r['before']['complete'] and r['after']['complete'] for r in changes),
                lost=sum(r['before']['complete'] and not r['after']['complete'] for r in changes),
                worst_coverage_change=min(r['coverage_change'] for r in changes),worst_purity_change=min(r['purity_change'] for r in changes),
                missed=sum(r['missed'] for r in large),merged=sum(r['merged'] for r in large))
            summary['focus']=[r for r in changes if r['sample']=='scene_000065' and r['gt'] in [46,48]]
            summaries.append(summary)
    decisions={}
    for method in protocol['variants']:
        data=[r for r in summaries if r['method']==method]
        focus=[f for r in data for f in r['focus']]
        pair_safe=len(focus)==6 and all(f['coverage_change']>=-1e-6 and f['purity_change']>=-1e-6 and
            f['after']['substantial_prediction_fragments']<=f['before']['substantial_prediction_fragments'] for f in focus)
        eligible=method!='control' and len(data)==3 and all(r['lost']==0 for r in data) and pair_safe and any(r['gained'] for r in data)
        decisions[method]={'completed_seeds':[r['seed'] for r in data],'complete_counts':[r['complete_faces'] for r in data],
            'complete_losses':[r['lost'] for r in data],'focus_pair_no_sacrifice':pair_safe,'eligible_for_promotion':eligible}
    a.output.mkdir(parents=True,exist_ok=True)
    for name,value in [('summary',summaries),('decisions',decisions),('lifecycle_and_ownership',traces),('input_checks',input_checks)]:
        (a.output/(name+'.json')).write_text(json.dumps(value,indent=2))
    with gzip.open(a.output/'paired_faces.json.gz','wt') as f:json.dump(paired,f)
    fields=['method','seed','large_faces','typed_detected','complete_faces','fragmented_faces','gained','lost','worst_coverage_change','worst_purity_change','missed','merged']
    with (a.output/'summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(summaries)
    focus=[]
    for key,changes in paired.items():
        for c in changes:
            r=c['after'];focus.append({'method_seed':key,'sample':r['sample'],'gt':r['gt'],'type':r['type'],
                'coverage_before':c['before']['coverage'],'coverage_after':r['coverage'],
                'purity_before':c['before']['purity'],'purity_after':r['purity'],
                'complete_before':c['before']['complete'],'complete_after':r['complete'],
                'fragments_before':c['before']['substantial_prediction_fragments'],'fragments_after':r['substantial_prediction_fragments']})
    if focus:
        with (a.output/'paired_faces.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(focus[0]));w.writeheader();w.writerows(focus)
    print(json.dumps(decisions,indent=2))
if __name__=='__main__':main()
