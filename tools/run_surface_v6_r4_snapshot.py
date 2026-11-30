"""Resume prototype experiments from the archived source/executable version.
This dispatcher changes no detector, evaluation, parameters or fingerprints.
"""
import importlib.util,json,sys
from pathlib import Path
from hashlib import sha256
ROOT=Path(__file__).resolve().parents[1];snap=ROOT/'results/surface_refine_v6/frozen/r4'
sys.path.insert(0,str(ROOT/'tools'))
manifest=json.loads((snap/'manifest.json').read_text())
for name,expected in manifest.items():
 if sha256((snap/name).read_bytes()).hexdigest()!=expected:raise ValueError('snapshot changed: '+name)
for name in ['build-native/Release/native_surface_refine_v6_r4.exe','tools/evaluate_large_surfaces.py','tools/evaluate.py','configs/surface_refine_v6_r4_experiments.json']:
 if sha256((ROOT/name).read_bytes()).hexdigest()!=manifest[str(Path(name))]:raise ValueError('runtime dependency changed: '+name)
spec=importlib.util.spec_from_file_location('surface_v6_prototype_runner',snap/'tools/run_surface_v6_r4.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
module.ROOT=ROOT;module.BASE=ROOT/'results/surface_refine_v6';module.sources=lambda:manifest
if __name__=='__main__':module.main()

