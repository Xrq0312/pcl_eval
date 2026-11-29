"""Collect all v4 phases without hiding paired regressions or CAD aliases."""
import argparse
import csv
import json
from pathlib import Path

from evaluate_large_surfaces import summarize
from run_surface_refine_ablation import sha
from audit_surface_failures import same_surface


def faces(folder):
    rows=[]
    for path in sorted(folder.glob('scene_*/faces.json')):rows+=json.loads(path.read_text())
    return [r for r in rows if r['gt_points']>=50000]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('results/surface_refine_v4'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/final_report'))
    parser.add_argument('--allow-partial',action='store_true')
    parser.add_argument('--candidate',default='interactions/guard_prior_connected')
    args=parser.parse_args();workspace=Path(__file__).resolve().parents[1]
    roots={'phase1':'experiments_r1','finite_safety':'safe_experiments','safe_controls':'safe_controls','interactions':'interactions',
           'fixed_connected':'fixed_connected'}
    table=[];paired={};regressions=[];source_checks=[]
    for phase,relative in roots.items():
        for seed in (1337,2027,7331):
            folder=args.root/relative/f'seed_{seed}'
            if not folder.exists():continue
            baseline=faces(args.root/'experiments_r1'/f'seed_{seed}'/'baseline')
            reference={(r['sample'],r['gt']):r for r in baseline}
            for method_folder in sorted(p for p in folder.iterdir() if p.is_dir()):
                rows=faces(method_folder)
                if len(rows)!=26:
                    if args.allow_partial:continue
                    raise ValueError('Incomplete method '+str(method_folder))
                changes=[]
                for row in rows:
                    before=reference[row['sample'],row['gt']]
                    change={'sample':row['sample'],'gt':row['gt'],'type':row['type'],
                            'before':before,'after':row,'coverage_change':row['coverage']-before['coverage'],
                            'purity_change':row['purity']-before['purity']}
                    changes.append(change)
                    if change['coverage_change']<-.01 or change['purity_change']<-.01:
                        regressions.append({'phase':phase,'method':method_folder.name,'seed':seed,**change})
                key=f'{phase}/{seed}/{method_folder.name}';paired[key]=changes
                table.append({'phase':phase,'seed':seed,'method':method_folder.name,**summarize(rows),
                    'complete_100k':sum(r['complete'] for r in rows if r['gt_points']>=100000),
                    'gained':sum(not r['before']['complete'] and r['after']['complete'] for r in changes),
                    'lost':sum(r['before']['complete'] and not r['after']['complete'] for r in changes),
                    'low_purity':sum(r['pred']>=0 and r['purity']<.95 for r in rows),
                    'near_zero_support':sum(r['coverage']<.05 for r in rows),
                    'largest_coverage_drop':min(0.,min(c['coverage_change'] for c in changes)),
                    'largest_purity_drop':min(0.,min(c['purity_change'] for c in changes))})
            frozen=json.loads((folder/'frozen_protocol.json').read_text())
            for name,value in frozen['files'].items():
                path=Path(name)
                if phase=='phase1':
                    relative_path=path.relative_to(workspace) if path.is_absolute() else path
                    archived=args.root/'phase1_source'/relative_path
                    if path.name=='native_primitive_fit.exe':archived=args.root/'phase1_source/native_primitive_fit.exe'
                    if archived.exists():path=archived
                elif sha(path)!=value:
                    relative_path=path.relative_to(workspace) if path.is_absolute() else path
                    archived=args.root/'phase2_source'/relative_path
                    if archived.exists():path=archived
                source_checks.append({'phase':phase,'seed':seed,'file':name,'checked_path':str(path),'identical':sha(path)==value})
    if not all(r['identical'] for r in source_checks):raise ValueError('Frozen source or executable mismatch')
    stability={}
    for phase,method in sorted({(r['phase'],r['method']) for r in table}):
        rows=[r for r in table if r['phase']==phase and r['method']==method]
        stability[phase+'/'+method]={'seeds':[r['seed'] for r in rows],
            'gains':sum(r['gained'] for r in rows),'losses':sum(r['lost'] for r in rows),
            'complete_counts':{str(r['seed']):r['complete_faces'] for r in rows},
            'eligible_complete_metric':len(rows)==3 and not any(r['lost'] for r in rows) and any(r['gained'] for r in rows),
            'largest_coverage_drop':min(r['largest_coverage_drop'] for r in rows),
            'largest_purity_drop':min(r['largest_purity_drop'] for r in rows)}
    candidate_phase,candidate_method=args.candidate.split('/')
    candidate_key=args.candidate
    candidate_status=stability.get(candidate_key,{})
    selected_rows=paired.get(f'{candidate_phase}/1337/{candidate_method}',[])
    aliases=[]
    for change in selected_rows:
        row=change['after']
        if row['complete']:continue
        sample=workspace/'results/abc_geometry_v3_algorithm/validation_samples'/row['sample']
        metadata=json.loads((sample/'metadata.json').read_text())
        primitives={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
        contaminants=[]
        for other in row.get('contaminants',[]):
            alias=same_surface(primitives[row['gt']],primitives[other['gt']],1e-7*metadata['bbox_diagonal'])
            contaminants.append({**other,'same_analytic_surface':alias,
                                 'classification':'connected_same_surface_alias' if alias and 'connect' in candidate_method else 'geometric_contamination'})
        aliases.append({'sample':row['sample'],'gt':row['gt'],'type':row['type'],'metrics':row,'contributors':contaminants})
    args.output.mkdir(parents=True,exist_ok=True)
    for name,data in [('summary.json',table),('paired_faces.json',paired),('axis_regressions.json',regressions),
                      ('stability.json',stability),('frozen_source_checks.json',source_checks)]:
        (args.output/name).write_text(json.dumps(data,indent=2),encoding='utf-8')
    (args.output/'remaining_failures.json').write_text(json.dumps(aliases,indent=2),encoding='utf-8')
    (args.output/'recommendation_candidate.json').write_text(json.dumps({'candidate':candidate_key,'status':candidate_status,
        'scope':'Completeness-metric eligibility does not mean no coverage/purity regressions; read every paired face.',
        'seed_1337_faces':selected_rows},indent=2),encoding='utf-8')
    with (args.output/'summary.csv').open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(table[0]));writer.writeheader();writer.writerows(table)
    print(json.dumps(stability,indent=2))


if __name__=='__main__':main()
