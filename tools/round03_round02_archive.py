"""Read completed round02 committed archives; no detector, fitting or old-cache writes."""
import argparse,collections,gzip,hashlib,io,json,zipfile
from pathlib import Path
from round03_diagnostics import (FIXED_COMMIT,ORDER,json_text,make_record,metrics,read_json,sha,snapshot,write_report,write_text)
BEFORE='34c22bad7a70525405bd0dc95a388203f9adfc28'
def verified_archive(root):
    manifest=read_json(root/'sha256.json')
    for name,h in manifest.items():
        path=(root/name).resolve()
        if not path.is_relative_to(root.resolve()) or sha(path)!=h:raise ValueError('Round02 archive hash mismatch: '+name)
    return manifest
def entry_json(archive,name):return json.loads(archive.read(name))
def normalized_states(stages,face,evidence):
    if face['gt_points']<10000:raise ValueError('Round02 derived stages cannot prove absence below the archived GT reporting scope')
    states=[];gid=str(face['gt'])
    for name in ORDER:
        if name not in stages:continue
        stage=stages[name];ownership='exclusive' if stage['ownership']=='exclusive' else 'potential';explanations=[]
        for index,m in enumerate(stage['models']):
            if gid not in m['faces']:continue
            f=m['faces'][gid]
            explanations.append(dict(model_index=index,audit_id=m['id'],type=m['type'],points=m.get('actual_support') if ownership=='exclusive' else m.get('stored_support'),**metrics(f['coverage'],f['purity']),geometry_rmse=m.get('actual_rmse') if ownership=='exclusive' else None,reported_rmse=m.get('rmse'),parameter_error=None,fit_threshold=m['fit_threshold'],coefficients=m['coefficients'],proposal_source=m.get('source')))
        explanations.sort(key=lambda x:-x['coverage'])
        state=snapshot(name,ownership,explanations,face['type'],evidence+'#'+name,exhaustive=True,gt_points=face['gt_points'])
        state['derivation']='Round02 recorded per-model GT overlap over all models; exhaustive only within its >=10000-point GT reporting scope. Raw stage point identities were not retained.'
        states.append(state)
    return states
