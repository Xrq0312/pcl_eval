"""Separate analytic aliases, observed support gaps and unknown CAD surfaces offline."""
import argparse
import csv
import json
from pathlib import Path
import sys
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from audit_surface_failures import same_surface

def contacts(sample,metadata,spacing,gt):
    points=read_binary_xyz_ply(sample/'points.ply').astype(float);w,h=metadata['resolution']
    with np.load(Path(metadata['source_render'])/'point_labels.npz') as labels:pixels=labels['pixel_index']
    grid=np.full(w*h,-1,dtype=np.int32);grid[pixels]=np.arange(len(gt),dtype=np.int32);grid=grid.reshape(h,w)
    edges=[];pitch=np.full(len(gt),np.inf)
    for dy,dx in [(0,1),(1,-1),(1,0),(1,1)]:
        a=grid[:h-dy,max(0,-dx):w-max(0,dx)].ravel();b=grid[dy:,max(0,dx):w-max(0,-dx)].ravel()
        valid=(a>=0)&(b>=0);a=a[valid];b=b[valid];d=np.linalg.norm(points[a]-points[b],axis=1);edges.append((a,b,d))
        good=d>1e-12;np.minimum.at(pitch,a[good],d[good]);np.minimum.at(pitch,b[good],d[good])
    pitch[~np.isfinite(pitch)]=spacing;maximum=int(gt.max())+1;counts=np.zeros(maximum*maximum,dtype=np.int64)
    for a,b,d in edges:
        legal=d<=4*np.maximum(np.maximum(pitch[a],pitch[b]),.5*spacing)
        x=np.minimum(gt[a[legal]],gt[b[legal]]);y=np.maximum(gt[a[legal]],gt[b[legal]])
        counts+=np.bincount(x.astype(np.int64)*maximum+y,minlength=len(counts))
    return counts.reshape(maximum,maximum)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path('results/surface_refine_v5/controlled'))
    p.add_argument('--samples',type=Path,default=Path('results/abc_geometry_v3_algorithm/validation_samples'))
    p.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/report/alias_attribution.json'));a=p.parse_args();cache={};rows=[]
    for file in sorted(a.root.glob('seed_*/*/scene_*/faces.json')):
        name=file.parent.name
        if name not in cache:
            sample=a.samples/name;metadata=json.loads((sample/'metadata.json').read_text())
            primitives={p['instance_id']:p for p in json.loads((sample/'gt_primitives.json').read_text())['primitives']}
            with (sample/'gt_labels.csv').open(newline='') as f:r=csv.reader(f);next(r);gt=np.fromiter((int(v[1]) for v in r),dtype=np.int32)
            meta=json.loads(file.with_name('out_primitives.json').read_text());contact=contacts(sample,metadata,meta['config']['spacing'],gt)
            cache[name]=(primitives,contact,1e-7*metadata['bbox_diagonal'])
        primitives,contact,tolerance=cache[name]
        for row in json.loads(file.read_text()):
            if row['gt_points']<50000 or row['complete']:continue
            target=primitives[row['gt']]
            for c in row.get('contaminants',[]):
                other=primitives.get(c['gt'],{'has_params':False});shared=False
                if not target.get('has_params') or not other.get('has_params'):classification='unknown_analytic_parameters'
                elif same_surface(target,other,tolerance):
                    shared=True;classification='same_analytic_observed_contact' if contact[min(row['gt'],c['gt']),max(row['gt'],c['gt'])]>0 else 'same_analytic_observed_support_gap'
                else:classification='different_analytic_parameters'
                rows.append({'case':str(file.parent.relative_to(a.root)),'gt':row['gt'],'contaminant':c['gt'],
                    'fraction':c['fraction'],'same_analytic_surface':shared,'classification':classification,
                    'observed_contact_edges':int(contact[min(row['gt'],c['gt']),max(row['gt'],c['gt'])])})
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps({'scope':'Offline attribution only. Contact does not prove every semantic CAD seam is observable; no evaluation exemptions.',
        'rows':rows},indent=2));print('Attributed',len(rows),'large-face contamination relations across',len(cache),'unchanged inputs.')
if __name__=='__main__':main()
