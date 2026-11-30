"""Frozen-candidate downstream ablations; GT is loaded only after detection."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import csv
import json
from pathlib import Path
import subprocess
import time

import numpy as np
from evaluate import load_gt,pred_type_of
from evaluate_large_surfaces import analyze_labels,summarize
from run_surface_refine_ablation import sha

ROOT=Path(__file__).resolve().parents[1]
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--variants',default='control,b1,b2_lm,b2_huber,b2_confidence,b3,b4,b5')
    parser.add_argument('--seeds',default='1337,2027,7331')
    parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--scenes',default='')
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/regression'))
    parser.add_argument('--samples',type=Path,default=Path('results/abc_geometry_v3_algorithm/validation_samples'))
    parser.add_argument('--reference',type=Path,default=Path('results/surface_refine_v4/final_verification'))
    parser.add_argument('--reference-method',default='recommended')
    args=parser.parse_args();protocol=json.loads((ROOT/'configs/surface_refine_v5_experiments.json').read_text())
    variants=args.variants.split(',');seeds=list(map(int,args.seeds.split(',')))
    if set(variants)-set(protocol['variants']):raise ValueError('Unknown variant')
    ids=sorted(p.name for p in args.samples.glob('scene_*') if (p/'points.ply').exists())
    if args.scenes:ids=[name for name in ids if name in args.scenes.split(',')]
    sources=[ROOT/p for p in ['src/primitive_pipeline.cpp','src/surface_refinement.inc','src/surface_geometric_v5.inc',
        'src/surface_competition_v5.inc','include/pcl_eval/primitive_pipeline.hpp','include/pcl_eval/cloud_io.hpp',
        'tools/evaluate_large_surfaces.py','tools/run_surface_v5.py','configs/surface_refine_v5_experiments.json','build-native/Release/native_surface_refine_v5.exe']]
    frozen={str(p.relative_to(ROOT)):sha(p) for p in sources}
    args.output.mkdir(parents=True,exist_ok=True)
    marker=args.output/'frozen_sources.json'
    if marker.exists() and json.loads(marker.read_text())!=frozen:raise ValueError('Sources changed: choose a new output directory')
    marker.write_text(json.dumps(frozen,indent=2))
    def run(job):
        method,seed,name=job;sample=args.samples/name
        metadata=json.loads((sample/'metadata.json').read_text())
        reference=args.reference/f'seed_{seed}'/args.reference_method/name
        candidates=reference/'out_primitives.json'
        folder=args.output/f'seed_{seed}'/method/name;folder.mkdir(parents=True,exist_ok=True)
        prefix=(folder/'out').resolve()
        command=[str(ROOT/'build-native/Release/native_surface_refine_v5.exe'),'--input',str((sample/'points.ply').resolve()),
            '--pixel-map',str((sample/'pixel_map.txt').resolve()),'--output-prefix',str(prefix),'--stage','surface_refine',
            '--repair-invalid-normals','--min-points','1000','--distance',str(.005*metadata['bbox_diagonal']),
            '--seed',str(seed),'--threads','4','--surface-experiment','recommended','--accepted-candidates',str(candidates.resolve()),'--audit-candidates']
        for flag in protocol['variants'][method]:command+=['--surface-experiment',flag]
        fingerprint={'sources':frozen,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt'),
            'candidate_file':sha(candidates),'command':command}
        runfile=folder/'run.json';facesfile=folder/'faces.json'
        if runfile.exists() and facesfile.exists():
            if json.loads(runfile.read_text())['fingerprint']!=fingerprint:raise ValueError('Case fingerprint changed')
            return method,seed,name,json.loads(facesfile.read_text())
        begin=time.perf_counter()
        with (folder/'fit.log').open('w') as log:subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=3600)
        labels=Path(str(prefix)+'_labels.csv');models=Path(str(prefix)+'_models.csv')
        identical=None
        if method=='control' and (reference/'out_labels.csv').exists():
            identical=sha(labels)==sha(reference/'out_labels.csv') and sha(models)==sha(reference/'out_models.csv')
            if not identical:raise ValueError('Frozen candidate replay differs from v4: '+str(job))
        elif method=='control' and (reference/'run.json').exists():
            expected=json.loads((reference/'run.json').read_text())
            identical=sha(labels)==expected['prediction_csv_sha256'] and sha(models)==expected['model_csv_sha256']
            if not identical:raise ValueError('Frozen compact reference replay differs: '+str(job))
        # Only this offline section reads GT.
        gt,_,primitives=load_gt(str(sample));types={p['instance_id']:p['type'] for p in primitives}
        with labels.open(newline='') as stream:
            reader=csv.reader(stream);next(reader);pred=np.fromiter((int(r[-1]) for r in reader),dtype=np.int32,count=len(gt))
        meta=json.loads(Path(str(prefix)+'_primitives.json').read_text())
        rows=analyze_labels(gt,pred,types,pred_type_of(meta,'final'),10000,.95,.95)
        for row in rows:
            row.update(sample=name,method=method,seed=seed,no_support=bool(row['coverage']<.05),missed=not row['typed_detected_iou_0_5'])
            row['contaminants']=[]
            if row['pred']>=0:
                values,counts=np.unique(gt[pred==row['pred']],return_counts=True)
                row['contaminants']=[{'gt':int(g),'points':int(n),'fraction':float(n/row['pred_points'])}
                    for g,n in zip(values,counts) if g!=row['gt'] and n/row['pred_points']>=.01]
            row['merged']=any(r['fraction']>=.05 for r in row['contaminants'])
        facesfile.write_text(json.dumps(rows,indent=2))
        np.savez_compressed(folder/'labels.npz',labels=pred)
        runfile.write_text(json.dumps({'fingerprint':fingerprint,'seconds':time.perf_counter()-begin,
            'reference_byte_identical':identical,'prediction_csv_sha256':sha(labels),'model_csv_sha256':sha(models)},indent=2))
        # Regenerable output only; avoid accumulating hundreds of ASCII clouds.
        if labels.resolve().is_relative_to(args.output.resolve()):labels.unlink()
        return method,seed,name,rows
    jobs=[(method,seed,name) for method in variants for seed in seeds for name in ids]
    aggregate={}
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures=[pool.submit(run,job) for job in jobs]
        for future in as_completed(futures):
            method,seed,name,rows=future.result();aggregate.setdefault((method,seed),[]).extend(rows)
            print(method,seed,name,'complete',sum(r['complete'] for r in rows if r['gt_points']>=50000),flush=True)
    summaries=[]
    for (method,seed),rows in sorted(aggregate.items()):
        large=[r for r in rows if r['gt_points']>=50000]
        summary={'method':method,'seed':seed,'scenes':len(ids),**summarize(large)}
        summary.update(complete_100k=summarize([r for r in rows if r['gt_points']>=100000]),
            missed=sum(r['missed'] for r in large),no_support=sum(r['no_support'] for r in large),merged=sum(r['merged'] for r in large))
        summaries.append(summary);print(json.dumps(summary),flush=True)
    (args.output/'summary.json').write_text(json.dumps(summaries,indent=2))
if __name__=='__main__':main()
