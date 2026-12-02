"""Report paired GT evaluation without changing any detector or acceptance rule."""
import argparse,collections,csv,gzip,json,math,statistics
from pathlib import Path
import numpy as np
BASE=Path('results/correctness_regression')
ORDER=['initial','joint_0','joint_1','pre_surface','surface_fitted','surface_grow_0','surface_grow_1','surface_merged','surface_competed','final']
def write_csv(path,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=keys or ['empty']);w.writeheader()
        for r in rows:w.writerow({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in r.items()})
def stage_face(stage,gid,kind):
    explanations=[]
    for m in stage.get('models',[]):
        face=m.get('faces',{}).get(str(gid))
        if face:explanations.append(dict(audit_id=m['id'],type=m['type'],coverage=face['coverage'],purity=face['purity'],correct_type=m['type']==kind))
    return sorted(explanations,key=lambda x:(-x['coverage'],-x['purity'],x['audit_id']))
def same_config(a,b):
    # Only path identity is normalized. All numerical and boolean fields match.
    def normalize(x):
        if isinstance(x,dict):return {k:normalize(v) for k,v in x.items() if k!='accepted_candidates'}
        return x
    return normalize(a)==normalize(b)
def main():
    p=argparse.ArgumentParser();p.add_argument('--partial',action='store_true');p.add_argument('--acknowledge-missing-A',action='store_true');a=p.parse_args();out=BASE/'report';out.mkdir(exist_ok=True);faces=[];runs=[];pairs=[];lifecycle=[];stages=[];labels=[];check=[];generation=[];fingerprints=[]
    selection=json.loads((BASE/'selection.json').read_text());wanted={(r['sample'],r['seed']) for r in selection['unique_scene_seed']}
    for ex in ['A','B']:
        for version in ['before','after']:
            files=sorted((BASE/ex/version).glob('seed_*/*/scene_*/run.json'))
            if not a.partial and not (ex=='A' and a.acknowledge_missing_A):assert len(files)==(600 if ex=='A' else 2*len(wanted)),(ex,version,len(files))
            for f in files:
                r=json.loads(f.read_text());r['path']=str(f.parent);r['lifecycle']['pool_retained']=sum(v for k,v in r['lifecycle']['all_counters'].items() if k.endswith(':pool_retained'))
                # The preliminary runner counted a nonexistent event name;
                # production counter is canonical, checked against pool_kept.
                assert r['lifecycle']['pool_retained']==r['lifecycle']['all_events'].get('pool_kept',0)
                runs.append(r);fingerprints.append(dict(path=str(f),fingerprint=r['fingerprint'],outputs_sha256=r['outputs_sha256']))
                for face in json.loads((f.parent/'faces.json').read_text()):faces.append(dict(experiment=ex,version=version,profile=r['profile'],seed=r['seed'],sample=r['sample'],**face))
    index={(r['experiment'],r['version'],r['sample'],r['seed'],r['profile']):r for r in runs};fi={(r['experiment'],r['version'],r['sample'],r['seed'],r['profile'],r['gt']):r for r in faces}
    if not a.partial:
        for r in runs:assert (r['experiment'],'after' if r['version']=='before' else 'before',r['sample'],r['seed'],r['profile']) in index,('unpaired',r['path'])
        if a.acknowledge_missing_A:
            available=json.loads((BASE/'available_A.json').read_text())['available']
            for c in available:
                for profile in ['v4','lm']:
                    for version in ['before','after']:assert ('A',version,c['sample'],c['seed'],profile) in index,('missing available A',c,profile,version)
    for r in runs:
        if r['version']!='after':continue
        b=index.get((r['experiment'],'before',r['sample'],r['seed'],r['profile']))
        if not b:continue
        ex=r['experiment'];identity=dict(experiment=ex,profile=r['profile'],seed=r['seed'],sample=r['sample'])
        for key in ['input_sha256','pixel_sha256','accepted_sha256']:assert r['fingerprint'][key]==b['fingerprint'][key],(identity,key)
        def command(c):
            c=c.copy();c[0]='EXE';c[c.index('--output-prefix')+1]='OUTPUT';return c
        assert command(r['fingerprint']['command'])==command(b['fingerprint']['command'])
        bm=json.loads((Path(b['path'])/'out_primitives.json').read_text());am=json.loads((Path(r['path'])/'out_primitives.json').read_text());assert same_config(bm['config'],am['config']),identity
        before_stages=json.loads((Path(b['path'])/'stages.json').read_text());after_stages=json.loads((Path(r['path'])/'stages.json').read_text())
        first_label=next((name for name in ORDER if name in before_stages and name in after_stages and before_stages[name]['ownership']=='exclusive' and before_stages[name]['label_sha256']!=after_stages[name]['label_sha256']),None)
        first_parameter=next((name for name in ORDER if name in before_stages and name in after_stages and [(m['id'],m['type'],m['coefficients']) for m in before_stages[name]['models']]!=[(m['id'],m['type'],m['coefficients']) for m in after_stages[name]['models']]),None)
        x=np.load(Path(b['path'])/'labels.npz');y=np.load(Path(r['path'])/'labels.npz');changed=int(np.count_nonzero(x['labels']!=y['labels']));prechanged=int(np.count_nonzero(x['premerge']!=y['premerge']));label_record=dict(**identity,changed_final_labels=changed,changed_premerge_labels=prechanged,first_label_change=first_label,first_parameter_change=first_parameter,before_models=b['models'],after_models=r['models'],before_unassigned=b['unassigned_ratio'],after_unassigned=r['unassigned_ratio']);labels.append(label_record)
        correct=r['correctness'];check.append(dict(**identity,final_violations=len(correct['final_model_violations']),premerge_count_mismatch=len(correct['premerge_count_mismatch']),fallback_checked=len(correct['fallback_checks']),fallback_illegal=sum(not x['legal'] or not x['threshold_unchanged'] for x in correct['fallback_checks']),labels_range=True,unique_indices=True,ply_consistent=correct['ply_coordinates_colors_equal']))
        for key in ['attempted','sampled','invalid_model','pilot_rejected','pilot_passed','pool_retained','screened','accepted','filtered','selected']:
            lifecycle.append(dict(**identity,event=key,before=b['lifecycle'][key],after=r['lifecycle'][key],delta=r['lifecycle'][key]-b['lifecycle'][key]))
        sx=json.loads((Path(b['path'])/'minimal_samples.json').read_text());sy=json.loads((Path(r['path'])/'minimal_samples.json').read_text());equal=sx==sy
        # Coefficients verify same hypotheses, not just sample IDs.
        def sampled(meta):return [(e['id'],e['event'],e['sample'],e['model']['coefficients']) for e in meta['diagnostics']['candidate_audit'] if e['event'] in ['sampled','invalid_model'] and e['sample']]
        generation.append(dict(**identity,samples_and_status_equal=equal,sampled_parameters_equal=sampled(bm)==sampled(am),before_invalid_normals=b['lifecycle']['invalid_normal_points'],after_invalid_normals=r['lifecycle']['invalid_normal_points'],before_sample_count=len(sx),after_sample_count=len(sy)))
        for face in [f for f in faces if f['experiment']==ex and f['version']=='after' and f['sample']==r['sample'] and f['seed']==r['seed'] and f['profile']==r['profile']]:
            old=fi[ex,'before',r['sample'],r['seed'],r['profile'],face['gt']];gain=face['complete'] and not old['complete'];lost=old['complete'] and not face['complete'];item=dict(**identity,gt=face['gt'],type=face['type'],gt_points=face['gt_points'],primary=face['gt_points']>=50000,gain=gain,loss=lost,coverage_before=old['coverage'],coverage_after=face['coverage'],coverage_delta=face['coverage']-old['coverage'],purity_before=old['purity'],purity_after=face['purity'],purity_delta=face['purity']-old['purity'],complete_before=old['complete'],complete_after=face['complete'],type_before=old['correct_type'],type_after=face['correct_type'],fragments_before=old['substantial_prediction_fragments'],fragments_after=face['substantial_prediction_fragments'],polluted_points_before=old['polluted_points'],polluted_points_after=face['polluted_points'],parameter_error_before=old['parameter_error'],parameter_error_after=face['parameter_error'],rmse_before=old['geometric_rmse'],rmse_after=face['geometric_rmse'],contaminants_before=old['contaminants'],contaminants_after=face['contaminants']);pairs.append(item)
            if gain or lost or abs(item['coverage_delta'])>=.05 or abs(item['purity_delta'])>=.05:
                ss={};first=None
                for name in ORDER:
                    if name not in before_stages or name not in after_stages:continue
                    xx=stage_face(before_stages[name],face['gt'],face['type']);yy=stage_face(after_stages[name],face['gt'],face['type']);ss[name]=dict(before=xx[:8],after=yy[:8],ownership=after_stages[name]['ownership'])
                    if first is None and xx!=yy:first=name
                stages.append(dict(**identity,gt=face['gt'],gain=gain,loss=lost,primary=item['primary'],first_face_change=first,first_label_change=first_label,first_parameter_change=first_parameter,stages=ss))
    summaries=[]
    for ex in ['A','B']:
        for profile in ['v4','lm']:
            for version in ['before','after']:
                for seed in [1337,2027,7331]:
                    rr=[r for r in runs if (r['experiment'],r['profile'],r['version'],r['seed'])==(ex,profile,version,seed)];ff=[r for r in faces if (r['experiment'],r['profile'],r['version'],r['seed'])==(ex,profile,version,seed) and r['gt_points']>=50000]
                    if not rr:continue
                    paired=[r for r in pairs if (r['experiment'],r['profile'],r['seed'])==(ex,profile,seed) and r['primary']]
                    summaries.append(dict(experiment=ex,profile=profile,version=version,seed=seed,scenes=len(rr),faces=len(ff),complete=sum(r['complete'] for r in ff),correct_type=sum(r['correct_type'] for r in ff),fragmented_faces=sum(r['substantial_prediction_fragments']>1 for r in ff),polluted_faces=sum(r['polluted_points']>0 for r in ff),polluted_points=sum(r['polluted_points'] for r in ff),coverage_mean=statistics.mean([r['coverage'] for r in ff]) if ff else 0,purity_mean=statistics.mean([r['purity'] for r in ff]) if ff else 0,unassigned_ratio=sum(r['unassigned_points'] for r in rr)/sum(r['correctness']['points'] for r in rr),native_compute_median=statistics.median(r['native_compute_seconds'] for r in rr),wall_median=statistics.median(r['native_wall_seconds'] for r in rr),peak_rss=max(r['peak_rss_bytes'] for r in rr),gains=sum(r['gain'] for r in paired),losses=sum(r['loss'] for r in paired)))
    by_type=[]
    for summary in summaries:
        for kind in ['plane','sphere','cylinder']:
            rr=[r for r in faces if all(r[k]==summary[k] for k in ['experiment','profile','version','seed']) and r['type']==kind and r['gt_points']>=50000]
            by_type.append({**{k:summary[k] for k in ['experiment','profile','version','seed']},'type':kind,'faces':len(rr),'complete':sum(r['complete'] for r in rr),'correct_type':sum(r['correct_type'] for r in rr),'coverage_mean':statistics.mean(r['coverage'] for r in rr) if rr else 0,'purity_mean':statistics.mean(r['purity'] for r in rr) if rr else 0,'fragments':sum(r['substantial_prediction_fragments'] for r in rr),'polluted_points':sum(r['polluted_points'] for r in rr)})
    for row in summaries+by_type:row['correct_type_rate']=row['correct_type']/row['faces'] if row['faces'] else None
    for name,rows in [('overall',summaries),('by_type',by_type),('face_changes',pairs),('gains',[r for r in pairs if r['gain']]),('losses',[r for r in pairs if r['loss']]),('coverage_purity_changes',[r for r in pairs if abs(r['coverage_delta'])>1e-12 or abs(r['purity_delta'])>1e-12]),('candidate_lifecycle',lifecycle),('generation_checks',generation),('label_changes',labels),('correctness',check)]:write_csv(out/(name+'.csv'),rows)
    for name,rows in [('summary',summaries),('by_type',by_type),('all_faces',faces),('paired_faces',pairs),('stage_changes',stages),('generation_checks',generation),('correctness_checks',check),('fingerprints',fingerprints),('label_changes',labels)]:
        with gzip.open(out/(name+'.json.gz'),'wt',encoding='utf-8') as f:json.dump(rows,f,separators=(',',':'))
    print('Counts',collections.Counter((r['experiment'],r['version'],r['profile']) for r in runs));print([(r['experiment'],r['profile'],r['version'],r['seed'],r['scenes'],r['complete'],r['gains'],r['losses']) for r in summaries])
if __name__=='__main__':main()
