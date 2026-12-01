"""Independent fitter accuracy and bottleneck attribution; never used by the detector."""
import argparse,collections,json
from pathlib import Path
import numpy as np
BASE=Path('results/surface_refine_v8')
def errors(kind,c,reference,nist=False):
    c=np.asarray(c);ref=np.asarray(reference);out={}
    if kind=='plane':
        normal=ref[3:6];normal/=np.linalg.norm(normal);out['normal_rad']=float(np.arccos(np.clip(abs(c[:3]@normal),0,1)));out['offset']=float(abs(c[:3]@ref[:3]+c[3]))
    elif kind=='sphere':out.update(center=float(np.linalg.norm(c[:3]-ref[:3])),radius=float(abs(c[3]-ref[3]/(2 if nist else 1))))
    else:
        axis=ref[3:6];axis/=np.linalg.norm(axis);out.update(axis_rad=float(np.arccos(np.clip(abs(c[3:6]@axis),0,1))),axis_offset=float(np.linalg.norm(np.cross(c[:3]-ref[:3],axis))),radius=float(abs(c[6]-ref[6]/(2 if nist else 1))))
    return out
def truth_coeff(g):
    if g['type']=='sphere':return g['center']+[g['radius']]
    if g['type']=='cylinder':return g['axis_point']+g['axis_direction']+[g['radius']]
    return g['point']+g['normal']
def main():
    p=argparse.ArgumentParser();p.add_argument('--fits',default='fits_r2.json');a=p.parse_args();jobs={j['id']:j for j in json.loads((BASE/'fit_jobs.json').read_text())};rows=[];groups=collections.defaultdict(list)
    for r in json.loads((BASE/a.fits).read_text()):
        j=jobs[r['id']];domain=r['id'].split('/')[0]
        for f in r['fits']:
            row=dict(id=r['id'],domain=domain,type=j['type'],**f)
            if f['fit']:
                row['parameter_error']=errors(j['type'],f['coefficients'],j['reference'],domain=='nist');row['initial_parameter_error']=errors(j['type'],f.get('initial',f['coefficients']),j['reference'],domain=='nist')
                unit=float(np.ptp(np.asarray(j['points']),axis=0).max()) if j['type']=='plane' else j['reference'][-1]/(2 if domain=='nist' else 1)
                row['normalized_parameter_error']={key:value/(unit if not key.endswith('_rad') else 1) for key,value in row['parameter_error'].items()};row['rmse_over_input_noise']=f['rmse']/j['noise'];groups[domain,j['type'],f['mode']].append(row)
            rows.append(row)
    summary=[]
    for (domain,kind,mode),rr in sorted(groups.items()):
        metrics={key:dict(median=float(np.median([x['parameter_error'][key] for x in rr])),worst=float(max(x['parameter_error'][key] for x in rr))) for key in rr[0]['parameter_error']}
        normalized={key:dict(median=float(np.median([x['normalized_parameter_error'][key] for x in rr])),worst=float(max(x['normalized_parameter_error'][key] for x in rr))) for key in rr[0]['parameter_error']}
        summary.append(dict(domain=domain,type=kind,mode=mode,cases=len(rr),rmse_median=float(np.median([r['rmse'] for r in rr])),parameter_error=metrics,normalized_parameter_error=normalized,rmse_over_noise_median=float(np.median([r['rmse_over_input_noise'] for r in rr]))))
    (BASE/'fit_accuracy.json').write_text(json.dumps(dict(summary=summary,rows=rows),indent=2))
    diagnosis=[]
    for r in json.loads((BASE/'diagnosis_r1.json').read_text()):
        for pop in r['populations']:
            for f in pop['fits']:
                if f['fit']:f['parameter_error']=errors(r['type'],f['coefficients'],truth_coeff(r['truth']))
        pop={x['support']:x for x in r['populations']};reasons=[]
        if r['candidate_iou']<.5:reasons.append('accepted candidate support missing or polluted')
        if pop['candidate_support']['coverage']>=.95 and pop['final_support']['coverage']<.95:reasons.append('support lost after accepted pool')
        if pop['final_support']['count'] and pop['final_support']['purity']<.95:reasons.append('final ownership contamination')
        gf=[x for x in pop['gt_support']['fits'] if x['fit']];baseline=next((x for x in gf if x['mode']==0),None)
        if baseline and any(x['rmse']<.5*baseline['rmse'] for x in gf if x['mode'] in [1,2,3]):reasons.append('initialization or optimization failure on GT support')
        if any((x.get('condition') or 0)>1e8 for x in gf):reasons.append('ill-conditioned measurement parameters')
        r['offline_reasons']=reasons;diagnosis.append(r)
    (BASE/'diagnosis_attribution.json').write_text(json.dumps(diagnosis,indent=2));print('Accuracy groups',len(summary),'diagnosed failures',len(diagnosis));print(collections.Counter(reason for r in diagnosis for reason in r['offline_reasons']))
if __name__=='__main__':main()
