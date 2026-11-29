"""Byte-exact validation of storage changes and the recommended profile alias."""
import argparse
from concurrent.futures import ThreadPoolExecutor,as_completed
import json
from pathlib import Path
import subprocess
from run_surface_refine_ablation import sha


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe',type=Path,default=Path('build-native/Release/native_surface_refine_v4.exe'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/final_verification'))
    parser.add_argument('--workers',type=int,default=3)
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    executable=args.exe.resolve();version=sha(executable)
    samples=root/'results/abc_geometry_v3_algorithm/validation_samples'
    ids=sorted(p.name for p in samples.iterdir() if p.is_dir() and (p/'gt_labels.csv').exists())
    jobs=[('baseline',1337,name) for name in ids]+[('recommended',seed,name) for seed in [1337,2027,7331] for name in ids]
    def run(job):
        mode,seed,name=job;sample=samples/name;metadata=json.loads((sample/'metadata.json').read_text())
        folder=args.output/f'seed_{seed}'/mode/name;folder.mkdir(parents=True,exist_ok=True)
        command=[str(executable),'--input',str(sample/'points.ply'),'--pixel-map',str(sample/'pixel_map.txt'),
                 '--output-prefix',str((folder/'out').resolve()),'--stage','surface_refine',
                 '--repair-invalid-normals','--distance',str(.005*metadata['bbox_diagonal']),'--min-points','1000',
                 '--seed',str(seed),'--threads','4','--surface-experiment','compact_memory' if mode=='baseline' else 'recommended']
        fingerprint={'exe_sha256':version,'command':command,'input':sha(sample/'points.ply'),'pixels':sha(sample/'pixel_map.txt')}
        marker=folder/'verified.json'
        if marker.exists() and json.loads(marker.read_text())['fingerprint']==fingerprint:return json.loads(marker.read_text())
        with (folder/'fit.log').open('w') as log:subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
        reference=(root/'results/v3_surface_lab/validation/native_common/surface_refine'/name if mode=='baseline' else
                   root/'results/surface_refine_v4/interactions'/f'seed_{seed}'/'guard_prior_connected'/name)
        matches={filename:sha(folder/filename)==sha(reference/filename) for filename in ['out_labels.csv','out_models.csv']}
        if not all(matches.values()):raise ValueError(str(job)+' differs: '+str(matches))
        meta=json.loads((folder/'out_primitives.json').read_text());counts=meta['diagnostics']['proposal_counts']
        if counts['memory:retained_candidate_index_bytes']!=0:raise ValueError('Candidate support descriptors retain arrays')
        result={'fingerprint':fingerprint,'mode':mode,'seed':seed,'sample':name,'identical':True,
                'logical_candidate_support_points':counts['memory:logical_candidate_support_points'],
                'retained_candidate_index_bytes':counts['memory:retained_candidate_index_bytes'],
                'selected_support_capacity_bytes':counts['memory:selected_support_capacity_bytes']}
        marker.write_text(json.dumps(result,indent=2));return result
    records=[]
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        futures={executor.submit(run,job):job for job in jobs}
        for future in as_completed(futures):
            result=future.result();records.append(result)
            print(result['mode'],result['seed'],result['sample'],'byte-identical',flush=True)
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'verification.json').write_text(json.dumps(records,indent=2))
    print('VERIFIED '+str(len(records))+' cases; no candidate index arrays retained before model selection')


if __name__=='__main__':main()
