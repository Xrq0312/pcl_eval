"""V6 frozen-candidate experiments; detection subprocess never receives GT paths."""
import argparse,csv,hashlib,json,os,subprocess,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import numpy as np
import psutil
from evaluate import load_gt,pred_type_of
from evaluate_large_surfaces import analyze_labels,summarize
from run_surface_refine_ablation import sha
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'results/surface_refine_v8'

def sources():
    manifest=json.loads((BASE/'r2_regression/frozen_sources.json').read_text())
    import zipfile
    with zipfile.ZipFile(BASE/'r2_regression/source_snapshot.zip') as archive:
        for path,expected in manifest.items():
            if hashlib.sha256(archive.read(path.replace('\\','/'))).hexdigest()!=expected:raise ValueError('snapshot mismatch')
    for path,expected in manifest.items():
        if path.endswith('.exe') and sha(ROOT/path)!=expected:raise ValueError('executable changed')
    return manifest

def cases(split,seeds,scenes):
    manifest=json.loads((ROOT/'datasets/abc_geometry_v3_manifest.json').read_text())
    for row in manifest['scenes']:
        name=row['scene_id'];part=row['split']
        if split!='all' and part!=split:continue
        if scenes and name not in scenes:continue
        sample=ROOT/({'train':'results/surface_refine_v5/train_samples','test':'results/surface_refine_v5/test_samples','validation':'results/abc_geometry_v3_algorithm/validation_samples'}[part])/name
        for seed in seeds:
            if part=='validation':reference=ROOT/'results/surface_refine_v4/final_verification'
            elif part=='test':reference=ROOT/'results/surface_refine_v5/test_reference'
            elif seed==1337:reference=ROOT/'results/surface_refine_v5/train_reference'
            else:reference=ROOT/'results/surface_refine_v6/train_extra_reference'
            yield {'sample':sample,'name':name,'split':part,'seed':seed,'reference':reference/f'seed_{seed}/recommended'/name}

def baseline(case,method):
    if method=='v4':return case['reference']
    extended=ROOT/'results/surface_refine_v6/extended_lm'/f"seed_{case['seed']}/lm"/case['name']
    if extended.exists():return extended
    root={'train':'train_b2_lm','test':'test_b2_lm','validation':'controlled'}[case['split']]
    return ROOT/'results/surface_refine_v5'/root/f"seed_{case['seed']}/b2_lm"/case['name']

