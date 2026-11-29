"""Single-variable end-to-end test of removing the joint support-size prior."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import csv
import json
from pathlib import Path
import subprocess
import numpy as np
from evaluate import load_gt,pred_type_of
from evaluate_large_surfaces import analyze_labels,summarize
from run_surface_refine_ablation import sha


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=1337)
    parser.add_argument('--anchor-root',type=Path,default=Path('results/surface_refine_v4/experiments_r1'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/prior_ablation'))
    parser.add_argument('--fits-only',action='store_true',help='Generate/evaluate fits now; pair against the anchor after it completes')
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    protocol=json.loads((root/'configs/surface_refine_v4_experiments.json').read_text())
    samples=root/protocol['samples'];executable=root/'build-native/Release/native_surface_competition_probe.exe'
    ids=sorted(json.loads((args.anchor_root/f'seed_{args.seed}'/'frozen_protocol.json').read_text())['samples'])
    destination=args.output/f'seed_{args.seed}';destination.mkdir(parents=True,exist_ok=True)
    versions={str(p):sha(p) for p in [executable,Path(__file__),root/'src/surface_competition_probe.cpp',root/'build-native/Release/primitive_core.lib']}
    def run(name):
        sample=samples/name;folder=destination/name;folder.mkdir(parents=True,exist_ok=True)
        metadata=json.loads((sample/'metadata.json').read_text());prefix=folder/'out'
        command=[str(executable),'--input',str(sample/'points.ply'),'--pixel-map',str(sample/'pixel_map.txt'),
                 '--output-prefix',str(prefix.resolve()),'--distance',str(.005*metadata['bbox_diagonal']),
                 '--min-points','1000','--seed',str(args.seed),'--threads','4','--repair-invalid-normals',
                 '--surface-experiment','compact_memory','--surface-experiment','correctness','--joint-support-prior','0']
        fingerprint={'versions':versions,'command':command,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt')}
        cache=folder/'run.json';records=folder/'faces.json'
        if cache.exists() and records.exists() and json.loads(cache.read_text())==fingerprint:return json.loads(records.read_text())
        with (folder/'fit.log').open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
        gt,_,primitives=load_gt(str(sample));types={p['instance_id']:p['type'] for p in primitives}
        with (folder/'out_labels.csv').open(newline='') as stream:
            reader=csv.reader(stream);next(reader);pred=np.fromiter((int(r[-1]) for r in reader),dtype=np.int32,count=len(gt))
        meta=json.loads((folder/'out_primitives.json').read_text())
        rows=analyze_labels(gt,pred,types,pred_type_of(meta,'final'),10000)
        rows=[dict(sample=name,seed=args.seed,**r) for r in rows]
        records.write_text(json.dumps(rows,indent=2));cache.write_text(json.dumps(fingerprint,indent=2));return rows
    all_rows=[]
    with ThreadPoolExecutor(max_workers=2) as executor:
        jobs={executor.submit(run,name):name for name in ids}
        for job in as_completed(jobs):
            rows=job.result();all_rows+=rows;big=[r for r in rows if r['gt_points']>=50000]
            print(jobs[job],sum(r['complete'] for r in big),len(big),flush=True)
    if args.fits_only:
        (destination/'fit_summary.json').write_text(json.dumps(summarize([r for r in all_rows if r['gt_points']>=50000]),indent=2))
        return
    previous={}
    for name in ids:
        for row in json.loads((args.anchor_root/f'seed_{args.seed}'/'correctness'/name/'faces.json').read_text()):previous[row['sample'],row['gt']]=row
    changes=[]
    for row in all_rows:
        if row['gt_points']<50000:continue
        before=previous[row['sample'],row['gt']]
        changes.append({'sample':row['sample'],'gt':row['gt'],'before':before,'after':row})
    summary=summarize([r for r in all_rows if r['gt_points']>=50000])
    summary['gained']=sum(not c['before']['complete'] and c['after']['complete'] for c in changes)
    summary['lost']=sum(c['before']['complete'] and not c['after']['complete'] for c in changes)
    (destination/'summary.json').write_text(json.dumps(summary,indent=2))
    (destination/'paired_faces.json').write_text(json.dumps(changes,indent=2));print(json.dumps(summary),flush=True)


if __name__=='__main__':main()
