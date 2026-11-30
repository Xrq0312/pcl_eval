"""Pair every visible face; never promote an average that hides complete-face losses."""
import argparse,csv,gzip,json
from pathlib import Path
import numpy as np
from evaluate_large_surfaces import summarize,analyze_labels
from surface_v6_offline import cached_gt
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v6'

def records():
 roots=[('v4',ROOT/'results/surface_refine_v5/controlled','control'),('v4',ROOT/'results/surface_refine_v5/train_b2_lm','control'),('v4',ROOT/'results/surface_refine_v5/test_b2_lm','control'),('v4',BASE/'train_extra_reference','recommended'),('lm',ROOT/'results/surface_refine_v5/controlled','b2_lm'),('lm',ROOT/'results/surface_refine_v5/train_b2_lm','b2_lm'),('lm',ROOT/'results/surface_refine_v5/test_b2_lm','b2_lm'),('lm',BASE/'extended_lm','lm')]
 for method,root,folder in roots:
  for f in root.glob('seed_*/'+folder+'/scene_*/faces.json'):yield method,f
 for root in [BASE/'regression',BASE/'fixed_competition_valid',BASE/'secondary',BASE/'r2_root',BASE/'r2_validation',BASE/'r2_train',BASE/'r2_test',BASE/'r3_root',BASE/'r3_validation',BASE/'r3_regression',BASE/'r4_root',BASE/'r4_regression',BASE/'r5_final_root',BASE/'r5_final_regression']:
  for f in root.glob('seed_*/*/scene_*/faces.json'):yield f.parent.parent.name,f