def evaluate(sample,pred,meta,method,seed):
    gt,_,primitives=load_gt(str(sample));types={p['instance_id']:p['type'] for p in primitives}
    truth={p['instance_id']:p for p in primitives}
    rows=analyze_labels(gt,pred,types,pred_type_of(meta,'final'),10000,.95,.95)
    for row in rows:
        row.update(sample=sample.name,method=method,seed=seed,no_support=bool(row['coverage']<.05),missed=not row['typed_detected_iou_0_5'])
        row['contaminants']=[];row['parameter_error']={}
        if row['pred']>=0:
            values,counts=np.unique(gt[pred==row['pred']],return_counts=True)
            row['contaminants']=[{'gt':int(g),'points':int(n),'fraction':float(n/row['pred_points'])} for g,n in zip(values,counts) if g!=row['gt'] and n/row['pred_points']>=.01]
            m=meta['models'][row['pred']];g=truth[row['gt']];c=np.asarray(m['coefficients']);error=row['parameter_error']
            if g['type']==m['type']=='cylinder':
                axis=np.asarray(g['axis_direction']);delta=c[:3]-g['axis_point']
                error.update(radius_mm=float(1000*abs(c[6]-g['radius'])),axis_rad=float(np.arccos(np.clip(abs(c[3:6]@axis),0,1))),axis_offset_mm=float(1000*np.linalg.norm(np.cross(delta,axis))))
            elif g['type']==m['type']=='sphere':error.update(radius_mm=float(1000*abs(c[3]-g['radius'])),center_mm=float(1000*np.linalg.norm(c[:3]-g['center'])))
            elif g['type']==m['type']=='plane':
                axis=np.asarray(g['normal']);sgn=1 if c[:3]@axis>=0 else -1
                error.update(normal_rad=float(np.arccos(np.clip(abs(c[:3]@axis),0,1))),offset_mm=float(1000*abs(sgn*c[3]+float(axis@np.asarray(g['point'])))))
        row['merged']=any(r['fraction']>=.05 for r in row['contaminants'])
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--variants',default='lm,sphere,taubin,axis,final')
    p.add_argument('--seeds',default='1337,2027,7331');p.add_argument('--split',default='all');p.add_argument('--scenes',default='')
    p.add_argument('--workers',type=int,default=3);p.add_argument('--output',type=Path,default=BASE/'ablation')
    p.add_argument('--trace',action='store_true');p.add_argument('--samples',type=Path);p.add_argument('--reference',type=Path)
    p.add_argument('--freeze',type=Path);p.add_argument('--generate',action='store_true')
    a=p.parse_args();protocol=json.loads((ROOT/'configs/surface_refine_v8_r2_experiments.json').read_text())
    variants=a.variants.split(',');seeds=list(map(int,a.seeds.split(',')));wanted=set(a.scenes.split(',')) if a.scenes else None
    if set(variants)-protocol['variants'].keys():raise ValueError('unknown variant')
    frozen=sources();a.output.mkdir(parents=True,exist_ok=True);marker=a.output/'frozen_sources.json'
    if marker.exists() and json.loads(marker.read_text())!=frozen:raise ValueError('frozen sources changed; use a new directory')
    marker.write_text(json.dumps(frozen,indent=2))
    if a.samples:
        if not a.freeze or json.loads(a.freeze.read_text())['source_sha256']!=frozen:raise ValueError('new holdout requires matching pre-evaluation freeze')
        jobs=[{'sample':sample,'name':sample.name,'split':'new_holdout','seed':seed,'reference':a.reference/f'seed_{seed}/v4'/sample.name} for sample in sorted(a.samples.glob('scene_*')) if (sample/'points.ply').exists() for seed in seeds]
    else:jobs=list(cases(a.split,seeds,wanted))
    plan={'cases':[{'sample':str(c['sample'].relative_to(ROOT)),'split':c['split'],'seed':c['seed']} for c in jobs], 'variants':variants,'sources':frozen,'trace':a.trace}
    (a.output/('plan_'+hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()[:10]+'.json')).write_text(json.dumps(plan,indent=2))
    def run(job):
        case,method=job;sample=case['sample'];seed=case['seed'];name=case['name'];reference=case['reference']
        candidate=reference/'out_primitives.json';meta=json.loads((sample/'metadata.json').read_text())
        folder=a.output/f'seed_{seed}'/method/name;folder.mkdir(parents=True,exist_ok=True);prefix=(folder/'out').resolve()
        command=[str(ROOT/'build-native/Release/native_surface_refine_v8_r2.exe'),'--input',str((sample/'points.ply').resolve()),'--pixel-map',str((sample/'pixel_map.txt').resolve()),'--output-prefix',str(prefix),'--stage','surface_refine','--repair-invalid-normals','--min-points',str(protocol['min_points']),'--distance',str(protocol['distance_ratio']*meta['bbox_diagonal']),'--seed',str(seed),'--threads',str(protocol['threads']),'--audit-candidates']
        for flag in protocol['variants'][method]:command+=['--surface-experiment',flag]
        if not a.generate:command+=['--accepted-candidates',str(candidate.resolve())]
        if a.trace:command+=['--trace-stages']
        fingerprint={'sources':frozen,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt'),'candidates':sha(candidate) if not a.generate else None,'command':command}
        runfile=folder/'run.json';facesfile=folder/'faces.json'
        if runfile.exists():
            if json.loads(runfile.read_text())['fingerprint']!=fingerprint:raise ValueError('case fingerprint changed')
            return method,seed,name,json.loads(facesfile.read_text())
        start=time.perf_counter()
        with (folder/'fit.log').open('w') as log:
            process=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT);peak=0
            while process.poll() is None:
                try:peak=max(peak,psutil.Process(process.pid).memory_info().rss)
                except psutil.Error:pass
                if time.perf_counter()-start>7200:process.kill();raise TimeoutError(command)
                time.sleep(.05)
            if process.returncode:raise subprocess.CalledProcessError(process.returncode,command)
        labels=Path(str(prefix)+'_labels.csv');models=Path(str(prefix)+'_models.csv');identical=None
        if method in ('v4','lm') and not a.samples:
            old=baseline(case,method);record=old/'run.json'
            if record.exists():
                expected=json.loads(record.read_text());identical=sha(labels)==expected['prediction_csv_sha256'] and sha(models)==expected['model_csv_sha256']
            elif (old/'out_labels.csv').exists():identical=sha(labels)==sha(old/'out_labels.csv') and sha(models)==sha(old/'out_models.csv')
            if identical is False:raise ValueError('v6 disabled changes baseline: '+str((method,seed,name)))
        # GT and all parameter errors only enter after the detection process exits.
        pred=np.loadtxt(labels,delimiter=',',skiprows=1,usecols=(-1,),dtype=np.int32)
        if len(pred)!=meta['num_points']:raise ValueError('label count mismatch')
        trace=folder/'out_stage_final.labels.bin'
        if trace.exists() and not np.array_equal(pred,np.fromfile(trace,dtype=np.int32)):raise ValueError('CSV/binary labels mismatch')
        rows=evaluate(sample,pred,json.loads(Path(str(prefix)+'_primitives.json').read_text()),method,seed)
        facesfile.write_text(json.dumps(rows,indent=2));np.savez_compressed(folder/'labels.npz',labels=pred)
        runfile.write_text(json.dumps({'fingerprint':fingerprint,'seconds':time.perf_counter()-start,'peak_rss_bytes':peak,'baseline_byte_identical':identical,'prediction_csv_sha256':sha(labels),'model_csv_sha256':sha(models)},indent=2))
        labels.unlink();return method,seed,name,rows
    aggregate={}
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        futures=[pool.submit(run,(case,method)) for case in jobs for method in variants]
        for f in as_completed(futures):
            method,seed,name,rows=f.result();aggregate.setdefault((method,seed),[]).extend(rows)
            print(method,seed,name,sum(r['complete'] for r in rows if r['gt_points']>=50000),flush=True)
    summaries=[{'method':m,'seed':s,'scenes':len(set(r['sample'] for r in faces)),'primary':summarize([r for r in faces if r['gt_points']>=50000]),'secondary':summarize(faces)} for (m,s),faces in sorted(aggregate.items())]
    (a.output/('summary_'+hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()[:10]+'.json')).write_text(json.dumps(summaries,indent=2));print(json.dumps(summaries),flush=True)
if __name__=='__main__':main()
