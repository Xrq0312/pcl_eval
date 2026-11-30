"""Verify unchanged regression bytes and new holdout provenance/GT materialization."""
import csv,json
from pathlib import Path
import numpy as np
from adapt_abc_geometry import primitive_for_evaluator,TYPE_NAMES
from run_surface_refine_ablation import sha
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v6'
def main():
 old=json.loads((ROOT/'results/surface_refine_v5/gt_sources_verified.json').read_text());rows=[]
 folders={'train':ROOT/'results/surface_refine_v5/train_samples','test':ROOT/'results/surface_refine_v5/test_samples','validation':ROOT/'results/abc_geometry_v3_algorithm/validation_samples'}
 for item in old['samples']:
  sample=folders[item['split']]/item['sample'];hashes={name:sha(sample/name) for name in item['sha256']}
  if hashes!=item['sha256']:raise ValueError('regression data changed: '+str(sample))
  rows.append({'sample':item['sample'],'split':item['split'],'sha256':hashes,'original_v5_fingerprint_matches':True})
 if len(rows)!=100 or sha(ROOT/'tools/evaluate_large_surfaces.py')!=old['evaluator_sha256']:raise ValueError('evaluation contract changed')
 holdout=json.loads((BASE/'holdout/manifest.json').read_text());exclusion=holdout['exclusion']
 for name in ['source_overlap','step_hash_overlap','geometry_fingerprint_overlap']:
  if exclusion[name]:raise ValueError('CAD leakage: '+name)
 new=[]
 for samples in ['samples','high_samples']:
  for sample in sorted((BASE/'holdout'/samples).glob('scene_*')):
   metadata=json.loads((sample/'metadata.json').read_text());render=Path(metadata['source_render']);hashes={name:sha(sample/name) for name in ['points.ply','pixel_map.txt','gt_labels.csv','gt_primitives.json','metadata.json']}
   if hashes['points.ply']!=sha(render/'pointcloud.ply'):raise ValueError('point cloud changed')
   with np.load(render/'point_labels.npz') as source:
    ids=source['instance_id'];types=source['type_id'];pixels=source['pixel_index']
   with (sample/'gt_labels.csv').open(newline='') as stream:
    reader=csv.reader(stream);next(reader);count=0
    for count,row in enumerate(reader,1):
     j=count-1
     if int(row[0])!=j or int(row[1])!=ids[j] or row[2]!=TYPE_NAMES[int(types[j])]:raise ValueError('GT mismatch')
   if count!=len(ids):raise ValueError('GT count mismatch')
   with (sample/'pixel_map.txt').open() as stream:
    width,height=map(int,stream.readline().split());mapping=np.fromstring(stream.read(),dtype=np.int32,sep=' ')
   if not np.array_equal(mapping[pixels],np.arange(len(ids))) or np.count_nonzero(mapping>=0)!=len(ids):raise ValueError('point order/map mismatch')
   expected=[primitive_for_evaluator(p) for p in json.loads((render/'primitives.json').read_text())['primitives']]
   if expected!=json.loads((sample/'gt_primitives.json').read_text())['primitives']:raise ValueError('CAD GT parameters changed')
   new.append({'sample':sample.name,'resolution':[width,height],'points':len(ids),'sha256':hashes,'original_render_and_gt_match':True})
 result={'regression':rows,'new_holdout':new,'exclusion':exclusion,'pre_detection_generation':json.loads((BASE/'holdout/generation.json').read_text()),'evaluator_sha256':old['evaluator_sha256']}
 (BASE/'data_verified.json').write_text(json.dumps(result,indent=2));print('Verified',len(rows),'unchanged regression scenes and',len(new),'new source-disjoint render adaptations; GT and evaluator unchanged.')
if __name__=='__main__':main()
