"""Evaluation-only cache of the unchanged GT reader; detector commands are unchanged."""
import collections,hashlib,json,os,runpy,sys,threading
from pathlib import Path
_dll=os.add_dll_directory(str(Path(sys.executable).parent/'Library/bin')) if os.name=='nt' else None
script=sys.argv.pop(1);sys.path.insert(0,str(Path(script).resolve().parent))
import evaluate
_original=evaluate.load_gt;_cache=collections.OrderedDict();_lock=threading.Lock()
def cached_load_gt(sample):
    path=Path(sample).resolve();files=[path/'gt_labels.csv',path/'gt_primitives.json'];key=(str(path),tuple((f.stat().st_size,f.stat().st_mtime_ns) for f in files))
    with _lock:
        if key not in _cache:
            _cache[key]=_original(sample)
            while len(_cache)>8:_cache.popitem(last=False)
        _cache.move_to_end(key);return _cache[key]
evaluate.load_gt=cached_load_gt
if '--output' in sys.argv:
    output=Path(sys.argv[sys.argv.index('--output')+1]);output.mkdir(parents=True,exist_ok=True)
    evidence=dict(driver=__file__,sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),cache='At most eight immutable results from the original evaluate.load_gt, keyed by paths, sizes and modification times; no evaluator formulas changed.',command=sys.argv)
    (output/'runtime_driver.json').write_text(json.dumps(evidence,indent=2))
runpy.run_path(script,run_name='__main__')
