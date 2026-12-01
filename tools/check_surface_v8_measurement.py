"""Verify that measurement refinement preserves ownership and decreases true distance."""
import gzip,json
from pathlib import Path
BASE=Path('results/surface_refine_v8')
def main():
    old=json.load(gzip.open('docs/artifacts/surface_refine_v6/all_faces.json.gz','rt'));lookup={(r['sample'],r['seed']):Path(r['path']).parent for r in old if r['method']=='lm'};rows=[]
    files=list((BASE/'measurement_regression').glob('seed_*/*/scene_*/run.json'))
    if len(files)!=300:raise ValueError('measurement matrix incomplete')
    for f in files:
        seed=int(f.parents[2].name.split('_')[1]);baseline=BASE/f'r1_regression/seed_{seed}/lm/{f.parent.name}'
        if not (baseline/'run.json').exists():baseline=lookup[f.parent.name,seed]
        before=json.loads((baseline/'run.json').read_text());after=json.loads(f.read_text());same=after['prediction_csv_sha256']==before['prediction_csv_sha256']
        if not same:raise ValueError('measurement changed labels '+str(f))
        a=json.loads((baseline/'out_primitives.json').read_text());b=json.loads((f.parent/'out_primitives.json').read_text());improved=changed=0
        if len(a['models'])!=len(b['models']):raise ValueError('measurement changed model count')
        for x,y in zip(a['models'],b['models']):
            if x['type']!=y['type'] or x['points']!=y['points']:raise ValueError('measurement changed type or support')
            if y['rmse']>x['rmse']+1e-12:raise ValueError('full-support geometry degraded')
            improved+=y['rmse']<x['rmse']-1e-12;changed+=y['coefficients']!=x['coefficients']
        rows.append(dict(sample=f.parent.name,seed=seed,labels_byte_identical=same,types_and_support_unchanged=True,models=len(b['models']),parameters_changed=changed,models_geometrically_improved=improved))
    (BASE/'measurement_consistency.json').write_text(json.dumps(rows,indent=2));print('Verified fixed-support measurement cases',len(rows),'geometric improvements',sum(r['models_geometrically_improved'] for r in rows))
if __name__=='__main__':main()
