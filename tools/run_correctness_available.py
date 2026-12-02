"""Resume only byte-identical accepted files; record rather than hide omissions."""
import hashlib,inspect,json,sys
from pathlib import Path
import run_correctness_regression as runner
def main():
    original=runner.cases;available=[];missing=[]
    for c in original('all',[1337,2027,7331],None):
        f=c['reference']/'out_primitives.json';old=Path(f"results/surface_refine_v8/r1_regression/seed_{c['seed']}/lm/{c['name']}/run.json");expected=json.loads(old.read_text())['fingerprint']['candidates']
        record=dict(sample=c['name'],seed=c['seed'],candidate=str(f),expected_sha256=expected)
        if f.exists() and hashlib.sha256(f.read_bytes()).hexdigest()==expected:available.append(c)
        else:missing.append(record)
    Path('results/correctness_regression/available_A.json').write_text(json.dumps(dict(available=[dict(sample=c['name'],seed=c['seed']) for c in available],missing=missing),indent=2))
    # Resume the exact driver/commands/evaluator. This wrapper restricts job
    # submission only; preserve its hash and source for explicit provenance.
    runner.CASE_FILTER={(c['name'],c['seed']) for c in available}
    source=inspect.getsource(runner.main).replace('    for c in all_cases:\n','    for c in all_cases:\n        if (c["name"],c["seed"]) not in CASE_FILTER:continue\n')
    def equivalent_fp(a,b):
        def normalize(fp):
            fp=fp.copy();fp['driver']={str(Path(p).resolve()):h for p,h in fp['driver'].items()};return fp
        return normalize(a)==normalize(b)
    runner.equivalent_fp=equivalent_fp
    source=source.replace("assert old['fingerprint']==fp,folder","assert equivalent_fp(old['fingerprint'],fp),folder")
    Path('results/correctness_regression/available_A_driver.json').write_text(json.dumps(dict(wrapper_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),command=sys.argv,change='Skip missing/nonmatching accepted files before job submission; on resume normalize only evaluation-driver path spelling (runpy relative vs import absolute). All SHA values, native commands and evaluation code remain identical.'),indent=2))
    exec(compile(source,__file__,'exec'),runner.__dict__)
    runner.main()
if __name__=='__main__':main()
