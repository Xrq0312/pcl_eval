"""Archived candidate lifecycle audit, using input-only frontend normals."""
import json,subprocess,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from abc_dataset_builder.io import read_binary_xyz_ply
from evaluate import proposal_support,pred_surface_distances
from surface_v6_offline import cached_gt
ROOT=Path(__file__).resolve().parents[1];BASE=ROOT/'results/surface_refine_v8'
def main():
    jobs=json.loads((BASE/'diagnostic_jobs.json').read_text());unique={Path(j['sample']).name:j for j in jobs};folder=BASE/'frontend';folder.mkdir(exist_ok=True)
    def frontend(item):
        name,j=item;prefix=folder/name
        if not prefix.with_suffix('.normals.bin').exists():
            with (folder/(name+'.log')).open('w') as out:subprocess.run([str(ROOT/'build-native/Release/surface_v6_tests.exe'),'--frontend',j['sample'],'1337',str(prefix)],stdout=out,stderr=subprocess.STDOUT,check=True)
    with ThreadPoolExecutor(2) as pool:list(pool.map(frontend,unique.items()))
    result=[]
    for name,j in unique.items():
        sample=Path(j['sample']);points=read_binary_xyz_ply(sample/'points.ply').astype(float);gt=cached_gt(sample);normals=np.fromfile(folder/(name+'.normals.bin'),dtype=np.float64).reshape(-1,3)
        for case in jobs:
            if Path(case['sample']).name!=name:continue
            data=json.loads(Path(case['candidate_file']).read_text())
            for face in case['faces']:
                mask=gt==face['gt'];ids=np.flatnonzero(mask);pilot=ids[::max(1,len(ids)//1024)];stages=[]
                for stage in ['screened_proposals','refit_failed_proposals','filtered_proposals','proposals','selected_models']:
                    best=0.;chosen=None;full_checks=0
                    for m in data['diagnostics'].get(stage,[]):
                        if m['type']!=face['type'] or not m.get('fit_threshold'):continue
                        # Offline coarse screening only. A high-overlap witness
                        # is conclusive; absence after this screen is NOT proof
                        # that generation could never explain the true face.
                        if np.mean(pred_surface_distances(points[pilot],m['type'],m['coefficients'])<=m['fit_threshold'])<.3:continue
                        support=proposal_support(m,points,normals,data['config']);intersection=int(np.count_nonzero(support&mask));iou=intersection/max(1,int(support.sum())+len(ids)-intersection);full_checks+=1
                        if iou>best:best=iou;chosen=m['audit_id']
                    stages.append(dict(stage=stage,best_iou=best,audit_id=chosen,full_support_checks=full_checks,negative_evidence='pilot-screened lower bound, not an exhaustive generation absence proof'))
                result.append(dict(sample=name,seed=case['seed'],gt=face['gt'],type=face['type'],stages=stages))
        print(name,flush=True)
    (BASE/'candidate_attribution.json').write_text(json.dumps(result,indent=2))
if __name__=='__main__':main()
