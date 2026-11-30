"""Verify frozen-state controls and extract stage/transaction attribution offline."""
import json,sys
from pathlib import Path
import numpy as np
from surface_v6_offline import cached_gt
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v6';RUN=BASE/'r5_final_root'
FOCUS={'scene_000045':[41],'scene_000065':[46,48],'scene_000067':[1]}

def main():
 checks=[];rows=[]
 for seed in [1337,2027,7331]:
  for name,gids in FOCUS.items():
   folder=RUN/f'seed_{seed}/c1_sweep'/name
   for suffix,control in [('v4','v4'),('lm','lm'),('curve','c2_curve')]:
    internal=np.fromfile(folder/f'out_{suffix}_stage_surface_transaction_final.labels.bin',dtype=np.int32)
    expected=np.load(RUN/f'seed_{seed}'/control/name/'labels.npz')['labels']
    equal=np.array_equal(internal,expected);checks.append({'seed':seed,'sample':name,'internal_state':suffix,'control':control,'byte_identical_labels':equal})
    if not equal:raise ValueError('State differs from control '+str(checks[-1]))
   for method in ['c2_curve','c1_surface']:
    previous=BASE/'r4_regression'/f'seed_{seed}'/method/name/'run.json'
    a=json.loads(previous.read_text());b=json.loads((RUN/f'seed_{seed}'/method/name/'run.json').read_text())
    same=all(a[k]==b[k] for k in ['prediction_csv_sha256','model_csv_sha256'])
    checks.append({'seed':seed,'sample':name,'control':method,'r4_r5_byte_identical_predictions_and_models':same})
    if not same:raise ValueError('Memory-only revision changed result')
   sample=ROOT/('results/abc_geometry_v3_algorithm/validation_samples' if name=='scene_000065' else 'results/surface_refine_v5/test_samples')/name
   gt=cached_gt(sample)
   for method in ['v4','lm','c2_curve','c1_surface','c1_sweep']:
    case=RUN/f'seed_{seed}'/method/name;meta=json.loads((case/'out_primitives.json').read_text());final=json.loads((case/'faces.json').read_text())
    for gid in gids:
     mask=gt==gid;total=int(mask.sum());stages=[]
     for file in sorted(case.glob('*.labels.bin')):
      labels=np.fromfile(file,dtype=np.int32);models=json.loads(file.with_suffix('').with_suffix('.json').read_text());entries=[]
      for k,m in enumerate(models):
       count=int(np.count_nonzero(mask&(labels==k)))
       if count:entries.append({'label':k,'audit_id':m['id'],'type':m['type'],'coverage':count/total,'purity':count/max(1,int(np.count_nonzero(labels==k))),'coefficients':m['coefficients'],'fit_threshold':m['fit_threshold'],'rmse':m['rmse']})
      entries.sort(key=lambda r:-r['coverage']);stages.append({'file':file.name,'substantial_fragments':sum(e['coverage']>=.05 for e in entries),'models':entries[:5]})
     metrics=[e for e in meta['diagnostics']['candidate_audit'] if 'c1_surface_validation' in e['event']]
     transactions={file.name:[json.loads(s) for s in file.read_text().splitlines()] for file in case.glob('*_surface_transactions.jsonl')}
     rows.append({'seed':seed,'sample':name,'gt':gid,'method':method,'final':next(r for r in final if r['gt']==gid),'stages':stages,'transaction_validation':metrics,'transactions':transactions})
 result={'control_checks':checks,'rows':rows};(BASE/'final_root_attribution.json').write_text(json.dumps(result,indent=2));print('Verified',len(checks),'frozen-state controls; attributed',len(rows),'face/method/seed cases')
if __name__=='__main__':main()