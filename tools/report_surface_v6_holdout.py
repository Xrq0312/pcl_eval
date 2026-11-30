"""Open pre-frozen new-CAD results once; no fitting or parameter selection occurs here."""
import argparse,gzip,json
from pathlib import Path
import numpy as np
from evaluate_large_surfaces import summarize
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v6';H=BASE/'holdout'

def main():
 p=argparse.ArgumentParser();p.add_argument('--require-complete',action='store_true');a=p.parse_args()
 freeze=json.loads((H/'r5_freeze.json').read_text());rows=[];cases=[];checks=[]
 sources=[('r4_predictions','base'),('r4_high_predictions','high'),('c5_predictions','base'),('c5_high_predictions','high'),('r5_predictions','base'),('r5_high_predictions','high')]
 for root,part in sources:
  for f in sorted((H/root).glob('seed_*/*/scene_*/run.json')):
   folder=f.parent;run=json.loads(f.read_text());method=folder.parent.name;seed=int(folder.parents[1].name.split('_')[1]);name=folder.name
   sample=H/('samples' if part=='base' else 'high_samples')/name;meta=json.loads((sample/'metadata.json').read_text());scale=float(np.prod(meta['resolution'])/1024**2)
   expected=json.loads((H/('r4_freeze.json' if root.startswith('r4') else 'prototype_freeze.json' if root.startswith('c5') else 'r5_freeze.json')).read_text())['source_sha256']
   if run['fingerprint']['sources']!=expected:raise ValueError('Unfrozen holdout '+str(folder))
   if method=='v4':
    reference=H/('reference_input' if part=='base' else 'high_reference_input')/f'seed_{seed}/v4'/name
    original=json.loads((reference/'input_run.json').read_text());same=all(run[k]==original[k] for k in ['prediction_csv_sha256','model_csv_sha256']);checks.append({'sample':name,'seed':seed,'part':part,'v4_replay_byte_identical':same})
    if not same:raise ValueError('v4 replay changed')
   values=json.loads((folder/'faces.json').read_text());case={'sample':name,'seed':seed,'part':part,'method':method,'points':meta['num_points'],'resolution':meta['resolution'],'primary_cutoff':50000*scale,'secondary_cutoff':10000*scale,'path':str(folder.relative_to(ROOT))};cases.append(case)
   for row in values:
    if row['gt_points']>=10000*scale:rows.append(dict(row,**case,primary=row['gt_points']>=50000*scale))
 methods=sorted({r['method'] for r in cases});groups=[]
 for method in methods:
  for seed in [1337,2027,7331]:
   for part,expected in [('base',14),('high',2)]:
    done=[r for r in cases if r['method']==method and r['seed']==seed and r['part']==part];selected=[r for r in rows if r['method']==method and r['seed']==seed and r['part']==part and r['primary']]
    if a.require_complete and len(done)!=expected:raise ValueError('Incomplete '+str((method,seed,part,len(done))))
    groups.append({'method':method,'seed':seed,'part':part,'prediction_cases':len(done),'primary':summarize(selected),'mean_purity':float(np.mean([r['purity'] for r in selected])) if selected else None,'by_type':{k:summarize([r for r in selected if r['type']==k]) for k in ['plane','sphere','cylinder']}})
 by={(r['method'],r['seed'],r['part'],r['sample'],r['gt']):r for r in rows if r['primary']};pairs=[];comparisons=[]
 for method in methods:
  for anchor in ['v4','lm']:
   if method==anchor:continue
   for seed in [1337,2027,7331]:
    for part in ['base','high']:
     values=[]
     for key,after in by.items():
      if key[:3]!=(method,seed,part):continue
      before=by.get((anchor,*key[1:]))
      if not before:continue
      values.append({'method':method,'anchor':anchor,'seed':seed,'part':part,'sample':after['sample'],'gt':after['gt'],'before':before,'after':after,'gain':after['complete'] and not before['complete'],'loss':before['complete'] and not after['complete'],'delta_coverage':after['coverage']-before['coverage'],'delta_purity':after['purity']-before['purity']})
     if values:
      pairs.extend(values);comparisons.append({'method':method,'anchor':anchor,'seed':seed,'part':part,'faces':len(values),'gains':sum(r['gain'] for r in values),'losses':sum(r['loss'] for r in values),'exchanges':[r for r in values if r['gain'] or r['loss']],'worst_coverage':min(values,key=lambda r:r['delta_coverage']),'worst_purity':min(values,key=lambda r:r['delta_purity'])})
 out=BASE/'report';out.mkdir(exist_ok=True)
 result={'freeze_before_score_opening':freeze,'scope':'14 new CAD sources,16 frames; high resolution frames are paired sensitivity checks, not two further independent CADs. No tuning after score opening. Historical test15 is development only. One planned source failed unchanged render quality gate before detection and was not replaced.','groups':groups,'cases':len(cases),'comparisons':comparisons,'v4_replay_checks':checks}
 (out/'holdout.json').write_text(json.dumps(result,indent=2))
 with gzip.open(out/'holdout_faces.json.gz','wt') as stream:json.dump(rows,stream)
 with gzip.open(out/'holdout_paired_faces.json.gz','wt') as stream:json.dump(pairs,stream)
 print('Opened',len(cases),'pre-frozen predictions; v4 replay checks',len(checks))
 for r in groups:print(r['method'],r['seed'],r['part'],r['prediction_cases'],r['primary']['complete_faces'],r['primary']['large_faces'])
if __name__=='__main__':main()