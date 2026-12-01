"""Compact evaluation-only GT cache. No GT is passed to detection subprocesses."""
import collections,hashlib,json,os,runpy,sys,threading
from pathlib import Path
_dll=os.add_dll_directory(str(Path(sys.executable).parent/'Library/bin')) if os.name=='nt' else None
script=sys.argv.pop(1);sys.path.insert(0,str(Path(script).resolve().parent))
import evaluate
from surface_v6_offline import cached_gt
_cache=collections.OrderedDict();_lock=threading.Lock()
def load_gt(sample):
    path=Path(sample).resolve();key=(str(path),tuple((p.stat().st_size,p.stat().st_mtime_ns) for p in [path/'gt_labels.csv',path/'gt_primitives.json']))
    with _lock:
        if key not in _cache:
            _cache[key]=(cached_gt(path),None,json.loads((path/'gt_primitives.json').read_text())['primitives'])
            while len(_cache)>8:_cache.popitem(last=False)
        _cache.move_to_end(key);return _cache[key]
# The runners consume labels and primitive definitions only; the unused list of
# per-point strings is omitted. cached_gt verifies source hash and point order.
evaluate.load_gt=load_gt
if '--output' in sys.argv:
    output=Path(sys.argv[sys.argv.index('--output')+1]);output.mkdir(parents=True,exist_ok=True)
    (output/'runtime_driver_v8.json').write_text(json.dumps(dict(command=sys.argv,driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),gt_cache='Original point order and GT source SHA checked by cached_gt; exact labels and primitive definitions; no metric formula changes.'),indent=2))
runpy.run_path(script,run_name='__main__')