def parameters(row,file,truth,models=None):
 if 'parameter_error' in row:return row['parameter_error']
 if row['pred']<0:return {}
 m=(models if models is not None else json.loads(file.with_name('out_primitives.json').read_text())['models'])[row['pred']];g=truth[row['gt']];c=np.asarray(m['coefficients']);e={}
 if g['type']==m['type']=='cylinder':
  axis=np.asarray(g['axis_direction']);e={'radius_mm':float(1000*abs(c[6]-g['radius'])),'axis_rad':float(np.arccos(np.clip(abs(c[3:6]@axis),0,1))),'axis_offset_mm':float(1000*np.linalg.norm(np.cross(c[:3]-g['axis_point'],axis)))}
 elif g['type']==m['type']=='sphere':e={'radius_mm':float(1000*abs(c[3]-g['radius'])),'center_mm':float(1000*np.linalg.norm(c[:3]-g['center']))}
 elif g['type']==m['type']=='plane':
  axis=np.asarray(g['normal']);sgn=1 if c[:3]@axis>=0 else -1;e={'normal_rad':float(np.arccos(np.clip(abs(c[:3]@axis),0,1))),'offset_mm':float(1000*abs(sgn*c[3]+axis@np.asarray(g['point'])))}
 return e

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=BASE/'report');p.add_argument('--require-complete',action='store_true');a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
 manifest=json.loads((ROOT/'datasets/abc_geometry_v3_manifest.json').read_text());parts={s['scene_id']:s['split'] for s in manifest['scenes']};data={};truths={}
 for method,f in records():
  if not f.with_name('run.json').exists():continue
  name=f.parent.name;seed=int(f.parents[2].name.split('_')[1]);part=parts[name]
  sample=ROOT/({'train':'results/surface_refine_v5/train_samples','test':'results/surface_refine_v5/test_samples','validation':'results/abc_geometry_v3_algorithm/validation_samples'}[part])/name
  if name not in truths:truths[name]={g['instance_id']:g for g in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
  case_rows=json.loads(f.read_text());large_rows=[row for row in case_rows if row['gt_points']>=50000]
  model_data=json.loads(f.with_name('out_primitives.json').read_text())['models'] if any('parameter_error' not in row for row in large_rows) else None
  if any('merged' not in row for row in large_rows):
   truth_labels=cached_gt(sample);predicted=np.load(f.with_name('labels.npz'))['labels']
   for row in large_rows:
    if 'merged' in row:continue
    row['contaminants']=[]
    if row['pred']>=0:
     values,counts=np.unique(truth_labels[predicted==row['pred']],return_counts=True);row['contaminants']=[{'gt':int(g),'points':int(n),'fraction':float(n/row['pred_points'])} for g,n in zip(values,counts) if g!=row['gt'] and n/row['pred_points']>=.01]
    row['merged']=any(c['fraction']>=.05 for c in row['contaminants'])
  for row in large_rows:
   record=dict(row,method=method,seed=seed,split=part,path=str(f.relative_to(ROOT)));record['parameter_error']=parameters(row,f,truths[name],model_data);key=(method,seed,name,row['gt'])
   if key in data and data[key]['coverage']!=record['coverage']:raise ValueError('duplicate case differs')
   data[key]=record
 methods=sorted(set(k[0] for k in data));summaries=[];paired=[];groups={}
 for row in data.values():groups.setdefault((row['method'],row['seed'],'all'),[]).append(row);groups.setdefault((row['method'],row['seed'],row['split']),[]).append(row)
 for (method,seed,part),rows in sorted(groups.items()):
  summary={'method':method,'seed':seed,'split':part,'scenes_with_large_faces':len({r['sample'] for r in rows}),**summarize(rows),'mean_purity':float(np.mean([r['purity'] for r in rows])),'missed':sum(not r['typed_detected_iou_0_5'] for r in rows),'unassigned_faces':sum(r['coverage']<.05 for r in rows),'merged':sum(r.get('merged',False) for r in rows)}
  for parameter in ['radius_mm','axis_rad','axis_offset_mm','center_mm','normal_rad','offset_mm']:
   values=[r['parameter_error'][parameter] for r in rows if parameter in r['parameter_error']]
   if values:summary[parameter]={'median':float(np.median(values)),'max':max(values),'count':len(values)}
  summary['by_type']={kind:summarize([r for r in rows if r['type']==kind]) for kind in ['plane','sphere','cylinder']}
  summary['point_weighted_purity']=sum(r['purity']*r['gt_points'] for r in rows)/max(1,sum(r['gt_points'] for r in rows))
  summaries.append(summary)
 comparisons=[];protocol=json.loads((ROOT/'configs/surface_refine_v6_experiments.json').read_text())
 for revision in ['r2','r3','r4','r5']:protocol['anchors'].update(json.loads((ROOT/f'configs/surface_refine_v6_{revision}_experiments.json').read_text())['anchors'])
 for method in methods:
  anchors=sorted(set(['v4','lm']+([protocol['anchors'][method]] if protocol['anchors'].get(method) else [])))
  for anchor in anchors:
   if anchor==method:continue
   for seed in [1337,2027,7331]:
    current=[r for k,r in data.items() if k[:2]==(method,seed)];pairs=[]
    for after in current:
     before=data.get((anchor,seed,after['sample'],after['gt']))
     if not before:continue
     pair={'method':method,'anchor':anchor,'seed':seed,'sample':after['sample'],'gt':after['gt'],'type':after['type'],'split':after['split'],'before':before,'after':after,'delta_coverage':after['coverage']-before['coverage'],'delta_purity':after['purity']-before['purity'],'delta_fragments':after['substantial_prediction_fragments']-before['substantial_prediction_fragments'],'gain':after['complete'] and not before['complete'],'loss':before['complete'] and not after['complete']}
     pairs.append(pair)
    if not pairs:continue
    paired.extend(pairs);comparisons.append({'method':method,'anchor':anchor,'seed':seed,'paired_scenes':len({r['sample'] for r in pairs}),'paired_large_faces':len(pairs),'complete_gains':sum(r['gain'] for r in pairs),'complete_losses':sum(r['loss'] for r in pairs),'worst_coverage':min(pairs,key=lambda r:r['delta_coverage']),'worst_purity':min(pairs,key=lambda r:r['delta_purity']),'complete_exchanges':[r for r in pairs if r['gain'] or r['loss']]})
 # Separate paired synthetic reports, labels evaluated only in this offline tool.
 synthetic=[]
 for item in json.loads((BASE/('synthetic_verified/synthetic_segments.json' if (BASE/'synthetic_verified/synthetic_segments.json').exists() else 'synthetic_final/synthetic_segments.json' if (BASE/'synthetic_final/synthetic_segments.json').exists() else 'synthetic_corrected/synthetic_segments.json')).read_text()):
  rows=analyze_labels(np.asarray(item['truth']),np.asarray(item['labels']),dict(enumerate(item['types'])),{i:m['type'] for i,m in enumerate(item['models'])},30,.95,.95)
  for row in rows:synthetic.append(dict(row,seed=item['seed'],scenario=item['scenario'],method=item['policy']))
 (a.output/'summary.json').write_text(json.dumps(summaries,indent=2));(a.output/'comparisons.json').write_text(json.dumps(comparisons,indent=2));(a.output/'synthetic_segmentation.json').write_text(json.dumps(synthetic,indent=2))
 with gzip.open(a.output/'paired_faces.json.gz','wt') as stream:json.dump(paired,stream)
 with gzip.open(a.output/'all_faces.json.gz','wt') as stream:json.dump(list(data.values()),stream)
 status={'cases':{m:len({(k[1],k[2]) for k in data if k[0]==m}) for m in methods},'primary_faces':{m:sum(k[0]==m for k in data) for m in methods},'expected_full100_cases_per_method':300,'note':'Status counts scenes containing >=50k regular faces; cases without a primary face are still required and counted separately below.'}
 status['completed_prediction_cases']={m:len({(f.parents[2].name,f.parent.name) for method,f in records() if method==m and f.with_name('run.json').exists()}) for m in methods}
 (a.output/'status.json').write_text(json.dumps(status,indent=2));print(json.dumps(status,indent=2))
 if a.require_complete and any(status['completed_prediction_cases'].get(m)!=300 for m in ['v4','lm','c1','c2','c2_curve','c1_surface','c1_sweep']):raise ValueError('100-scene/3-seed regression is incomplete')
if __name__=='__main__':main()
