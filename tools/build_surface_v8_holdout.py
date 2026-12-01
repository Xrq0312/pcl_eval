"""Freeze and render genuinely source-disjoint CAD holdout scenes, without detector scores."""
import argparse,copy,hashlib,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from abc_dataset_builder.config import load_config
from abc_dataset_builder.scene import _ground_transform
from abc_dataset_builder.render import generate_dataset

def fingerprint(a):
    return tuple([a['face_count'],*(format(float(x),'.8g') for x in sorted(a['dimensions_m'])),
        format(a['volume_m3'],'.8g'),format(a['total_area_m2'],'.8g'),
        tuple(sorted((f['type'],format(f['area_m2'],'.8g'),format(f.get('radius',0),'.8g')) for f in a['faces']))])
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--render',action='store_true');a=p.parse_args()
    root=Path('results/surface_refine_v8/independent');root.mkdir(parents=True,exist_ok=True)
    assets=[json.loads(x) for x in Path('data/abc_geometry_v1/catalog.jsonl').read_text().splitlines()]
    used_ids=set();used_hashes=set()
    for file in list(Path('datasets').glob('*manifest.json'))+[Path('results/surface_refine_v6/holdout/manifest.json'),Path('results/surface_refine_v7/independent/manifest.json')]:
        try:data=json.loads(file.read_text())
        except (ValueError,UnicodeError):continue
        for scene in data.get('scenes',[]):
            for obj in scene.get('objects',[]):used_ids.add(obj['source_model_id']);used_hashes.add(obj.get('source_sha256',''))
    used_fingerprints={fingerprint(x) for x in assets if x['source_model_id'] in used_ids or x['source_sha256'] in used_hashes}
    candidates=[x for x in assets if x['source_model_id'] not in used_ids and x['source_sha256'] not in used_hashes and
        fingerprint(x) not in used_fingerprints and x['valid_brep'] and x['face_count']<=40 and x['regular_area_fraction']>=.6 and
        max(x['dimensions_m'])/max(min(x['dimensions_m']),1e-9)<12 and .01<x['diagonal_m']<1.]
    candidates.sort(key=lambda x:hashlib.sha256(('v8-independent-20261201/'+x['asset_id']).encode()).hexdigest())
    selected=[];seen=set();seen_fp=set()
    for kind in ['sphere','cylinder','plane']:
        pool=[x for x in candidates if x['surface_counts'][kind]>0]
        for asset in pool:
            if asset['source_model_id'] in seen or fingerprint(asset) in seen_fp:continue
            selected.append((kind,asset));seen.add(asset['source_model_id']);seen_fp.add(fingerprint(asset))
            if sum(k==kind for k,_ in selected)==2:break
        if sum(k==kind for k,_ in selected)!=2:raise ValueError('Insufficient disjoint sources: '+kind)
    config=load_config('configs/abc_dataset_v3.yaml');config=copy.deepcopy(config)
    config['dataset']['id']='abc_geometry_v8_independent';config['dataset']['num_scenes']=6
    config['paths'].update(output=str(root/'scenes'),manifest=str(root/'manifest.json'),report=str(root/'report'))
    scenes=[]
    for index,(kind,asset) in enumerate(selected):
        resolutions=[[1024,1024]]
        scenes.append({'scene_id':f'scene_{300001+index:06d}','scene_index':300001+index,'split':'new_holdout',
            'seed':20261201+index,'difficulty':'simple','layout':'single','camera_hint':None,'resolutions':resolutions,
            'camera_frame_margin':config['camera']['frame_margin'],'requested_object_count':1,'stratum':kind,
            'objects':[{'object_id':1,'asset_id':asset['asset_id'],'source_model_id':asset['source_model_id'],
                'source_step':asset['source_step'],'source_sha256':asset['source_sha256'],'solid_index':asset['solid_index'],
                'face_count':asset['face_count'],'first_instance_id':1,'world_from_cad':_ground_transform(asset,[0,0],index*.618).tolist()}]})
    manifest={'dataset_id':config['dataset']['id'],'catalog':'data/abc_geometry_v1/catalog.jsonl','scenes':scenes,
        'quality_policy':config['quality'],'camera_policy':config['camera'],'selection':'Predeclared geometry/source filters, never detector or GT evaluation scores.',
        'exclusion':{'historical_source_ids':sorted(used_ids),'historical_step_sha256':sorted(used_hashes),
            'selected_sources':sorted(seen),'source_overlap':len(seen&used_ids),'step_hash_overlap':len({x['source_sha256'] for _,x in selected}&used_hashes),
            'geometry_fingerprint_overlap':len(seen_fp&used_fingerprints)}}
    file=root/'manifest.json'
    if file.exists() and json.loads(file.read_text())!=manifest:
        previous=json.loads(file.read_text())
        for item in previous['scenes']:
            if item['camera_hint']=='generic':item['camera_hint']=None
        if previous!=manifest:raise ValueError('Frozen holdout sources/parameters changed')
    file.write_text(json.dumps(manifest,indent=2));(root/'config.json').write_text(json.dumps(config,indent=2))
    print('FROZEN 6 new source-disjoint CAD scenes; 6 renders; no source/hash/exact geometry-fingerprint overlap.',flush=True)
    if a.render:
        result=generate_dataset(file,config);(root/'generation.json').write_text(json.dumps(result,indent=2));print(result,flush=True)
        if result['failed_scenes']:raise ValueError('New holdout generation failed; do not select replacements using detector scores')
if __name__=='__main__':main()
