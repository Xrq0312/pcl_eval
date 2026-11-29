"""Pair every ablation against both its anchor and the original 22/26 pipeline."""
import argparse
import csv
import json
from pathlib import Path

from evaluate_large_surfaces import summarize
from audit_surface_failures import same_surface


def read_rows(folder):
    rows=[]
    for path in sorted(folder.glob('scene_*/faces.json')):rows+=json.loads(path.read_text())
    return [r for r in rows if r['gt_points']>=50000]


def paired(before,after):
    reference={(r['sample'],r['gt']):r for r in before}
    return [{'sample':r['sample'],'gt':r['gt'],'type':r['type'],'before':reference[r['sample'],r['gt']], 'after':r}
            for r in after]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiments',type=Path,default=Path('results/surface_refine_v4/experiments_r1'))
    parser.add_argument('--prior',type=Path,default=Path('results/surface_refine_v4/prior_ablation'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/report'))
    parser.add_argument('--allow-partial',action='store_true')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    protocol=json.loads((root/'configs/surface_refine_v4_experiments.json').read_text())
    records=[];pairs={};alias_cases=[]
    for seed in [1337,2027,7331]:
        baseline=read_rows(args.experiments/f'seed_{seed}'/'baseline')
        if len(baseline)!=26:
            if args.allow_partial:continue
            raise ValueError('Missing baseline seed '+str(seed))
        methods=[(v['name'],args.experiments/f'seed_{seed}'/v['name']) for v in protocol['variants']]
        methods.append(('no_support_prior',args.prior/f'seed_{seed}'))
        for method,folder in methods:
            rows=read_rows(folder)
            if len(rows)!=26:
                if seed==1337 and not args.allow_partial:raise ValueError('Incomplete '+method)
                continue
            changes=paired(baseline,rows);metrics=summarize(rows)
            key=f'{seed}/{method}';pairs[key]=changes
            records.append({'seed':seed,'method':method,**metrics,
                'gained_vs_original':sum(not c['before']['complete'] and c['after']['complete'] for c in changes),
                'lost_vs_original':sum(c['before']['complete'] and not c['after']['complete'] for c in changes),
                'low_purity':sum(r['pred']>=0 and r['purity']<.95 for r in rows),
                'near_zero_support':sum(r['coverage']<.05 for r in rows)})
            if seed==1337:
                for row in rows:
                    if row['complete']:continue
                    sample=root/protocol['samples']/row['sample']
                    meta=json.loads((sample/'metadata.json').read_text())
                    primitives={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
                    contributors=[]
                    for other in row.get('contaminants',[]):
                        contributors.append({**other,'same_analytic_surface':same_surface(primitives[row['gt']],primitives[other['gt']],1e-7*meta['bbox_diagonal'])})
                    if any(c['same_analytic_surface'] for c in contributors):alias_cases.append({'method':method,'sample':row['sample'],'gt':row['gt'],'coverage':row['coverage'],'purity':row['purity'],'contributors':contributors})
    args.output.mkdir(parents=True,exist_ok=True)
    with (args.output/'summary.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(records[0]));writer.writeheader();writer.writerows(records)
    (args.output/'summary.json').write_text(json.dumps(records,indent=2))
    (args.output/'paired_faces.json').write_text(json.dumps(pairs,indent=2))
    (args.output/'same_surface_aliases.json').write_text(json.dumps(alias_cases,indent=2))
    eligibility={}
    for method in sorted(set(r['method'] for r in records)):
        subset=[r for r in records if r['method']==method]
        eligibility[method]={'seeds':sorted(r['seed'] for r in subset),'all_three_seeds':len(subset)==3,
                             'complete_face_losses':sum(r['lost_vs_original'] for r in subset),
                             'complete_face_gains':sum(r['gained_vs_original'] for r in subset),
                             'eligible_for_recommendation':len(subset)==3 and all(r['lost_vs_original']==0 for r in subset) and any(r['gained_vs_original']>0 for r in subset)}
    (args.output/'stability_eligibility.json').write_text(json.dumps(eligibility,indent=2))
    print(json.dumps(records,indent=2))


if __name__=='__main__':main()