def records_from_archive(root):
    root=Path(root);manifest=verified_archive(root);faces=read_json(root/'all_faces.json.gz');fp=read_json(root/'fingerprints.json.gz');programs=read_json(root/'programs.json.gz');recovery=read_json(root/'input_recovery.json.gz');gt={r['sample']:r for r in recovery['samples']}
    runs={}
    for r in fp:
        p=r['path'].replace('\\','/');suffix=p.split('results/correctness_regression/')[1].rsplit('/run.json',1)[0];runs[suffix]=r
    groups=collections.defaultdict(list)
    for face in faces:groups[f"{face['experiment']}/{face['version']}/seed_{face['seed']}/{face['profile']}/{face['sample']}"].append(face)
    if len(groups)!=428:raise ValueError('Round02 formal run count differs from 428')
    records=[];audits=[]
    with zipfile.ZipFile(root/'sample_and_ownership_evidence.zip') as ownership,zipfile.ZipFile(root/'generation_metadata_before.zip') as old,zipfile.ZipFile(root/'generation_metadata_after.zip') as fixed:
        for suffix,ff in sorted(groups.items()):
            ex,version,seed,profile,scene=suffix.split('/');r=runs[suffix];finger=r['fingerprint'];expected=BEFORE if version=='before' else FIXED_COMMIT
            if finger['commit']!=expected or finger['exe_sha256']!=programs[version]['exe_sha256'] or finger['source_manifest_sha256']!=programs[version]['manifest_sha256']:raise ValueError('Unbound program/source fingerprint: '+suffix)
            if finger['input_sha256']!=gt[scene]['points_sha256'] or finger['pixel_sha256']!=gt[scene]['pixel_sha256']:raise ValueError('Input restoration fingerprint mismatch')
            stages=entry_json(ownership,suffix+'/stages.json');correct=entry_json(ownership,suffix+'/correctness.json');lifecycle=entry_json(ownership,suffix+'/lifecycle.json');config=None;events=[]
            if ex=='B':
                meta=entry_json(old if version=='before' else fixed,suffix+'/generation_metadata.json');config=meta['config'];events=meta['diagnostics']['candidate_audit']
                if config['joint_support_prior']!=0:raise ValueError('Official recommended prior expected zero')
            summary=dict(run=suffix,commit=expected,archive_fingerprints_bound=True,config_exported=config is not None,joint_support_prior=config.get('joint_support_prior') if config else None,final_statistics_violations=len(correct['final_model_violations']),premerge_state_mismatches=len(correct['premerge_count_mismatch']),fallbacks=correct['fallback_checks'])
            audits.append(summary)
            if version=='after' and (summary['final_statistics_violations'] or summary['premerge_state_mismatches'] or any(not x['legal'] or not x['threshold_unchanged'] for x in summary['fallbacks'])):raise ValueError('Fixed state consistency failure')
            event_index=collections.defaultdict(list)
            for e in events:event_index[e['id']].append(e['event'])
            for face in ff:
                official={**face,'primary_large_face':face['gt_points']>=50000,'visible_support_rmse':face['geometric_rmse'],'rmse_evidence':'Round02 independently recomputed on detector CSV coordinates before archival cleanup'}
                states=normalized_states(stages,face,'sample_and_ownership_evidence.zip!'+suffix+'/stages.json')
                provenance=dict(role='baseline' if version=='before' else 'current_fixed',comparison_group=ex+'/'+profile,run_file=r['path'],scope='Completed committed round02 derived stages; no replay and no reconstructed frontend',gt_labels_sha256=gt[scene]['gt_sha256'],gt_primitives_sha256=gt[scene]['primitives_sha256'],parameter_units='length mm; angles rad',source_fingerprint=finger,producer_outputs_sha256=r['outputs_sha256'],effective_config=config,effective_config_limit='B exported config retained; A follows bound protocol/command/default source, not a fabricated exported config',run_archive_reference=suffix)
                record=make_record('completed_native_outputs',scene,face['seed'],ex+'_'+version+'_'+profile,official,states,provenance);record['source_commit']=expected
                record['effective_config_sha256']=hashlib.sha256(json_text(config).encode()).hexdigest() if config else None
                ids=sorted({m['audit_id'] for s in states for m in s['explanations'] if m['audit_id']>=0})
                record['candidate_lifecycle']=[dict(audit_id=i,events=event_index[i],identity_limit='inherited audit ID is not a unique parameter-version lineage') for i in ids if i in event_index]
                record['candidate_lifecycle_summary']=dict(**{k:v for k,v in lifecycle.items() if k not in ['all_counters','all_events']},mode='frozen accepted import; generation skipped' if ex=='A' else 'full generation; per-face early support unknown without recorded normals')
                record['candidate_snapshots']=[]
                record['missing_evidence']+=['raw intermediate labels/support binaries deleted by round02 archival protocol','detector normals; no per-face generation support reconstructed','post-connectivity isolated snapshot','full pointwise winner/runner-up and retirement ledger']
                record['secondary_reasons']=[]
                if not face['correct_type']:record['secondary_reasons'].append('official_final_type_mismatch_or_unmatched')
                if face['coverage']<.95:record['secondary_reasons'].append('official_final_coverage_below_95pct')
                if face['purity']<.95:record['secondary_reasons'].append('official_final_pollution; not proof of an explicit wrong merge')
                potential=[s for s in states if s['ownership']=='potential'];last=potential[-1] if potential else None
                if last and last['high_coverage_same_type_explanations']>=2 and not face['complete']:
                    record['secondary_reasons'].append('multiple_high_coverage_same_type_potential_explanations_before_final_incomplete; competition_cause_not_unique')
                record['state_consistency_issues']=[summary] if summary['final_statistics_violations'] or summary['premerge_state_mismatches'] else []
                records.append(record)
    verified_archive(root)
    return records,audits,manifest
def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',type=Path,default=Path('docs/artifacts/correctness_regression'));p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.resolve().is_relative_to(a.archive.resolve()) or a.archive.resolve().is_relative_to(a.output.resolve()):raise ValueError('Output must be disjoint from source archives')
    records,audits,manifest=records_from_archive(a.archive)
    from jsonschema import Draft202012Validator
    schema=read_json(Path(__file__).resolve().parents[1]/'docs/artifacts/round03/diagnostic_schema.json');Draft202012Validator(schema).validate(dict(schema_version='round03/1',records=records,summary={}))
    summary=write_report(a.output,records,dict(source='committed round02 archives',round02_commit='a34f06a6235c42180401578fd59cd95d486698f0',runs=428,face_scope='same >=10000 target records as Round02; primary>=50000',parameter_units='mm/rad',missing_A_scene_seed=236,admission='Evidence accepted; complete100 detection acceptance failed; no promotion of algorithm'))
    write_text(a.output/'formal_input_seal.json',json.dumps(dict(producer_finished=True,archive_files=manifest,programs_verified=True,scope='Only committed, finalized archives consumed'),indent=2)+'\n')
    write_text(a.output/'producer_consistency.json',json.dumps(audits,indent=2)+'\n')
    print(json_text(summary))
if __name__=='__main__':main()
