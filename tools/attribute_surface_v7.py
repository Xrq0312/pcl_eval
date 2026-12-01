"""Offline point-change geometry for C5 and independent D1 variants."""
import argparse,json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from abc_dataset_builder.io import read_binary_xyz_ply
from surface_v6_offline import cached_gt

def quantiles(x):
    return dict(zip(('p10','p50','p90','p99'),map(float,np.quantile(x,[.1,.5,.9,.99])))) if len(x) else None

def local_geometry(indices,points,image,inverse,spacing):
    instability=[];planarity=[];pitch=[];count=0
    for i in indices[::max(1,(len(indices)+127)//128)]:
        pixel=int(inverse[i]);y,x=divmod(pixel,image.shape[1]);normals=[];ratios=[]
        for radius in (1,3):
            ids=image[max(0,y-radius):y+radius+1,max(0,x-radius):x+radius+1].ravel();ids=ids[ids>=0];q=points[ids]-points[i];q=q[np.linalg.norm(q,axis=1)<=4*spacing*radius]
            if len(q)<6:break
            values,vectors=np.linalg.eigh(np.cov(q.T));normals.append(vectors[:,0]);ratios.append(float(max(0,values[0])/max(1e-30,values[1])))
            if radius==1:
                distance=np.linalg.norm(q,axis=1);distance=distance[distance>0]
                if len(distance):pitch.append(float(distance.min()))
        if len(normals)==2:
            count+=1;instability.append(float(np.arccos(np.clip(abs(normals[0]@normals[1]),0,1))));planarity.append(max(ratios))
    return dict(sampled=min(128,len(indices)),valid=count,normal_scale_angle=quantiles(instability),small_large_worst_planarity_ratio=quantiles(planarity),nearest_pixel_pitch=quantiles(pitch))

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();rows=[]
    for name,base in [('scene_000045','results/surface_refine_v5/test_samples'),('scene_000065','results/abc_geometry_v3_algorithm/validation_samples')]:
        sample=Path(base)/name;points=read_binary_xyz_ply(sample/'points.ply').astype(float);gt=cached_gt(sample)
        with (sample/'pixel_map.txt').open() as stream:
            w,h=map(int,stream.readline().split());image=np.loadtxt(stream,dtype=np.int32).reshape(h,w)
        flat=image.ravel();valid=np.flatnonzero(flat>=0);inverse=np.full(len(points),-1,dtype=np.int32);inverse[flat[valid]]=valid
        for seed in (1337,2027,7331):
            prefix=Path(f'results/surface_refine_v6/frontend/seed_{seed}/{name}')
            normals=np.fromfile(str(prefix)+'.normals.bin',dtype=np.float64).reshape(-1,3)
            spacing=json.loads(Path(str(prefix)+'.json').read_text())['spacing']
            folder=a.root/f'seed_{seed}/lm'/name
            if not (folder/'run.json').exists():continue
            old=np.load(folder/'labels.npz')['labels'];models=json.loads((folder/'out_primitives.json').read_text())['models']
            for method in ('c5','d1_normals','d1_sampling','d1_reliability','d1_fusion','d1_local'):
                after=a.root/f'seed_{seed}/{method}'/name
                if not (after/'run.json').exists():continue
                new=np.load(after/'labels.npz')['labels'];newmodels=json.loads((after/'out_primitives.json').read_text())['models']
                owners={}
                for v in newmodels:
                    gs,ns=np.unique(gt[new==v['id']],return_counts=True)
                    if len(gs):owners[v['id']]=int(gs[np.argmax(ns)])
                destination=np.full(len(new),-999,dtype=np.int32)
                for label,g in owners.items():destination[new==label]=g
                for m in models:
                    if m['type']!='cylinder':continue
                    indices=np.flatnonzero(old==m['id']);values,counts=np.unique(gt[indices],return_counts=True);dominant=int(values[np.argmax(counts)])
                    recipient=next((v['id'] for v in newmodels if v['audit_id']==m['audit_id']),-999)
                    c=np.asarray(m['coefficients']);q=points[indices]-c[:3];z=q@c[3:6];radial=q-np.outer(z,c[3:6]);length=np.linalg.norm(radial,axis=1);unit=radial/np.maximum(1e-15,length[:,None]);tangent=np.cross(c[3:6],unit)
                    features={'radial_residual_over_gate':abs(length-c[6])/m['fit_threshold'],'axial_normal':abs(normals[indices]@c[3:6]),'tangent_normal':abs(np.sum(normals[indices]*tangent,axis=1)),'radial_angle':np.arccos(np.clip(abs(np.sum(normals[indices]*unit,axis=1)),0,1)),'axial_edge_distance':np.minimum(z-z.min(),z.max()-z)}
                    correct=gt[indices]==dominant;changed=new[indices]!=recipient
                    for state,mask in [('retained_correct',(~changed)&correct),('removed_correct',changed&correct),('lost_correct',changed&correct&(destination[indices]!=dominant)),('same_face_transfer',changed&correct&(destination[indices]==dominant)),('removed_pollution',changed&(~correct))]:
                        sources,ns=np.unique(gt[indices][mask],return_counts=True)
                        row=dict(sample=name,seed=seed,method=method,audit_id=m['audit_id'],dominant_gt_offline=dominant,state=state,points=int(mask.sum()),outliers=int(np.count_nonzero(mask&(new[indices]<0))),features={k:quantiles(v[mask]) for k,v in features.items()},sources=dict(zip(map(str,sources),map(int,ns))))
                        if method=='c5' and state=='lost_correct' and mask.sum()>100:row['multiscale_subset_features']=local_geometry(indices[mask],points,image,inverse,spacing)
                        rows.append(row)
    a.output.write_text(json.dumps(rows,indent=2));print('Attributed',len(rows),'cylinder change populations')
if __name__=='__main__':main()
