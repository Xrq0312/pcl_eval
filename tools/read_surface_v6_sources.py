"""Cache primary trust-region / periodic-support implementations and license evidence."""
import hashlib,json,subprocess,urllib.request
from pathlib import Path

def main():
    out=Path('results/surface_refine_v6/references');out.mkdir(parents=True,exist_ok=True);records=[]
    repos={'ceres-solver/ceres-solver':['LICENSE','docs/source/nnls_solving.rst','internal/ceres/trust_region_minimizer.cc'],
        'CGAL/cgal':['Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Cylinder.h','Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Shape_base.h'],
        'PointCloudLibrary/pcl':['LICENSE.txt','sample_consensus/src/sac_model_cylinder.cpp']}
    for repo,files in repos.items():
        branch='main' if repo=='CGAL/cgal' else 'master'
        sha=subprocess.check_output(['git','ls-remote','https://github.com/'+repo+'.git','refs/heads/'+branch],text=True).split()[0]
        for name in files:
            url='https://raw.githubusercontent.com/'+repo+'/'+sha+'/'+name
            target=out/(repo.replace('/','_')+'_'+Path(name).name)
            try:
                with urllib.request.urlopen(url,timeout=60) as r:data=r.read()
                target.write_bytes(data)
                records.append({'repository':repo,'commit':sha,'path':name,'url':url,'sha256':hashlib.sha256(data).hexdigest()});print(repo,name,len(data),flush=True)
            except Exception as e:print('Unavailable',url,str(e),flush=True)
    (out/'source_manifest.json').write_text(json.dumps(records,indent=2))
if __name__=='__main__':main()
