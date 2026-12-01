"""Offline finite-domain prediction audit of sphere duplication; GT only annotates supports."""
import json,struct,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from surface_v6_offline import cached_gt

def main():
    sample=Path('results/surface_refine_v5/test_samples/scene_000067');points=read_binary_xyz_ply(sample/'points.ply').astype(float);gt=cached_gt(sample);rows=[]
    for seed in (1337,2027,7331):
        folder=Path(f'results/surface_refine_v7/focus_r2/seed_{seed}/d2_exclusive/scene_000067');prefix=folder/'out_stage_surface_merged'
        if not (folder/'run.json').exists():continue
        models=json.loads(Path(str(prefix)+'.json').read_text());selected=[]
        with Path(str(prefix)+'.supports.bin').open('rb') as stream:
            for m in models:
                n=struct.unpack('<Q',stream.read(8))[0];support=np.frombuffer(stream.read(n*4),dtype=np.int32)
                if m['type']=='sphere' and np.count_nonzero(gt[support]==1)>.05*np.count_nonzero(gt==1):selected.append((m,support.copy()))
        for j,(a,sa) in enumerate(selected):
            for b,sb in selected[j+1:]:
                ca,cb=np.asarray(a['coefficients']),np.asarray(b['coefficients']);common=np.intersect1d(sa,sb);domains=[]
                for support in (sa,sb):
                    s=support[::max(1,len(support)//4096)];qa=points[s]-ca[:3];qb=points[s]-cb[:3];la=np.linalg.norm(qa,axis=1);lb=np.linalg.norm(qb,axis=1)
                    signed=abs((la-ca[3])-(lb-cb[3]));normal=1-abs(np.sum(qa*qb,axis=1)/(la*lb))
                    domains.append(dict(points=len(support),gt1_fraction=float(np.mean(gt[support]==1)),prediction_difference_p95=float(np.quantile(signed,.95)),normal_angle_p95=float(np.quantile(np.arccos(np.clip(1-normal,0,1)),.95)),cross_residual_p95=float(np.quantile(np.maximum(abs(la-ca[3]),abs(lb-cb[3])),.95))))
                rows.append(dict(seed=seed,a=a['id'],b=b['id'],overlap=len(common),overlap_min_fraction=len(common)/min(len(sa),len(sb)),center_difference=float(np.linalg.norm(ca[:3]-cb[:3])),radius_difference=float(abs(ca[3]-cb[3])),prediction_noise=.1*min(a['fit_threshold'],b['fit_threshold']),legal_gate=min(a['fit_threshold'],b['fit_threshold']),domains=domains))
    Path('results/surface_refine_v7/equivalence_attribution.json').write_text(json.dumps(rows,indent=2));print(json.dumps(rows,indent=2))
if __name__=='__main__':main()
