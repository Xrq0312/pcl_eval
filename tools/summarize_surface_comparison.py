"""Summarize the frozen v3 regression experiment, without selecting parameters."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from evaluate_large_surfaces import summarize


def enriched(rows):
    result = summarize(rows)
    result['low_purity_matches'] = sum(r['pred'] >= 0 and r['purity'] < .95 for r in rows)
    result['near_complete_but_impure'] = sum(r['coverage'] >= .95 and r['purity'] < .95 for r in rows)
    return result


def read_faces(folder, method):
    rows = []
    for path in sorted((folder/method).glob('*/large_faces.json')):
        rows.extend(json.loads(path.read_text(encoding='utf-8')))
    return rows


def frontend_digest(path):
    """Hash precisely the shared point order, XYZ and normals, not predictions."""
    digest = hashlib.sha256()
    with path.open(newline='', encoding='utf-8') as stream:
        reader = csv.reader(stream)
        header = next(reader)
        indices = [header.index(k) for k in ('point_index','x','y','z','normal_x','normal_y','normal_z')]
        for row in reader:
            digest.update((','.join(row[i] for i in indices)+'\n').encode())
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment', type=Path, default=Path('results/v3_surface_lab/validation'))
    parser.add_argument('--output', type=Path, default=Path('results/v3_surface_lab/comparison'))
    parser.add_argument('--verify-frontend', action='store_true')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    old = json.loads((root/'results/abc_geometry_v3_algorithm/large_surfaces/large_surfaces.json').read_text())
    variants = [
        ('legacy_joint', 'Previous joint_opt (80, original normals)', None, None),
        ('joint_common', 'joint_opt (1000, repaired normals)', 'native_common', 'joint_opt'),
        ('refine_legacy', 'surface_refine (80, original normals)', 'native_legacy_frontend', 'surface_refine'),
        ('refine_common', 'surface_refine (1000, repaired normals)', 'native_common', 'surface_refine'),
        ('cgal_matched', 'CGAL (epsilon 0.005D)', 'cgal_matched', 'cgal'),
        ('cgal_tuned', 'CGAL (epsilon 0.0002D, train selected)', 'cgal_tuned', 'cgal'),
    ]
    result, faces, table = {}, {}, []
    for key,title,folder,method in variants:
        rows = old['faces'] if folder is None else read_faces(args.experiment/folder, method)
        sample_ids = sorted(set(r['sample'] for r in rows))
        if len(sample_ids) != 15 or len(rows) != 73:
            raise ValueError(f'Incomplete results for {key}: {len(sample_ids)} samples / {len(rows)} faces')
        faces[key] = rows
        summary = None if folder is None else json.loads((args.experiment/folder/'summary.json').read_text())[method]
        result[key] = {'title':title,'primary_50k':enriched([r for r in rows if r['gt_points']>=50000]),
            'by_size':{name:enriched([r for r in rows if lo<=r['gt_points']<hi])
                       for name,lo,hi in [('10k_50k',10000,50000),('50k_100k',50000,100000),('100k_plus',100000,float('inf'))]},
            'by_type_50k':{kind:enriched([r for r in rows if r['gt_points']>=50000 and r['type']==kind]) for kind in ['plane','sphere','cylinder']},
            'algorithm_seconds_median': summary['algorithm_seconds_median'] if summary else None,
            'algorithm_seconds_mean': summary['algorithm_seconds_mean'] if summary else None}
        table.append({'variant':key,**result[key]['primary_50k'],
                      'complete_100k':result[key]['by_size']['100k_plus']['complete_faces'],
                      'algorithm_seconds_median':result[key]['algorithm_seconds_median']})
    base = {(r['sample'],r['gt']):r for r in faces['legacy_joint']}
    common = {(r['sample'],r['gt']):r for r in faces['joint_common']}
    tuned = {(r['sample'],r['gt']):r for r in faces['cgal_tuned']}
    changes=[]
    for row in faces['refine_common']:
        identity=(row['sample'],row['gt'])
        if row['gt_points']>=50000:
            changes.append({'sample':row['sample'],'gt':row['gt'],'type':row['type'],'gt_points':row['gt_points'],
                            'legacy_complete':base[identity]['complete'],'common_joint_complete':common[identity]['complete'],
                            'refine_complete':row['complete'], 'refine_coverage':row['coverage'],'refine_purity':row['purity'],
                            'refine_correct_type':row['correct_type'],
                            'cgal_complete':tuned[identity]['complete'], 'cgal_coverage':tuned[identity]['coverage'],
                            'cgal_purity':tuned[identity]['purity'], 'cgal_correct_type':tuned[identity]['correct_type']})
    parity=[]
    if args.verify_frontend:
        for sample in sorted(set(r['sample'] for r in faces['refine_common'])):
            paths = {key:args.experiment/folder/method/sample/'out_labels.csv' for key,_,folder,method in variants
                     if key in ('joint_common','refine_common','cgal_matched','cgal_tuned')}
            hashes={key:frontend_digest(path) for key,path in paths.items()}
            meta=json.loads(paths['cgal_tuned'].with_name('out_primitives.json').read_text())
            parity.append({'sample':sample,'identical':len(set(hashes.values()))==1,'sha256':hashes,
                           'points':meta['num_points'],'cgal_valid_normal_points':meta['config']['normal_valid_points']})
        if not all(r['identical'] for r in parity): raise ValueError('Common frontend differs')
    args.output.mkdir(parents=True,exist_ok=True)
    payload={'scope':'validation15 at 1024x1024; visible CAD faces; test15 not evaluated',
             'complete_definition':'correct type AND coverage>=0.95 AND purity>=0.95; Hungarian over ALL faces',
             'fragment_definition':'>=2 predictions each containing >=5% of this GT face',
             'low_purity_definition':'matched prediction purity<0.95; includes contamination, not a proof of topological merging',
             'methods':result,'primary_face_changes':changes,'common_frontend_equivalence':parity}
    payload['paired_changes_50k']={
        'gained_vs_legacy':sum(r['refine_complete'] and not r['legacy_complete'] for r in changes),
        'lost_vs_legacy':sum(r['legacy_complete'] and not r['refine_complete'] for r in changes),
        'gained_vs_common_joint':sum(r['refine_complete'] and not r['common_joint_complete'] for r in changes),
        'lost_vs_common_joint':sum(r['common_joint_complete'] and not r['refine_complete'] for r in changes),
        'native_only_complete_vs_cgal':sum(r['refine_complete'] and not r['cgal_complete'] for r in changes),
        'cgal_only_complete_vs_native':sum(r['cgal_complete'] and not r['refine_complete'] for r in changes),
    }
    (args.output/'comparison.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    for name,rows in [('summary.csv',table),('primary_face_changes.csv',changes)]:
        with (args.output/name).open('w',newline='',encoding='utf-8') as stream:
            writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    keys=['legacy_joint','joint_common','refine_common','cgal_matched','cgal_tuned']
    colors=['#9ca3af','#64748b','#059669','#f59e0b','#8b5cf6']
    labels=['Previous native','Native / common input','Refined native','CGAL / matched eps','CGAL / train tuned']
    fig,axes=plt.subplots(1,3,figsize=(15,4.5))
    for ax,bucket,title,total in zip(axes,['primary_50k','50k_100k','100k_plus'],['All large faces (>=50k)','50k-100k points','>=100k points'],[26,17,9]):
        counts=[(result[k]['primary_50k'] if bucket=='primary_50k' else result[k]['by_size'][bucket])['complete_faces'] for k in keys]
        bars=ax.bar(np.arange(len(keys)),np.asarray(counts)/total*100,color=colors)
        ax.set_ylim(0,112);ax.set_title(title);ax.set_ylabel('Complete typed recovery (%)')
        ax.set_xticks([]);ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
        for bar,n in zip(bars,counts):ax.text(bar.get_x()+bar.get_width()/2,bar.get_height()+2,f'{n}/{total}',ha='center')
    fig.legend([plt.Rectangle((0,0),1,1,color=c) for c in colors],labels,loc='lower center',ncol=5,frameon=False)
    fig.suptitle('v3 validation15 | coverage >=95% AND purity >=95% AND correct type')
    fig.tight_layout(rect=(0,.1,1,.94))
    fig.savefig(args.output/'complete_recovery.png',dpi=160);plt.close(fig)
    print(json.dumps(table,indent=2))


if __name__=='__main__':main()
