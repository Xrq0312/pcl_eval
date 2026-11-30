"""GT-only offline reporting helpers. Never imported by a detector runner."""
import csv,json,os
from pathlib import Path
import numpy as np
from run_surface_refine_ablation import sha
ROOT=Path(__file__).resolve().parents[1]
def cached_gt(sample):
 sample=Path(sample);signature=sha(sample/'gt_labels.csv');folder=ROOT/'results/surface_refine_v6/reporting_cache';folder.mkdir(parents=True,exist_ok=True);file=folder/(sample.name+'_'+signature+'.npz')
 if not file.exists():
  metadata=json.loads((sample/'metadata.json').read_text());values=[]
  with (sample/'gt_labels.csv').open(newline='') as stream:
   reader=csv.reader(stream);next(reader)
   for i,row in enumerate(reader):
    if int(row[0])!=i:raise ValueError('Reporting requires verified point order')
    values.append(int(row[1]))
  if len(values)!=metadata['num_points']:raise ValueError('GT count differs')
  temporary=file.with_name(file.stem+f'.{os.getpid()}.npz');np.savez_compressed(temporary,labels=np.asarray(values,dtype=np.int32));os.replace(temporary,file)
 with np.load(file) as data:return data['labels'].copy()

def same_analytic(a,b,tolerance=1e-8):
 if a['type']!=b['type']:return False
 kind=a['type']
 if kind=='plane':
  u=np.asarray(a['normal']);v=np.asarray(b['normal']);return abs(abs(u@v)-1)<1e-10 and abs(u@(np.asarray(a['point'])-b['point']))<tolerance
 if kind=='sphere':return np.linalg.norm(np.asarray(a['center'])-b['center'])<tolerance and abs(a['radius']-b['radius'])<tolerance
 if kind=='cylinder':
  u=np.asarray(a['axis_direction']);v=np.asarray(b['axis_direction']);return abs(abs(u@v)-1)<1e-10 and np.linalg.norm(np.cross(np.asarray(a['axis_point'])-b['axis_point'],u))<tolerance and abs(a['radius']-b['radius'])<tolerance
 return False

def signed_gt_distance(points,g):
 if g['type']=='plane':return (points-np.asarray(g['point']))@np.asarray(g['normal'])
 if g['type']=='sphere':return np.linalg.norm(points-g['center'],axis=1)-g['radius']
 q=points-g['axis_point'];u=np.asarray(g['axis_direction']);return np.linalg.norm(q-np.outer(q@u,u),axis=1)-g['radius']
