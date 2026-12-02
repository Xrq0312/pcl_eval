"""Paired committed-program regression; all GT use is after detector termination."""
import argparse,collections,functools,hashlib,json,os,struct,subprocess,time
os.environ['OPENBLAS_NUM_THREADS']='1';os.environ['MKL_NUM_THREADS']='1'
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import numpy as np
import pandas as pd
import psutil
from run_surface_v8_final import cases
from surface_v6_offline import cached_gt
from evaluate import pred_type_of
from evaluate_large_surfaces import analyze_labels
from report_surface_v8_fits import errors,truth_coeff
BASE=Path('results/correctness_regression');ROOT=Path.cwd()
@functools.lru_cache(maxsize=2000)
def sha(name):
    p=Path(name);h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(8*1024*1024),b''):h.update(b)
    return h.hexdigest()
def loss(m,p):
    c=np.asarray(m['coefficients']);q=p-c[:3]
    if m['type']=='plane':return p@c[:3]+c[3]
    if m['type']=='sphere':return np.linalg.norm(q,axis=1)-c[3]
    return np.linalg.norm(q-np.outer(q@c[3:6],c[3:6]),axis=1)-c[6]
@functools.lru_cache(maxsize=8)
def gt_load(sample):
    a=cached_gt(Path(sample));a.flags.writeable=False;return a
def final_peak(process):
    if os.name!='nt':return 0
    import ctypes
    from ctypes import wintypes
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage','PrivateUsage']]
    info=Counters();info.cb=ctypes.sizeof(info);query=ctypes.windll.psapi.GetProcessMemoryInfo;query.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD];query.restype=wintypes.BOOL
    return int(info.PeakWorkingSetSize) if query(int(process._handle),ctypes.byref(info),info.cb) else 0
def ply_check(path,xyz,labels):
    mapping={'float':'f4','double':'f8','uchar':'u1','uint8':'u1','int':'i4','uint':'u4'};props=[];vertex=False;count=0
    with path.open('rb') as f:
        while True:
            s=f.readline().decode('ascii').strip();a=s.split()
            if a[:2]==['element','vertex']:count=int(a[2]);vertex=True
            elif a[:1]==['element']:vertex=False
            elif vertex and a[:1]==['property']:props.append((a[2],'<'+mapping[a[1]]))
            if s=='end_header':offset=f.tell();break
    assert count==len(labels);v=np.memmap(path,mode='r',dtype=np.dtype(props),offset=offset,shape=(count,))
    for lo in range(0,count,250000):
        hi=min(count,lo+250000);lab=labels[lo:hi];hashes=((lab.astype(np.uint64)+1)*0x9e3779b9)&0xffffffff
        for dim,name in enumerate(['x','y','z']):assert np.allclose(v[name][lo:hi],xyz[lo:hi,dim],atol=1e-7,rtol=1e-6)
        for shift,name in zip([0,8,16],['red','green','blue']):
            expected=np.where(lab<0,70,55+((hashes>>shift)&0x9f));assert np.array_equal(v[name][lo:hi],expected)
    del v
    return True
def stages(folder,gt,xyz):
    gc=np.bincount(gt+1);result={}
    for file in folder.glob('out_stage_*.json'):
        name=file.stem.removeprefix('out_stage_');meta=json.loads(file.read_text());label=file.with_suffix('.labels.bin');support=file.with_suffix('.supports.bin');entries=[]
        if label.exists():labs=np.fromfile(label,dtype=np.int32);assert len(labs)==len(gt)
        else:labs=None
        with support.open('rb') as stream:
            for j,m in enumerate(meta):
                n=struct.unpack('<Q',stream.read(8))[0];ids=np.frombuffer(stream.read(4*n),dtype=np.int32)
                actual=ids if labs is None else np.flatnonzero(labs==j)
                hist=np.bincount(gt[actual]+1,minlength=len(gc));faces={str(i-1):dict(coverage=int(k)/int(gc[i]),purity=int(k)/max(1,len(actual))) for i,k in enumerate(hist) if i and k and gc[i]>=10000}
                entry=dict(**m,stored_support=n,actual_support=len(actual),faces=faces)
                if labs is not None:
                    entry['points_labels_equal']=np.array_equal(ids,actual)
                    rr=np.abs(loss(m,xyz[actual]));entry['actual_rmse']=float(np.sqrt(np.mean(rr*rr))) if len(rr) else 0.;entry['max_residual']=float(rr.max(initial=0));entry['geometrically_legal']=bool(np.all(np.isfinite(rr)) and np.all(rr<=m['fit_threshold']+1e-12))
                entries.append(entry)
        result[name]=dict(ownership='exclusive' if labs is not None else 'overlapping potential',label_sha256=sha(str(label)) if label.exists() else None,models=entries,metadata_sha256=sha(str(file)),supports_sha256=sha(str(support)))
    return result
