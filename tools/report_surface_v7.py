"""Offline paired reporting; no detector imports this module."""
import argparse,json,gzip
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--roots',nargs='+',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--no-reference',action='store_true');a=p.parse_args()
    rows=[];runs=[]
    reference=Path('docs/artifacts/surface_refine_v6/all_faces.json.gz')
    if reference.exists() and not a.no_reference:
        with gzip.open(reference,'rt') as stream:
            rows=[r for r in json.load(stream) if r['method'] in ('v4','lm','c5','c1_sweep','c2_curve','c1_surface')]
        for r in rows:
            if r['method']=='c1_sweep':r['method']='final_v6'
            if r['method']=='c2_curve':r['method']='c2_control'
            if r['method']=='c1_surface':r['method']='d4_control'
    for root in a.roots:
        for file in root.glob('seed_*/*/scene_*/faces.json'):
            if not (file.parent/'run.json').exists():continue
            rows.extend(json.loads(file.read_text()));runs.append(json.loads((file.parent/'run.json').read_text()))
    index={(r['sample'],r['seed'],r['method'],r['gt']):r for r in rows}
    rows=list(index.values())
    summary=[];losses=[];gains=[]
    for method in sorted({r['method'] for r in rows}):
        for seed in sorted({r['seed'] for r in rows}):
            faces=[r for r in rows if r['method']==method and r['seed']==seed and r['gt_points']>=50000]
            if not faces:continue
            matched=[(r,index.get((r['sample'],seed,'lm',r['gt']))) for r in faces]
            matched=[(r,b) for r,b in matched if b is not None]
            summary.append(dict(method=method,seed=seed,scenes=len({r['sample'] for r in rows if r['method']==method and r['seed']==seed}),faces=len(faces),complete=sum(r['complete'] for r in faces),
                complete_losses_vs_lm=sum(b['complete'] and not r['complete'] for r,b in matched),complete_gains_vs_lm=sum(r['complete'] and not b['complete'] for r,b in matched),
                worst_coverage_delta_vs_lm=min((r['coverage']-b['coverage'] for r,b in matched),default=0.),worst_purity_delta_vs_lm=min((r['purity']-b['purity'] for r,b in matched),default=0.)))
            anchor='c2_control' if method=='d3_c2' else 'lm'
            for r in faces:
                old=index.get((r['sample'],seed,anchor,r['gt']))
                if old is None:continue
                pair=dict(sample=r['sample'],seed=seed,gt=r['gt'],method=method,anchor=anchor,coverage_delta=r['coverage']-old['coverage'],purity_delta=r['purity']-old['purity'],before=old,after=r)
                if old['complete'] and not r['complete']:losses.append(pair)
                if r['complete'] and not old['complete']:gains.append(pair)
    a.output.mkdir(parents=True,exist_ok=True)
    result=dict(summary=summary,losses=losses,gains=gains,completed_runs=len(runs),baseline_identity_checks=sum(r.get('baseline_byte_identical') is True for r in runs),status='Development evidence only; incomplete matrices must not be presented as full regression.')
    (a.output/'paired_summary.json').write_text(json.dumps(result,indent=2))
    with gzip.open(a.output/'faces.json.gz','wt') as stream:json.dump(rows,stream)
    print(json.dumps({k:v for k,v in result.items() if k not in ('losses','gains')},indent=2));print('complete-face losses',len(losses),'gains',len(gains))
if __name__=='__main__':main()
