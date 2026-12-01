"""Use the existing evaluator unchanged for v7 synthetic segmentation fixtures."""
import json
from pathlib import Path
import numpy as np
from evaluate_large_surfaces import analyze_labels
def main():
    root=Path('results/surface_refine_v7');data=json.loads((root/'synthetic_segments.json').read_text());faces=[]
    for r in data:
        gt=np.asarray(r['truth']);labels=np.asarray(r['labels']);gt_types=dict(enumerate(r['types']));pred_types={j:m['type'] for j,m in enumerate(r['models'])}
        rows=analyze_labels(gt,labels,gt_types,pred_types,100,.95,.95)
        for face in rows:face.update(seed=r['seed'],scenario=r['scenario'],method=r['policy'])
        faces.extend(rows)
    summary=[]
    for method in sorted({r['method'] for r in faces}):
        rows=[r for r in faces if r['method']==method];summary.append(dict(method=method,faces=len(rows),complete=sum(r['complete'] for r in rows),correct_type=sum(r['correct_type'] for r in rows),worst_coverage=min(r['coverage'] for r in rows),worst_purity=min(r['purity'] for r in rows)))
    (root/'synthetic_summary.json').write_text(json.dumps(dict(summary=summary,faces=faces,scenarios=['coaxial different radii and separated supports','adjacent noncoaxial cylinders','tangent cylinder-plane','cylinder and sphere','radial pollution','missing angular band','short arc','nonuniform angular sampling','chordal mesh']),indent=2));print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
