"""Paired face, measurement error and runtime reports for independently frozen ablations."""
import argparse,collections,gzip,json
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v8'
def main():
    p=argparse.ArgumentParser();p.add_argument('--roots',nargs='+',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--development',action='store_true');p.add_argument('--baseline-root',type=Path);a=p.parse_args();rows=[];runs=[]
    if a.development:
        old=json.load(gzip.open(ROOT/'docs/artifacts/surface_refine_v6/all_faces.json.gz','rt'));rows=[r for r in old if r['method'] in ['lm','v4']]
    files=[f for root in a.roots for f in root.glob('seed_*/*/scene_*/run.json')]
    if a.baseline_root:files+=list(a.baseline_root.glob('seed_*/lm/scene_*/run.json'))
    for f in files:
        run=json.loads(f.read_text());meta=json.loads((f.parent/'out_primitives.json').read_text());faces=json.loads((f.parent/'faces.json').read_text())
        for r in faces:
            r['visible_support_rmse']=meta['models'][r['pred']]['rmse'] if r['pred']>=0 else None
        rows.extend(faces);runs.append(dict(path=str(f),method=f.parents[1].name,seed=int(f.parents[2].name.split('_')[1]),native_seconds=meta['timing_seconds']['total'],**run))
    index={(r['sample'],r['seed'],r['method'],r['gt']):r for r in rows};rows=list(index.values());summary=[];pairs=[]
    for method in sorted({r['method'] for r in rows}):
        for seed in [1337,2027,7331]:
            rr=[r for r in rows if r['method']==method and r['seed']==seed and r['gt_points']>=50000]
            if not rr:continue
            gains=losses=0;dc=[];dp=[];parameter=collections.defaultdict(list);reliable_parameter=collections.defaultdict(list);geometry=[]
            for r in rr:
                b=index.get((r['sample'],seed,'lm',r['gt']));
                if b is None:continue
                gain=r['complete'] and not b['complete'];loss=b['complete'] and not r['complete'];gains+=gain;losses+=loss;dc.append(r['coverage']-b['coverage']);dp.append(r['purity']-b['purity'])
                pairs.append(dict(method=method,seed=seed,sample=r['sample'],gt=r['gt'],gain=gain,loss=loss,before=b,after=r))
                for key,value in r.get('parameter_error',{}).items():
                    if key in b.get('parameter_error',{}):
                        parameter[key].append(value-b['parameter_error'][key])
                        if b['complete'] and r['complete']:reliable_parameter[key].append(value-b['parameter_error'][key])
                if r.get('visible_support_rmse') is not None and b.get('visible_support_rmse') is not None:geometry.append(r['visible_support_rmse']-b['visible_support_rmse'])
            tt=[r for r in runs if r['method']==method and r['seed']==seed]
            stats=lambda data:{key:dict(median=float(np.median(v)),worst=float(max(v)),improved=sum(x< -1e-10 for x in v),worsened=sum(x>1e-10 for x in v)) for key,v in data.items()}
            summary.append(dict(method=method,seed=seed,scenes=len({r['sample'] for r in rows if r['method']==method and r['seed']==seed}),faces=len(rr),complete=sum(r['complete'] for r in rr),gains=gains,losses=losses,worst_coverage_delta=min(dc,default=0),worst_purity_delta=min(dp,default=0),parameter_error_delta=stats(parameter),parameter_error_delta_on_complete_faces=stats(reliable_parameter),geometry_rmse_delta_median=float(np.median(geometry)) if geometry else None,native_seconds_median=float(np.median([r['native_seconds'] for r in tt])) if tt else None,peak_rss_bytes=max((r.get('peak_rss_bytes',0) for r in tt),default=0)))
    a.output.mkdir(parents=True,exist_ok=True);(a.output/'summary.json').write_text(json.dumps(summary,indent=2))
    for name,data in [('faces',rows),('paired_faces',pairs),('run_fingerprints',runs)]:
        with gzip.open(a.output/(name+'.json.gz'),'wt') as stream:json.dump(data,stream)
    print([(r['method'],r['seed'],r['scenes'],r['complete'],r['gains'],r['losses']) for r in summary])
if __name__=='__main__':main()
