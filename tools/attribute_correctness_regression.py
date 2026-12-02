"""Evidence-based stage attribution for every gained/lost primary face."""
import argparse,collections,gzip,json
from pathlib import Path
from report_correctness_regression import BASE,ORDER,write_csv
def load(path):return json.loads(path.read_text())
def stale_support_evidence(prior_before,prior_after):
    if prior_before and prior_after:return 'nonzero support prior reads stale baseline counts; synchronization can change this active cost term'
    return 'baseline support counts are stale, but the official recommended joint_support_prior is zero: this stale-count observation does not establish an active support-prior cause'
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=BASE/'report');args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    pairs=json.load(gzip.open(BASE/'report/paired_faces.json.gz','rt'));rows=[]
    for p in pairs:
        if not p['primary'] or not (p['gain'] or p['loss']):continue
        suffix=Path(f"seed_{p['seed']}")/p['profile']/p['sample'];before=BASE/p['experiment']/'before'/suffix;after=BASE/p['experiment']/'after'/suffix
        bs=load(before/'stages.json');ss=load(after/'stages.json');bm=load(before/'out_primitives.json');am=load(after/'out_primitives.json');bl=load(before/'lifecycle.json');al=load(after/'lifecycle.json')
        earliest=next((s for s in ORDER if s in bs and s in ss and bs[s]['ownership']=='exclusive' and bs[s]['label_sha256']!=ss[s]['label_sha256']),None)
        sampled=lambda m:[(x['id'],x['event'],x['sample'],x['model']['coefficients']) for x in m['diagnostics']['candidate_audit'] if x['event'] in ['sampled','invalid_model'] and x['sample']]
        sample_equal=sampled(bm)==sampled(am);models=lambda m:[(x['audit_id'],x['type'],x['coefficients'],x['fit_threshold'],x['score'],x['points']) for x in m]
        accepted_equal=models(bm['diagnostics']['proposals'])==models(am['diagnostics']['proposals']);selected_equal=models(bm['diagnostics']['selected_models'])==models(am['diagnostics']['selected_models'])
        accepted_before={m['audit_id']:m for m in bm['diagnostics']['proposals']};accepted_after={m['audit_id']:m for m in am['diagnostics']['proposals']};candidate_changes=[]
        after_failed={e['id'] for e in am['diagnostics']['candidate_audit'] if e['event']=='refit_failed'}
        for key in accepted_before.keys()&accepted_after.keys():
            x=accepted_before[key];y=accepted_after[key]
            if x['fit_threshold']!=y['fit_threshold'] or x['score']!=y['score'] or x['points']!=y['points']:
                candidate_changes.append(dict(audit_id=key,type=x['type'],parameters_equal=x['coefficients']==y['coefficients'],threshold_before=x['fit_threshold'],threshold_after=y['fit_threshold'],points_before=x['points'],points_after=y['points'],score_before=x['score'],score_after=y['score'],after_refit_failure=key in after_failed))
        threshold_diffs=[];stale=[];stage=earliest
        if stage:
            xx={m['id']:m for m in bs[stage]['models']};yy={m['id']:m for m in ss[stage]['models']}
            fallback_ids={e['id'] for e in am['diagnostics']['candidate_audit'] if e['event']=='joint_refit_fallback'}
            for key in xx.keys()&yy.keys():
                if xx[key]['fit_threshold']!=yy[key]['fit_threshold']:
                    threshold_diffs.append(dict(audit_id=key,before=xx[key]['fit_threshold'],after=yy[key]['fit_threshold'],same_parameters=xx[key]['coefficients']==yy[key]['coefficients'],after_has_fallback=key in fallback_ids))
            previous='initial' if stage=='joint_0' else 'joint_0' if stage=='joint_1' else 'joint_1' if stage=='pre_surface' else None
            if previous:
                stale=[dict(audit_id=m['id'],stored=m['stored_support'],actual=m['actual_support']) for m in bs[previous]['models'] if m.get('points_labels_equal') is False]
        explanations=[]
        if not sample_equal:explanations.append('minimal sample/model sequence changed in generation; inspect invalid normals before claiming RNG regression')
        elif not accepted_equal:explanations.append('minimal samples equal but accepted pool changed after refit/absolute fallback checks')
        elif not selected_equal:explanations.append('accepted pool equal but selected descriptors differ')
        else:explanations.append('same accepted and selected descriptors; divergence is downstream')
        if any(c['parameters_equal'] and c['after_refit_failure'] for c in candidate_changes):explanations.append('same-parameter candidates keep the last validated support/threshold after a rejected refit; old false-success path expanded/recomputed support and scores, changing candidate ranking even where accepted IDs stayed present')
        if threshold_diffs and any(t['after_has_fallback'] for t in threshold_diffs):explanations.append('old fallback threshold adaptation differs from fixed fallback preserving the pre-update threshold')
        prior_before=bm['config'].get('joint_support_prior');prior_after=am['config'].get('joint_support_prior')
        if stale:explanations.append(stale_support_evidence(prior_before,prior_after))
        progression=[]
        for stage in ORDER:
            if stage not in bs or stage not in ss:continue
            def face(m):
                rr=[dict(audit_id=x['id'],type=x['type'],**x['faces'][str(p['gt'])]) for x in m['models'] if str(p['gt']) in x.get('faces',{})]
                return sorted(rr,key=lambda x:-x['coverage'])[:5]
            progression.append(dict(stage=stage,ownership=ss[stage]['ownership'],before=face(bs[stage]),after=face(ss[stage])))
        row=dict(experiment=p['experiment'],profile=p['profile'],seed=p['seed'],sample=p['sample'],gt=p['gt'],type=p['type'],gain=p['gain'],loss=p['loss'],coverage_before=p['coverage_before'],coverage_after=p['coverage_after'],purity_before=p['purity_before'],purity_after=p['purity_after'],earliest_global_label_change=earliest,minimal_sequence_equal=sample_equal,accepted_descriptors_equal=accepted_equal,accepted_ids_equal=accepted_before.keys()==accepted_after.keys(),candidate_descriptor_changes=candidate_changes,selected_descriptors_equal=selected_equal,threshold_differences=threshold_diffs,baseline_stale_support=stale,support_prior_before=prior_before,support_prior_after=prior_after,evidence=explanations,stages=progression)
        rows.append(row)
    (args.output/'failure_attribution.json').write_text(json.dumps(rows,indent=2));write_csv(args.output/'failure_attribution.csv',[{k:v for k,v in row.items() if k!='stages'} for row in rows]);print('Attributed',len(rows),'gained/lost primary faces')
if __name__=='__main__':main()
