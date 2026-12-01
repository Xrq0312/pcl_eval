"""Input-only parameter confidence for every output model; does not read GT or faces."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from abc_dataset_builder.io import read_binary_xyz_ply
from uncertainty_surface_v7 import confidence
def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();rows=[]
    for file in sorted(a.root.glob('seed_*/*/scene_*/run.json')):
        folder=file.parent;run=json.loads(file.read_text());sample=Path(run['fingerprint']['command'][2]).parent;points=read_binary_xyz_ply(sample/'points.ply')
        labels=np.load(folder/'labels.npz')['labels'];meta=json.loads((folder/'out_primitives.json').read_text());case=[]
        for m in meta['models']:
            ids=np.flatnonzero(labels==m['id']);sampled=ids[::max(1,(len(ids)+4095)//4096)]
            evidence=confidence(points[sampled],np.asarray(m['coefficients']),m['type'],meta['config']['distance'])
            evidence['parameter_order']={'plane':['scaled_normal_u','scaled_normal_v','offset'],'sphere':['center_x','center_y','center_z','radius'],'cylinder':['axis_u','axis_v','scaled_tilt_u','scaled_tilt_v','radius']}[m['type']]
            row=dict(sample=folder.name,seed=folder.parents[1].name,method=folder.parent.name,model=m['id'],type=m['type'],support=len(ids),evidence=evidence);rows.append(row);case.append(row)
        (folder/'out_parameter_confidence.json').write_text(json.dumps(dict(scope='Input-only local linearized confidence; null weak-direction intervals are unbounded, not zero variance. No GT read, no label deletion.',models=case),indent=2))
    a.output.write_text(json.dumps(rows,indent=2));print('Input-only confidence records',len(rows))
if __name__=='__main__':main()
