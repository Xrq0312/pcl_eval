"""Check that all 100 adapted inputs/GT still match original v3 render data."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from adapt_abc_geometry import primitive_for_evaluator,TYPE_NAMES

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    base=Path('results/surface_refine_v5');manifest=json.loads(Path('datasets/abc_geometry_v3_manifest.json').read_text());rows=[]
    folders={'train':base/'train_samples','validation':Path('results/abc_geometry_v3_algorithm/validation_samples'),'test':base/'test_samples'}
    old_evaluator=None
    for scene in manifest['scenes']:
        name,split=scene['scene_id'],scene['split'];sample=folders[split]/name;meta=json.loads((sample/'metadata.json').read_text());render=Path(meta['source_render'])
        hashes={f:sha(sample/f) for f in ['points.ply','pixel_map.txt','gt_labels.csv','gt_primitives.json','metadata.json']}
        assert hashes['points.ply']==sha(render/'pointcloud.ply'),name+' point cloud changed'
        with (sample/'gt_labels.csv').open(newline='') as f:
            records=csv.reader(f);next(records);values=list(records)
        ids=np.fromiter((int(r[1]) for r in values),dtype=np.int32);types=np.array([r[2] for r in values])
        assert all(int(r[0])==i for i,r in enumerate(values)),name+' point order changed'
        with np.load(render/'point_labels.npz') as original:
            assert np.array_equal(ids,original['instance_id']),name+' GT IDs changed'
            assert np.array_equal(types,np.array([TYPE_NAMES[int(x)] for x in original['type_id']])),name+' GT types changed'
        source=[primitive_for_evaluator(p) for p in json.loads((render/'primitives.json').read_text())['primitives']]
        assert source==json.loads((sample/'gt_primitives.json').read_text())['primitives'],name+' GT parameters changed'
        legacy_match=None
        if split=='validation':
            old=json.loads((Path('results/surface_refine_v4/experiments_r1/seed_1337/baseline')/name/'run.json').read_text())['fingerprint']
            assert hashes==old['inputs'],name+' changed since v4'
            old_evaluator=next(v for k,v in old['files'].items() if k.endswith('evaluate_large_surfaces.py'))
            legacy_match=True
        rows.append({'sample':name,'split':split,'points':len(ids),'sha256':hashes,'original_render_matches':True,'v4_fingerprint_matches':legacy_match})
    assert len(rows)==100 and old_evaluator==sha('tools/evaluate_large_surfaces.py')
    (base/'gt_sources_verified.json').write_text(json.dumps({'scope':'All GT IDs/types/parameters and point order match original render data; validation15 bytes and evaluator match v4.',
        'evaluator_sha256':old_evaluator,'samples':rows},indent=2));print('Verified 100 unchanged source inputs/GT; original validation15 and evaluator fingerprints match v4.')
if __name__=='__main__':main()