def evaluate(folder,sample,version):
    meta=json.loads((folder/'out_primitives.json').read_text());frame=pd.read_csv(folder/'out_labels.csv',usecols=['point_index','x','y','z','normal_x','normal_y','normal_z','premerge_primitive_id','primitive_id'])
    xyz=frame[['x','y','z']].to_numpy();labels=frame['primitive_id'].to_numpy(dtype=np.int32);pre=frame['premerge_primitive_id'].to_numpy(dtype=np.int32);normals=frame[['normal_x','normal_y','normal_z']].to_numpy();n=len(labels)
    assert np.array_equal(frame['point_index'].to_numpy(),np.arange(n));assert np.all((labels>=-1)&(labels<len(meta['models'])))
    models_csv=pd.read_csv(folder/'out_models.csv');counts=np.bincount(labels[labels>=0],minlength=len(meta['models']));geometry={};violations=[]
    for i,m in enumerate(meta['models']):
        assert m['id']==i;ids=np.flatnonzero(labels==i);r=loss(m,xyz[ids]);rms=float(np.sqrt(np.mean(r*r))) if len(r) else 0.;geometry[i]=rms
        valid=dict(points_equal=m['points']==counts[i],rmse_equal=abs(m['rmse']-rms)<=1e-9,score_equal=m['score']==counts[i],csv_equal=int(models_csv.iloc[i]['points'])==m['points'] and abs(models_csv.iloc[i]['rmse']-m['rmse'])<1e-10)
        if not all(valid.values()):violations.append(dict(model=i,actual_points=int(counts[i]),actual_rmse=rms,checks=valid))
    pre_counts=np.bincount(pre[pre>=0],minlength=len(meta['premerge_models']));pre_mismatch=[i for i,m in enumerate(meta['premerge_models']) if m['points']!=pre_counts[i]]
    assert ply_check(folder/'out_segmented.ply',xyz,labels)
    if version=='after':assert not violations and not pre_mismatch,(folder,violations,pre_mismatch)
    # GT starts here, after execution and correctness checks; never changes args.
    gt=gt_load(str(sample));assert len(gt)==n;truth={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
    rows=analyze_labels(gt,labels,{i:g['type'] for i,g in truth.items()},pred_type_of(meta,'final'),10000,.95,.95)
    for row in rows:
        row['parameter_error']={};row['geometric_rmse']=None;row['contaminants']=[];row['polluted_points']=0
        if row['pred']>=0:
            i=row['pred'];m=meta['models'][i];row['geometric_rmse']=geometry[i];values,k=np.unique(gt[labels==i],return_counts=True)
            row['polluted_points']=int(np.sum(k[values!=row['gt']]))
            row['contaminants']=[dict(gt=int(g),points=int(c)) for g,c in zip(values,k) if g!=row['gt']]
            if row['correct_type']:
                e=errors(m['type'],m['coefficients'],truth_coeff(truth[row['gt']]))
                row['parameter_error']={key if key.endswith('_rad') else key+'_mm':float(v*(1 if key.endswith('_rad') else 1000)) for key,v in e.items()}
                row['parameter_error_units']='rad for *_rad; mm otherwise'
    stage=stages(folder,gt,xyz);(folder/'stages.json').write_text(json.dumps(stage,separators=(',',':')))
    # Classify fallbacks by joint round, and check the committed model against
    # its old threshold; a retired fallback has no accepted support to validate.
    round_id=0;assigned=False;fallback=[]
    for e in meta['diagnostics']['candidate_audit']:
        if e['event']=='joint_assignment':assigned=True
        elif e['event']=='joint_refit_attempt' and assigned:round_id+=1;assigned=False
        elif e['event']=='joint_refit_fallback':
            name=['joint_0','joint_1','pre_surface'][min(round_id,2)];after=stage.get(name,{}).get('models',[]);m=next((m for m in after if m['id']==e['id']),None)
            fallback.append(dict(round=round_id,audit_id=e['id'],retired=m is None,threshold_unchanged=m is None or m['fit_threshold']==e['model']['fit_threshold'],legal=m is None or m['geometrically_legal']))
    if version=='after':assert all(x['threshold_unchanged'] and x['legal'] for x in fallback),(folder,fallback)
    correct=dict(points=n,unique_index_and_label_range=True,final_model_violations=violations,premerge_count_mismatch=pre_mismatch,ply_coordinates_colors_equal=True,models_points_equal_labels_checked_in_writer=version=='after',fallback_checks=fallback)
    counters=meta['diagnostics']['proposal_counts'];audit=meta['diagnostics']['candidate_audit'];events=collections.Counter(e['event'] for e in audit)
    lifecycle=dict(attempted=sum(v for k,v in counters.items() if k.endswith(':attempted')),sampled=events['sampled'],invalid_model=sum(v for k,v in counters.items() if k.endswith(':invalid_model')),pilot_rejected=sum(v for k,v in counters.items() if k.endswith(':pilot_rejected')),pilot_passed=sum(v for k,v in counters.items() if k.endswith(':pilot_passed')),pool_retained=events['pool_retained'],screened=len(meta['diagnostics']['screened_proposals']),accepted=len(meta['diagnostics']['proposals']),filtered=len(meta['diagnostics']['filtered_proposals']),selected=len(meta['diagnostics']['selected_models']),all_counters=counters,all_events=dict(events),invalid_normal_points=int(np.count_nonzero(np.linalg.norm(normals,axis=1)<1e-8)))
    minimal=[dict(id=e['id'],event=e['event'],type=e['model']['type'],sample=e['sample'],source=e['model']['proposal_source']) for e in audit if e['event'] in ['sampled','invalid_model'] and e['sample']]
    (folder/'minimal_samples.json').write_text(json.dumps(minimal,separators=(',',':')))
    (folder/'faces.json').write_text(json.dumps(rows,separators=(',',':')));(folder/'correctness.json').write_text(json.dumps(correct,indent=2));(folder/'lifecycle.json').write_text(json.dumps(lifecycle,indent=2));np.savez_compressed(folder/'labels.npz',labels=labels,premerge=pre)
    return dict(unassigned_points=int(np.count_nonzero(labels<0)),unassigned_ratio=float(np.mean(labels<0)),models=len(meta['models']),primary_complete=sum(r['complete'] for r in rows if r['gt_points']>=50000),final_geometry_rmse=geometry,correctness=correct,lifecycle=lifecycle)
def main():
    p=argparse.ArgumentParser();p.add_argument('--experiment',choices=['A','B'],required=True);p.add_argument('--versions',default='before,after');p.add_argument('--workers',type=int,default=3);p.add_argument('--limit',type=int);a=p.parse_args();protocol=json.loads((BASE/'protocol.json').read_text());programs=json.loads((BASE/'programs.json').read_text());selection=json.loads((BASE/'selection.json').read_text());wanted={(r['sample'],r['seed']) for r in selection['unique_scene_seed']};all_cases=list(cases('all',[1337,2027,7331],None));jobs=[]
    assert len(all_cases)==300
    for c in all_cases:
        if a.experiment=='B' and (c['name'],c['seed']) not in wanted:continue
        for profile in ['v4','lm']:
            for version in a.versions.split(','):jobs.append((c,profile,version))
    if a.limit:jobs=jobs[:a.limit]
    driver={p.as_posix():sha(str(p)) for p in [Path(__file__),Path('tools/evaluate_large_surfaces.py'),Path('tools/evaluate.py'),Path('tools/surface_v6_offline.py'),Path('tools/run_surface_v8_final.py'),Path('tools/report_surface_v8_fits.py')]}
    def run(job):
        case,profile,version=job;sample=case['sample'];folder=BASE/a.experiment/version/f"seed_{case['seed']}"/profile/case['name'];folder.mkdir(parents=True,exist_ok=True);exe=Path(programs[version]['exe']).resolve();source=BASE/version/'sources.json';candidate=case['reference']/'out_primitives.json';metadata=json.loads((sample/'metadata.json').read_text());prefix=(folder/'out').resolve()
        assert exe.exists(),exe
        command=[str(exe),'--input',str((sample/'points.ply').resolve()),'--pixel-map',str((sample/'pixel_map.txt').resolve()),'--output-prefix',str(prefix),'--stage','surface_refine','--repair-invalid-normals','--min-points',str(protocol['min_points']),'--distance',str(protocol['distance_ratio']*metadata['bbox_diagonal']),'--seed',str(case['seed']),'--threads',str(protocol['threads']),'--audit-candidates','--trace-stages']
        for flag in protocol['profiles'][profile]:command+=['--surface-experiment',flag]
        if a.experiment=='A':command+=['--accepted-candidates',str(candidate.resolve())]
        fp=dict(commit=programs[version]['commit'],exe_sha256=sha(str(exe)),source_manifest_sha256=sha(str(source)),input_sha256=sha(str(sample/'points.ply')),pixel_sha256=sha(str(sample/'pixel_map.txt')),accepted_sha256=sha(str(candidate)) if a.experiment=='A' else None,command=command,driver=driver)
        marker=folder/'run.json'
        if marker.exists():
            old=json.loads(marker.read_text());assert old['fingerprint']==fp,folder;return old
        env=os.environ.copy();env['PATH']=str((ROOT/'build-native/Release').resolve())+os.pathsep+env['PATH'];start=time.perf_counter();peak=0
        with (folder/'run.log').open('w') as log:
            process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,env=env)
            while process.poll() is None:
                try:
                    memory=psutil.Process(process.pid).memory_info();peak=max(peak,getattr(memory,'peak_wset',memory.rss))
                except psutil.Error:pass
                if time.perf_counter()-start>7200:process.kill();raise TimeoutError(folder)
                time.sleep(.05)
            assert process.returncode==0,(folder,process.returncode)
            peak=max(peak,final_peak(process))
        native_wall=time.perf_counter()-start;data=evaluate(folder,sample,version);meta=json.loads((folder/'out_primitives.json').read_text());files={f.name:sha(str(f)) for f in folder.glob('out*') if f.is_file()};r=dict(experiment=a.experiment,version=version,profile=profile,sample=case['name'],seed=case['seed'],fingerprint=fp,native_wall_seconds=native_wall,native_compute_seconds=meta['timing_seconds']['total'],peak_rss_bytes=peak,outputs_sha256=files,**data);marker.write_text(json.dumps(r,indent=2))
        # Reconstructable ownership + derived stage evidence remain; bulky
        # duplicate XYZ/colored files and raw trace supports are hashed first.
        for f in folder.glob('out_stage_*'):f.unlink()
        (folder/'out_labels.csv').unlink();(folder/'out_segmented.ply').unlink()
        print(a.experiment,version,profile,case['seed'],case['name'],data['primary_complete'],flush=True);return r
    with ThreadPoolExecutor(a.workers) as pool:
        for f in as_completed([pool.submit(run,j) for j in jobs]):f.result()
    print('Completed',a.experiment,'requested jobs',len(jobs),flush=True)
if __name__=='__main__':main()
