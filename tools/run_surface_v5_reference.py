"""Run unchanged v4 profiles on predeclared extra data; keep compact outputs."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import csv
import json
import os
from pathlib import Path
import subprocess
import time
import numpy as np
from evaluate import load_gt,pred_type_of
from evaluate_large_surfaces import analyze_labels,summarize
from run_surface_refine_ablation import sha

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--samples',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--seeds',default='1337');p.add_argument('--profiles',default='recommended')
    p.add_argument('--workers',type=int,default=3);p.add_argument('--split',choices=['train','test'],required=True)
    p.add_argument('--freeze',type=Path)
    a=p.parse_args();root=Path(__file__).resolve().parents[1]
    if a.split=='test' and (a.freeze is None or not a.freeze.exists()):raise ValueError('Test requires a pre-existing frozen decision')
    manifest=json.loads((root/'datasets/abc_geometry_v3_manifest.json').read_text())
    names=sorted(s['scene_id'] for s in manifest['scenes'] if s['split']==a.split)
    actual=sorted(p.name for p in a.samples.glob('scene_*') if (p/'points.ply').exists())
    if actual!=names:raise ValueError('Expanded data does not match source-disjoint manifest split')
    exe=root/'results/surface_refine_v5/frozen/native_v4.exe';version=sha(exe)
    flags={'recommended':['recommended'],'conservative':['compact_memory','safe','surface_connectivity'],'v3':['compact_memory']}
    a.output.mkdir(parents=True,exist_ok=True)
    decision={'split':a.split,'ids':names,'seeds':a.seeds,'profiles':a.profiles,'exe_sha256':version,
              'test_freeze_sha256':sha(a.freeze) if a.freeze else None}
    (a.output/'dataset_plan.json').write_text(json.dumps(decision,indent=2))
    def run(job):
        profile,seed,name=job;sample=a.samples/name;meta=json.loads((sample/'metadata.json').read_text())
        out=a.output/f'seed_{seed}'/profile/name;out.mkdir(parents=True,exist_ok=True);prefix=(out/'out').resolve()
        command=[str(exe),'--input',str((sample/'points.ply').resolve()),'--pixel-map',str((sample/'pixel_map.txt').resolve()),
            '--output-prefix',str(prefix),'--stage','surface_refine','--repair-invalid-normals','--distance',str(.005*meta['bbox_diagonal']),
            '--min-points','1000','--seed',str(seed),'--threads','4']
        for flag in flags[profile]:command+=['--surface-experiment',flag]
        fingerprint={'command':command,'exe':version,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt')}
        marker=out/'run.json'
        if marker.exists():
            if json.loads(marker.read_text())['fingerprint']!=fingerprint:raise ValueError('Reference changed')
            return profile,seed,name,json.loads((out/'faces.json').read_text())
        start=time.perf_counter()
        environment=os.environ.copy();environment['PATH']=str(root/'build-native/Release')+os.pathsep+environment.get('PATH','')
        with (out/'fit.log').open('w') as log:subprocess.run(command,env=environment,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=3600)
        metadata=json.loads(Path(str(prefix)+'_primitives.json').read_text())
        gt,_,primitives=load_gt(str(sample))
        label_path=Path(str(prefix)+'_labels.csv')
        with label_path.open(newline='') as stream:
            reader=csv.reader(stream);next(reader);pred=np.fromiter((int(r[-1]) for r in reader),dtype=np.int32,count=len(gt))
        rows=analyze_labels(gt,pred,{p['instance_id']:p['type'] for p in primitives},pred_type_of(metadata,'final'),10000,.95,.95)
        for row in rows:row.update(sample=name,seed=seed,method=profile)
        (out/'faces.json').write_text(json.dumps(rows,indent=2));np.savez_compressed(out/'labels.npz',labels=pred)
        marker.write_text(json.dumps({'fingerprint':fingerprint,'seconds':time.perf_counter()-start,
            'prediction_csv_sha256':sha(label_path),'model_csv_sha256':sha(Path(str(prefix)+'_models.csv'))},indent=2))
        if label_path.resolve().is_relative_to(a.output.resolve()):label_path.unlink()
        return profile,seed,name,rows
    jobs=[(profile,int(seed),name) for profile in a.profiles.split(',') for seed in a.seeds.split(',') for name in names]
    combined={}
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        for future in as_completed([pool.submit(run,job) for job in jobs]):
            profile,seed,name,rows=future.result();combined.setdefault((profile,seed),[]).extend(rows)
            print(profile,seed,name,flush=True)
    result=[]
    for (profile,seed),rows in sorted(combined.items()):
        result.append({'method':profile,'seed':seed,'split':a.split,'scenes':len(names),
            'primary':summarize([r for r in rows if r['gt_points']>=50000]),
            'secondary':summarize([r for r in rows if r['gt_points']>=10000])})
    (a.output/'summary.json').write_text(json.dumps(result,indent=2));print(json.dumps(result),flush=True)
if __name__=='__main__':main()
