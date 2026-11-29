"""Check actual predicted support against model thresholds, independent of GT."""
import argparse
import csv
import json
from pathlib import Path
import numpy as np
from evaluate import pred_surface_distances


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report=[]
    for path in sorted(args.predictions.glob('scene_*/out_primitives.json')):
        meta=json.loads(path.read_text());labels=path.with_name('out_labels.csv')
        observations=np.loadtxt(labels,delimiter=',',skiprows=1,usecols=(1,2,3,9))
        points=observations[:,:3];pred=observations[:,3].astype(np.int32)
        invalid=0;max_excess=0.;count_mismatch=0;minimum_support=None
        for index,model in enumerate(meta['models']):
            support=points[pred==index];count_mismatch+=len(support)!=model['points']
            minimum_support=len(support) if minimum_support is None else min(minimum_support,len(support))
            if not len(support):continue
            distances=pred_surface_distances(support,model['type'],model['coefficients'])
            excess=distances-model['fit_threshold']
            invalid+=int(np.count_nonzero(~np.isfinite(distances) | (excess>1e-11)))
            max_excess=max(max_excess,float(excess.max()))
        row={'sample':path.parent.name,'illegal_support_points':invalid,'maximum_excess':max_excess,
             'support_count_mismatches':int(count_mismatch),'minimum_model_support':minimum_support,
             'configured_min_points':meta['config']['min_points']}
        report.append(row);print(json.dumps(row),flush=True)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2))


if __name__=='__main__':main()
