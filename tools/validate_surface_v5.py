"""Input-only support/domain/RMSE validation on compact v5 predictions."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from evaluate import pred_surface_distances

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--predictions',type=Path,required=True)
    p.add_argument('--samples',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    report=[];clouds={}
    for f in sorted(a.predictions.glob('seed_*/*/scene_*/out_primitives.json')):
        name=f.parent.name
        if name not in clouds:clouds[name]=read_binary_xyz_ply(a.samples/name/'points.ply').astype(np.float64)
        points=clouds[name];labels=np.load(f.with_name('labels.npz'))['labels'];meta=json.loads(f.read_text())
        invalid=domain=count_error=0;maximum_rmse_error=0.
        for m,model in enumerate(meta['models']):
            support=points[labels==m];count_error+=len(support)!=model['points']
            if not len(support):continue
            distances=pred_surface_distances(support,model['type'],model['coefficients'])
            invalid+=int(np.count_nonzero(~np.isfinite(distances)|(distances>model['fit_threshold']+1e-11)))
            maximum_rmse_error=max(maximum_rmse_error,abs(float(np.sqrt(np.mean(distances**2)))-model['rmse']))
            if meta['config'].get('v5',{}).get('protect_surface_models') and 'local_scope_center' in model:
                domain+=int(np.count_nonzero(np.linalg.norm(support-np.asarray(model['local_scope_center']),axis=1)>model['local_scope_radius']+1e-11))
        row={'case':str(f.parent.relative_to(a.predictions)),'illegal_support':invalid,'illegal_domain':domain,'count_errors':count_error,'rmse_error':maximum_rmse_error}
        report.append(row)
        if invalid or domain or count_error or maximum_rmse_error>1e-9:raise ValueError(str(row))
    if not report:raise ValueError('No compact predictions')
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2));print('Validated',len(report),'cases; geometric support, finite domains, counts and RMSE agree.')
if __name__=='__main__':main()
