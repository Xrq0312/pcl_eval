"""Offline lifecycle attribution; never imported by the detector."""
import json,struct,sys
from pathlib import Path
import numpy as np
from evaluate import load_gt
ROOT=Path(__file__).resolve().parents[1]
ORDER=['initial','joint_0','joint_1','pre_surface','surface_fitted','surface_grow_0','surface_grow_1','surface_merged','surface_competed','final']

def main():
 base=ROOT/'results/surface_refine_v6/root_trace';records=[]
 for name,g in [('scene_000045',41),('scene_000067',1),('scene_000065',46),('scene_000065',48)]:
  samples='results/abc_geometry_v3_algorithm/validation_samples' if name=='scene_000065' else 'results/surface_refine_v5/test_samples'
  gt,*_=load_gt(str(ROOT/samples/name));mask=gt==g;total=int(mask.sum())
  for folder in sorted(base.glob('seed_*/*/'+name)):
   if not (folder/'run.json').exists():continue
   stages=[]
   for stage in ORDER:
    prefix=folder/('out_stage_'+stage);file=Path(str(prefix)+'.json')
    if not file.exists():continue
    models=json.loads(file.read_text());label_file=Path(str(prefix)+'.labels.bin');entries=[]
    if label_file.exists():
     labels=np.fromfile(label_file,dtype=np.int32)
     for k,model in enumerate(models):
      intersection=int(np.count_nonzero(mask&(labels==k)));size=int(np.count_nonzero(labels==k))
      if not intersection:continue
      entries.append({'label':k,'audit_id':model['id'],'type':model['type'],'coverage':intersection/total,'purity':intersection/max(1,size),'coefficients':model['coefficients'],'fit_threshold':model['fit_threshold'],'rmse':model['rmse'],'support':size,'source':model['source']})
     ownership='exclusive actual labels'
    else:
     with Path(str(prefix)+'.supports.bin').open('rb') as stream:
      for k,model in enumerate(models):
       size=struct.unpack('<Q',stream.read(8))[0];indices=np.frombuffer(stream.read(size*4),dtype=np.int32);intersection=int(np.count_nonzero(mask[indices]))
       if not intersection:continue
       entries.append({'label':k,'audit_id':model['id'],'type':model['type'],'coverage':intersection/total,'purity':intersection/max(1,size),'coefficients':model['coefficients'],'fit_threshold':model['fit_threshold'],'rmse':model['rmse'],'support':int(size),'source':model['source']})
     ownership='potential support, overlapping alternatives; not label fragmentation'
    entries.sort(key=lambda x:-x['coverage']);stages.append({'stage':stage,'ownership':ownership,'substantial_versions':sum(e['coverage']>=.05 for e in entries),'models':entries[:8]})
   faces=json.loads((folder/'faces.json').read_text());row=next((r for r in faces if r['gt']==g),None)
   records.append({'case':str(folder.relative_to(base)),'gt':g,'gt_points':total,'final':row,'stages':stages})
 output=ROOT/'results/surface_refine_v6/root_attribution.json';output.write_text(json.dumps(records,indent=2))
 for r in records:
  if r['case'].split('\\')[1] not in ('v4','lm'):continue
  print(r['case'],r['gt'],[(s['stage'],round(s['models'][0]['coverage'],4) if s['models'] else 0,s['substantial_versions']) for s in r['stages'] if s['ownership'].startswith('exclusive')])
if __name__=='__main__':main()
