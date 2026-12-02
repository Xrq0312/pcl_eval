"""Recover only byte-matching frozen inputs; never substitute regenerated candidates."""
import hashlib,json,os,shutil,sys
from pathlib import Path
from adapt_abc_geometry import convert_render
from run_surface_v8_final import cases
BASE=Path('results/correctness_regression')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    jobs=list(cases('all',[1337,2027,7331],None));records=[];missing={};expected={}
    for c in jobs:
        f=Path(f"results/surface_refine_v8/r1_regression/seed_{c['seed']}/lm/{c['name']}/run.json")
        r=json.loads(f.read_text());expected[c['name'],c['seed']]=r['fingerprint']
    samples={c['name']:c for c in jobs}
    for name,c in samples.items():
        sample=c['sample'];render=Path('data/abc_geometry_v3/scenes')/name/'renders/1024x1024';needed=['points.ply','pixel_map.txt','gt_labels.csv','gt_primitives.json','metadata.json']
        if not all((sample/f).exists() for f in needed):convert_render(render,sample)
        fp=expected[name,1337];assert sha(sample/'points.ply')==fp['input'],name;assert sha(sample/'pixel_map.txt')==fp['pixels'],name
        records.append(dict(sample=name,path=str(sample),points_sha256=sha(sample/'points.ply'),pixel_sha256=sha(sample/'pixel_map.txt'),gt_sha256=sha(sample/'gt_labels.csv'),primitives_sha256=sha(sample/'gt_primitives.json'),restored_byte_matching_input=True))
        print('Restored frozen sample',name,flush=True)
    # Search retained outputs for EXACT full-file hashes before declaring a
    # candidate missing. Prediction descriptors alone are not the old file.
    for c in jobs:
        file=c['reference']/'out_primitives.json';h=expected[c['name'],c['seed']]['candidates']
        if file.exists():assert sha(file)==h,(file,h)
        else:missing.setdefault(h,[]).append(str(file))
    found={}
    for root,dirs,files in os.walk('results'):
        if 'out_primitives.json' not in files:continue
        p=Path(root)/'out_primitives.json';h=sha(p)
        if h in missing:found[h]=str(p)
    restored=[]
    for h,source in found.items():
        for name in missing[h]:
            p=Path(name);p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,p);assert sha(p)==h;restored.append(dict(target=name,source=source,sha256=h))
    unresolved=[dict(sha256=h,paths=paths) for h,paths in missing.items() if h not in found]
    report=dict(samples=records,candidate_files_restored=restored,missing_exact_candidate_files=unresolved,rule='No new rendering and no candidate regeneration; source renders re-adapted, inputs/pixel maps hash checked against old per-run fingerprints.')
    (BASE/'input_recovery.json').write_text(json.dumps(report,indent=2));print('Samples restored',len(records),'candidate files restored',len(restored),'unresolved',sum(len(r['paths']) for r in unresolved),flush=True)
if __name__=='__main__':main()
