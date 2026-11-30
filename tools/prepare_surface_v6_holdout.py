"""Prepare new-CAD frozen accepted pools without reading labels or GT parameters."""
import argparse,csv,json,os,subprocess,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import numpy as np
from run_surface_refine_ablation import sha
ROOT=Path(__file__).resolve().parents[1]
def main():
 p=argparse.ArgumentParser();p.add_argument('--samples',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--workers',type=int,default=3);a=p.parse_args()
 exe=ROOT/'results/surface_refine_v5/frozen/native_v4.exe';version=sha(exe);a.output.mkdir(parents=True,exist_ok=True)
 plan={'exe':version,'seeds':[1337,2027,7331],'inputs':{s.name:sha(s/'points.ply') for s in sorted(a.samples.glob('scene_*')) if (s/'points.ply').exists()},'purpose':'input-only accepted-pool preparation; no GT opened'}
 (a.output/'input_plan.json').write_text(json.dumps(plan,indent=2))
 def run(job):
  sample,seed=job;out=a.output/f'seed_{seed}/v4'/sample.name;out.mkdir(parents=True,exist_ok=True);prefix=(out/'out').resolve();metadata=json.loads((sample/'metadata.json').read_text());marker=out/'input_run.json'
  command=[str(exe),'--input',str((sample/'points.ply').resolve()),'--pixel-map',str((sample/'pixel_map.txt').resolve()),'--output-prefix',str(prefix),'--stage','surface_refine','--repair-invalid-normals','--distance',str(.005*metadata['bbox_diagonal']),'--min-points','1000','--seed',str(seed),'--threads','4','--surface-experiment','recommended','--audit-candidates']
  fingerprint={'command':command,'exe':version,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt')}
  if marker.exists():
   if json.loads(marker.read_text())['fingerprint']!=fingerprint:raise ValueError('input changed')
   return seed,sample.name
  env=os.environ.copy();env['PATH']=str(ROOT/'build-native/Release')+os.pathsep+env.get('PATH','')
  with (out/'fit.log').open('w') as stream:subprocess.run(command,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=7200)
  csvfile=Path(str(prefix)+'_labels.csv')
  with csvfile.open(newline='') as stream:
   reader=csv.reader(stream);next(reader);labels=np.fromiter((int(r[-1]) for r in reader),dtype=np.int32,count=metadata['num_points'])
  np.savez_compressed(out/'labels.npz',labels=labels)
  marker.write_text(json.dumps({'fingerprint':fingerprint,'prediction_csv_sha256':sha(csvfile),'model_csv_sha256':sha(Path(str(prefix)+'_models.csv')),'accepted_sha256':sha(Path(str(prefix)+'_primitives.json'))},indent=2));csvfile.unlink();return seed,sample.name
 with ThreadPoolExecutor(max_workers=a.workers) as pool:
  for future in as_completed([pool.submit(run,(s,k)) for s in sorted(a.samples.glob('scene_*')) if (s/'points.ply').exists() for k in plan['seeds']]):print(*future.result(),flush=True)
if __name__=='__main__':main()
