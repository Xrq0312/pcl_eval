"""Offline stage attribution: exclusive labels versus overlapping potential support."""
import json,struct
from pathlib import Path
import numpy as np
from run_surface_v8 import cases
from surface_v6_offline import cached_gt
BASE=Path('results/surface_refine_v8')
ORDER=['initial','joint_0','joint_1','pre_surface','surface_fitted','surface_grow_0','surface_grow_1','surface_merged','surface_competed','final']
def main():
    mapping={(c['name'],c['seed']):c for c in cases('all',[1337,2027,7331],None)};rows=[];relations=[]
    for folder in sorted((BASE/'r2_focus').glob('seed_*/*/scene_*')):
        method=folder.parent.name
        if not (folder/'run.json').exists():continue
        meta=json.loads((folder/'out_primitives.json').read_text());counts={k:v for k,v in meta['diagnostics']['proposal_counts'].items() if k.startswith('v8_joint')};
        if method=='joint':relations.append(dict(sample=folder.name,seed=folder.parents[1].name,counts=counts))
        if method not in ['lm','joint','types']:continue
        seed=int(folder.parents[1].name.split('_')[1]);sample=mapping[folder.name,seed]['sample'];gt=cached_gt(sample)
        faces=[r for r in json.loads((folder/'faces.json').read_text()) if r['gt_points']>=50000];stages={}
        for stage in ORDER:
            prefix=folder/('out_stage_'+stage);file=Path(str(prefix)+'.json')
            if not file.exists():continue
            models=json.loads(file.read_text());label_file=Path(str(prefix)+'.labels.bin');supports=[]
            if label_file.exists():
                labels=np.fromfile(label_file,dtype=np.int32);supports=[np.flatnonzero(labels==j) for j in range(len(models))];ownership='exclusive labels'
            else:
                ownership='overlapping potential supports'
                with Path(str(prefix)+'.supports.bin').open('rb') as stream:
                    for m in models:
                        n=struct.unpack('<Q',stream.read(8))[0];supports.append(np.frombuffer(stream.read(4*n),dtype=np.int32))
            entries=[]
            for face in faces:
                explanations=[]
                for m,ids in zip(models,supports):
                    overlap=int(np.count_nonzero(gt[ids]==face['gt']))
                    if overlap:explanations.append(dict(audit_id=m['id'],type=m['type'],coverage=overlap/face['gt_points'],purity=overlap/max(1,len(ids)),points=len(ids),coefficients=m['coefficients']))
                explanations.sort(key=lambda x:-x['coverage']);entries.append(dict(gt=face['gt'],truth_type=face['type'],explanations=explanations[:8]))
            stages[stage]=dict(ownership=ownership,faces=entries)
        rows.append(dict(sample=folder.name,seed=seed,method=method,stages=stages))
    (BASE/'stage_attribution.json').write_text(json.dumps(dict(stages=rows,joint_relations=relations),indent=2));print('Stage cases',len(rows),'joint cases',len(relations))
if __name__=='__main__':main()
