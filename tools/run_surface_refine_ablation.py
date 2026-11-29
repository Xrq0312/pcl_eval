"""Independent, preregistered surface_refine experiments. GT stays in evaluation."""
from __future__ import annotations
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from evaluate import load_gt, pred_type_of
from evaluate_large_surfaces import analyze_labels, summarize


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(8*1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--protocol',type=Path,default=Path('configs/surface_refine_v4_experiments.json'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/experiments'))
    parser.add_argument('--variants',default='')
    parser.add_argument('--seed',type=int)
    parser.add_argument('--workers',type=int,default=2)
    parser.add_argument('--audit',action='store_true')
    parser.add_argument('--scenes',default='')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    protocol=json.loads(args.protocol.read_text())
    seed=protocol['seed'] if args.seed is None else args.seed
    manifest=json.loads((root/protocol['dataset_manifest']).read_text())
    ids=sorted(s['scene_id'] for s in manifest['scenes'] if s['split']==protocol['split'])
    if args.scenes:ids=[s for s in ids if s in args.scenes.split(',')]
    if not ids:raise ValueError('No regression scenes selected')
    variants=protocol['variants']
    if args.variants:
        requested=args.variants.split(',')
        known={v['name']:v for v in variants}
        if set(requested)-set(known):raise ValueError('Unknown experiment')
        variants=[known[name] for name in requested]
    executable=root/protocol.get('executable','build-native/Release/native_primitive_fit.exe')
    samples=root/protocol['samples']
    args.output=args.output/f'seed_{seed}'
    args.output.mkdir(parents=True,exist_ok=True)
    sources=[root/'src/primitive_pipeline.cpp',root/'src/surface_refinement.inc',root/'include/pcl_eval/primitive_pipeline.hpp',
             root/'include/pcl_eval/cloud_io.hpp',root/'tools/evaluate_large_surfaces.py',Path(__file__),args.protocol,executable]
    frozen={'files':{str(p):sha(p) for p in sources},'seed':seed,'protocol':protocol,'samples':ids}
    frozen_path=args.output/'frozen_protocol.json'
    if frozen_path.exists() and json.loads(frozen_path.read_text())!=frozen:
        raise ValueError('Experiment sources changed. Use a new output directory to preserve previous evidence.')
    frozen_path.write_text(json.dumps(frozen,indent=2),encoding='utf-8')
    cache={}
    for name in ids:
        sample=samples/name;metadata=json.loads((sample/'metadata.json').read_text())
        if metadata['resolution']!=[1024,1024]:raise ValueError('Frozen size bins require 1024x1024')
        gt,_,primitives=load_gt(str(sample))
        cache[name]=(metadata,gt,{p['instance_id']:p['type'] for p in primitives},
                     {filename:sha(sample/filename) for filename in ['points.ply','pixel_map.txt','gt_labels.csv','gt_primitives.json','metadata.json']})

    def run_one(variant,name):
        metadata,gt,types,inputs=cache[name]
        sample=samples/name;folder=args.output/variant['name']/name;folder.mkdir(parents=True,exist_ok=True)
        prefix=folder/'out'
        command=[str(executable),'--input',str(sample/'points.ply'),'--pixel-map',str(sample/'pixel_map.txt'),
                 '--output-prefix',str(prefix.resolve()),'--stage','surface_refine','--repair-invalid-normals',
                 '--min-points',str(protocol['min_points']),'--distance',str(protocol['distance_ratio']*metadata['bbox_diagonal']),
                 '--seed',str(seed),'--threads',str(protocol['threads'])]
        for flag in variant['flags']:command+=['--surface-experiment',flag]
        if args.audit:command+=['--audit-candidates']
        fingerprint={'files':frozen['files'],'inputs':inputs,'command':command}
        run=folder/'run.json';records=folder/'faces.json'
        if run.exists() and records.exists() and json.loads(run.read_text())['fingerprint']==fingerprint:
            return json.loads(records.read_text())
        begin=time.perf_counter()
        with (folder/'fit.log').open('w',encoding='utf-8') as log:
            subprocess.run(command,cwd=root,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
        with Path(str(prefix)+'_labels.csv').open(newline='') as stream:
            reader=csv.reader(stream);next(reader)
            predicted=np.fromiter((int(row[-1]) for row in reader),dtype=np.int32,count=len(gt))
        if len(predicted)!=len(gt):raise ValueError('Prediction length mismatch')
        meta=json.loads(Path(str(prefix)+'_primitives.json').read_text())
        rows=analyze_labels(gt,predicted,types,pred_type_of(meta,'final'),10000,protocol['complete_coverage'],protocol['complete_purity'])
        for row in rows:
            row.update(sample=name,variant=variant['name'],seed=seed,
                       missed_iou_0_5=not row['typed_detected_iou_0_5'],
                       no_support=bool(row['coverage']<.05),
                       low_purity=bool(row['pred']>=0 and row['purity']<.95))
            if row['pred']>=0:
                values,counts=np.unique(gt[predicted==row['pred']],return_counts=True)
                contaminants=[{'gt':int(g),'points':int(n),'prediction_fraction':float(n/row['pred_points'])}
                              for g,n in zip(values,counts) if g!=row['gt'] and n/row['pred_points']>=.01]
                row['contaminants']=contaminants
                row['merged_with_other_gt']=any(c['prediction_fraction']>=.05 for c in contaminants)
            else:row.update(contaminants=[],merged_with_other_gt=False)
        if variant['name']=='baseline' and seed==1337:
            old=root/'results/v3_surface_lab/validation/native_common/surface_refine'/name
            for filename in ['out_labels.csv','out_models.csv']:
                if sha(folder/filename)!=sha(old/filename):raise ValueError('Baseline regression: '+name+' '+filename)
        records.write_text(json.dumps(rows,indent=2),encoding='utf-8')
        run.write_text(json.dumps({'fingerprint':fingerprint,'elapsed_seconds':time.perf_counter()-begin,
                                  'counts':meta['diagnostics']['proposal_counts']},indent=2),encoding='utf-8')
        return rows

    summaries={}
    for variant in variants:
        rows=[]
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            jobs={executor.submit(run_one,variant,name):name for name in ids}
            for job in as_completed(jobs):
                records=job.result();rows+=records
                big=[r for r in records if r['gt_points']>=protocol['primary_points']]
                print(f"{seed} {variant['name']} {jobs[job]} complete {sum(r['complete'] for r in big)}/{len(big)}",flush=True)
        rows.sort(key=lambda r:(r['sample'],r['gt']))
        primary=[r for r in rows if r['gt_points']>=protocol['primary_points']]
        summary={'primary':summarize(primary),'secondary_100k':summarize([r for r in rows if r['gt_points']>=100000]),
                 'low_purity':sum(r['low_purity'] for r in primary),'missed':sum(r['missed_iou_0_5'] for r in primary),
                 'no_support':sum(r['no_support'] for r in primary),'merged':sum(r['merged_with_other_gt'] for r in primary)}
        anchor=variant['anchor'];changes=[]
        if anchor:
            anchor_rows=[]
            for name in ids:anchor_rows+=json.loads((args.output/anchor/name/'faces.json').read_text())
            previous={(r['sample'],r['gt']):r for r in anchor_rows}
            for row in primary:
                before=previous[row['sample'],row['gt']]
                changes.append({'sample':row['sample'],'gt':row['gt'],'type':row['type'],
                    'before_complete':before['complete'],'after_complete':row['complete'],
                    'coverage_change':row['coverage']-before['coverage'],'purity_change':row['purity']-before['purity'],
                    'before':before,'after':row})
            summary['gained']=sum(not r['before_complete'] and r['after_complete'] for r in changes)
            summary['lost']=sum(r['before_complete'] and not r['after_complete'] for r in changes)
        (args.output/variant['name']/'paired_faces.json').write_text(json.dumps(changes,indent=2),encoding='utf-8')
        (args.output/variant['name']/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        summaries[variant['name']]=summary
        (args.output/'summary.json').write_text(json.dumps(summaries,indent=2),encoding='utf-8')
        print(json.dumps({variant['name']:summary}),flush=True)


if __name__=='__main__':main()
