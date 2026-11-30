"""Pin and cache primary reference implementations for local inspection only."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import urllib.request
import subprocess
import sys

ROOT=Path('results/surface_refine_v5/references')
def fetch(url):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'pcl-eval-research'}),timeout=60) as r:return r.read()
def repository(repo):
    info=json.loads(fetch('https://api.github.com/repos/'+repo))
    commit=json.loads(fetch('https://api.github.com/repos/'+repo+'/commits/'+info['default_branch']))['sha']
    tree=json.loads(fetch('https://api.github.com/repos/'+repo+'/git/trees/'+commit+'?recursive=1'))['tree']
    base=ROOT/repo.replace('/','_');base.mkdir(parents=True,exist_ok=True)
    selected=[]
    for e in tree:
        p=e['path'];low=p.lower()
        if e['type']!='blob' or e.get('size',0)>600000:continue
        if any(s in low for s in ('license','copying','readme')) or (p.endswith(('.m','.h','.hpp','.cpp','.c')) and not any(s in low for s in ('3rd','third','eigen','opencv','gco','ceres','cminpack','levmar'))):
            selected.append(p)
    def download(p):
        content=fetch('https://raw.githubusercontent.com/'+repo+'/'+commit+'/'+p)
        target=base/p;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(content)
        return {'path':p,'sha256':hashlib.sha256(content).hexdigest()}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:files=list(pool.map(download,selected))
    result={'repository':repo,'commit':commit,'github_license':info.get('license'),'files':files,'all_paths':[e['path'] for e in tree]}
    (base/'source_manifest.json').write_text(json.dumps(result,indent=2))
    print(repo,commit,'files',len(files),'license',info.get('license'),flush=True)
    return result
def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    for repo in ['danini/multi-x','magrilu/multilink','yangyanli/globfit']:
        try:repository(repo)
        except Exception as e:
            print(repo,repr(e),'using git fallback',flush=True)
            base=ROOT/{'danini/multi-x':'multix_repo','magrilu/multilink':'multilink_repo','yangyanli/globfit':'globfit_repo'}[repo]
            if not base.exists():subprocess.run(['git','clone','--depth','1','https://github.com/'+repo+'.git',str(base)],check=True)
            commit=subprocess.check_output(['git','-C',str(base),'rev-parse','HEAD'],text=True).strip()
            paths=subprocess.check_output(['git','-C',str(base),'ls-files'],text=True).splitlines()
            entries=[{'path':p,'sha256':hashlib.sha256((base/p).read_bytes()).hexdigest()} for p in paths if (base/p).is_file()]
            (ROOT/(repo.replace('/','_')+'_manifest.json')).write_text(json.dumps({'repository':repo,'commit':commit,'files':entries},indent=2))
    for name,url in {'pcl_cylinder.hpp':'https://raw.githubusercontent.com/PointCloudLibrary/pcl/master/sample_consensus/include/pcl/sample_consensus/impl/sac_model_cylinder.hpp',
                     'pcl_cylinder.h':'https://raw.githubusercontent.com/PointCloudLibrary/pcl/master/sample_consensus/include/pcl/sample_consensus/sac_model_cylinder.h',
                     'pcl_LICENSE':'https://raw.githubusercontent.com/PointCloudLibrary/pcl/master/LICENSE.txt',
                     'multix.pdf':'https://openaccess.thecvf.com/content_ECCV_2018/papers/Daniel_Barath_Multi-Class_Model_Fitting_ECCV_2018_paper.pdf',
                     'multilink.pdf':'https://openaccess.thecvf.com/content/CVPR2021/papers/Magri_MultiLink_Multi-Class_Structure_Recovery_via_Agglomerative_Clustering_and_Model_Selection_CVPR_2021_paper.pdf',
                     'tlinkage.pdf':'https://openaccess.thecvf.com/content_cvpr_2014/papers/Magri_T-Linkage_A_Continuous_2014_CVPR_paper.pdf',
                     'pearl.pdf':'https://www.hossamisack.com/pdfs/pearl_ijcv12.pdf',
                     'globfit.pdf':'https://www.cs.tau.ac.il/~dcor/articles/2011/GlobFit.pdf'}.items():
        try:
            if not (ROOT/name).exists():(ROOT/name).write_bytes(fetch(url))
            print(name,'cached',flush=True)
        except Exception as e:print(name,repr(e),flush=True)
    try:
        import fitz
        for p in ROOT.glob('*.pdf'):
            d=fitz.open(p);p.with_suffix('.txt').write_text('\n'.join(page.get_text() for page in d),encoding='utf-8')
    except ImportError:
        sys.path.insert(0,str(ROOT.parent/'pydeps'))
        from pypdf import PdfReader
        for p in ROOT.glob('*.pdf'):p.with_suffix('.txt').write_text('\n'.join(page.extract_text() for page in PdfReader(p).pages),encoding='utf-8')
if __name__=='__main__':main()
