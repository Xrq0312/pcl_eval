"""Expanded development/holdout paired reports without changing evaluation bins."""
import csv
import json
from pathlib import Path
from evaluate_large_surfaces import summarize

def load(folder):return [r for p in folder.glob('scene_*/faces.json') for r in json.loads(p.read_text())]
def main():
    base=Path('results/surface_refine_v5');output=base/'report';output.mkdir(parents=True,exist_ok=True)
    summaries=[];pairs=[]
    for split,folder,count,seeds in [('train',base/'train_b2_lm',70,[1337]),('test',base/'test_b2_lm',15,[1337,2027,7331])]:
        for seed in seeds:
            reference=load(folder/f'seed_{seed}'/'control');after=load(folder/f'seed_{seed}'/'b2_lm')
            if len(list((folder/f'seed_{seed}'/'control').glob('scene_*/faces.json')))!=count or len(list((folder/f'seed_{seed}'/'b2_lm').glob('scene_*/faces.json')))!=count:
                raise ValueError('Expanded phase incomplete: '+split+' '+str(seed))
            old={(r['sample'],r['gt']):r for r in reference};changes=[]
            for r in after:
                if r['gt_points']<50000:continue
                b=old[r['sample'],r['gt']]
                row={'split':split,'seed':seed,'sample':r['sample'],'gt':r['gt'],'type':r['type'],
                    'before':b,'after':r,'coverage_change':r['coverage']-b['coverage'],'purity_change':r['purity']-b['purity']}
                changes.append(row);pairs.append(row)
            for name,rows in [('v4',reference),('b2_lm',after)]:
                summaries.append({'split':split,'seed':seed,'method':name,'scenes':count,
                    'primary':summarize([r for r in rows if r['gt_points']>=50000]),
                    'secondary':summarize([r for r in rows if r['gt_points']>=10000]),
                    'gained':sum(not c['before']['complete'] and c['after']['complete'] for c in changes) if name=='b2_lm' else 0,
                    'lost':sum(c['before']['complete'] and not c['after']['complete'] for c in changes) if name=='b2_lm' else 0,
                    'worst_coverage_change':min(c['coverage_change'] for c in changes) if name=='b2_lm' else 0,
                    'worst_purity_change':min(c['purity_change'] for c in changes) if name=='b2_lm' else 0})
    for seed in [1337,2027,7331]:
        for profile in ['v3','conservative','recommended']:
            folder=base/'test_reference'/f'seed_{seed}'/profile
            if len(list(folder.glob('scene_*/faces.json')))!=15:raise ValueError('Reference profile incomplete')
            rows=load(folder);summaries.append({'split':'test_reference','seed':seed,'method':profile,'scenes':15,
                'primary':summarize([r for r in rows if r['gt_points']>=50000]),
                'secondary':summarize([r for r in rows if r['gt_points']>=10000])})
    (output/'extended_summary.json').write_text(json.dumps(summaries,indent=2));(output/'extended_paired_faces.json').write_text(json.dumps(pairs,indent=2))
    fields=['split','seed','sample','gt','type','coverage_before','coverage_after','purity_before','purity_after','complete_before','complete_after','fragments_before','fragments_after']
    with (output/'extended_paired_faces.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for c in pairs:w.writerow({**{k:c[k] for k in ['split','seed','sample','gt','type']},
            'coverage_before':c['before']['coverage'],'coverage_after':c['after']['coverage'],'purity_before':c['before']['purity'],'purity_after':c['after']['purity'],
            'complete_before':c['before']['complete'],'complete_after':c['after']['complete'],
            'fragments_before':c['before']['substantial_prediction_fragments'],'fragments_after':c['after']['substantial_prediction_fragments']})
    print(json.dumps(summaries,indent=2))
if __name__=='__main__':main()
