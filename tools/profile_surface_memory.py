"""Measure actual graph/support allocation on a 10M point organized fixture."""
import argparse
import json
from pathlib import Path
import subprocess
import time

import psutil


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--points',type=int,default=10000000)
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/memory.json'))
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    executable=root/'build-native/Release/surface_invariant_tests.exe'
    records=[]
    for name,mode in [('streamed','--memory-grid'),('edge_arrays','--memory-grid-legacy')]:
        process=subprocess.Popen([str(executable),mode,str(args.points)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        observed=psutil.Process(process.pid);peak_working=peak_private=0
        while process.poll() is None:
            try:
                info=observed.memory_info();peak_working=max(peak_working,info.rss,getattr(info,'peak_wset',0));peak_private=max(peak_private,getattr(info,'private',0))
            except psutil.NoSuchProcess:pass
            time.sleep(.05)
        stdout,stderr=process.communicate()
        if process.returncode:raise RuntimeError(stderr)
        record={'mode':name,'peak_working_bytes':peak_working,'peak_private_observed_bytes':peak_private,
                'allocations':dict(piece.split('=') for piece in stdout.strip().split())}
        records.append(record);print(json.dumps(record),flush=True)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps({'scope':'Graph plus sparse candidate/support descriptors; not a full 10M-point RANSAC pipeline benchmark.',
        'points':args.points,'measurements':records},indent=2),encoding='utf-8')


if __name__=='__main__':main()
