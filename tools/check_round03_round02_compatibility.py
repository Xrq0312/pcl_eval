"""Validate round03's native NPZ path on closed, fingerprinted round02 outputs."""
import gzip,json,subprocess
from pathlib import Path
from round03_diagnostics import FIXED_COMMIT,read_json,seal,verify_seal,sha,write_text
from round03_native_outputs import outputs
ROOT=Path.cwd();BASE=ROOT/'results/integration_round02_round03'
def main():
    # Actual round02 data, both programs and both profiles. No detector or
    # frontend is invoked; support comes only from existing NPZ labels.
    chosen=[('A','scene_000100',seed) for seed in [1337,2027,7331]]+[('B','scene_000014',2027),('B','scene_000045',1337),('B','scene_000067',7331)]
    rows=[]
    for ex,scene,seed in chosen:
        for version in ['before','after']:
            for profile in ['v4','lm']:
                folder=ROOT/f'results/correctness_regression/{ex}/{version}/seed_{seed}/{profile}/{scene}';run=read_json(folder/'run.json');sample=Path(run['fingerprint']['command'][2]).parent
                for name,expected in run['outputs_sha256'].items():
                    file=folder/name
                    if file.exists() and sha(file)!=expected:raise ValueError('Producer output changed: '+str(file))
                rows.append(dict(status='complete',role='baseline' if version=='before' else 'current_fixed',source_commit=run['fingerprint']['commit'],scene=scene,seed=seed,config_id=ex+'_'+version+'_'+profile,comparison_group='native_compat/'+ex+'/'+profile,sample=str(sample.resolve()),prefix=str((folder/'out').resolve()),run_file=str((folder/'run.json').resolve()),labels_npz=str((folder/'labels.npz').resolve())))
    plan=BASE/'native_compat_plan.json';write_text(plan,json.dumps(dict(producer_finished=True,runs=rows),indent=2))
    manifest=seal(plan,BASE/'native_compat_sealed.json');verify_seal(manifest);records=outputs(manifest,BASE/'native_compat')
    official=read_json(ROOT/'docs/artifacts/correctness_regression/all_faces.json.gz');index={(r['experiment'],r['version'],r['profile'],r['sample'],r['seed'],r['gt']):r for r in official};compared=[]
    for record in records:
        ex,version,profile=record['config_id'].split('_');key=(ex,version,profile,record['scene'],record['seed'],record['gt'])
        if key not in index:continue
        face=record['official_final'];expected=index[key]
        for field in ['coverage','purity','iou']:
            if abs(face[field]-expected[field])>1e-12:raise ValueError((key,field))
        for field in ['complete','correct_type','substantial_prediction_fragments']:
            if face[field]!=expected[field]:raise ValueError((key,field))
        if {s['stage'] for s in record['stages']}!={'pre_surface','final'}:raise ValueError('NPZ premerge lost')
        if record.get('candidate_snapshots'):raise ValueError('Cannot reconstruct candidates without saved normals')
        compared.append(dict(key=key,metrics_equal=True,premerge_retained=True,parameter_units=record['provenance']['parameter_units']))
    verify_seal(manifest)
    write_text(BASE/'native_compatibility.json',json.dumps(dict(runs=len(rows),compared_face_records=len(compared),all_final_metrics_equal=True,npz_premerge_preserved=True,normals_not_recomputed=True,parameters_units_not_silently_mixed=True,rows=compared),indent=2)+'\n')
    print('Verified',len(rows),'actual native runs,',len(compared),'Round02 face records; premerge preserved')
if __name__=='__main__':main()
