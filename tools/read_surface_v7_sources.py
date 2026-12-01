"""Cache primary implementation evidence; no third-party source is vendored."""
import hashlib,json,urllib.request
from pathlib import Path
def main():
    out=Path('results/surface_refine_v7/references');out.mkdir(parents=True,exist_ok=True);rows=[]
    repositories={'CGAL/cgal':('main',['Jet_fitting_3/include/CGAL/Monge_via_jet_fitting.h','Shape_detection/include/CGAL/Shape_detection/Efficient_RANSAC/Cylinder.h']),
                  'PointCloudLibrary/pcl':('master',['features/include/pcl/features/impl/don.hpp','sample_consensus/include/pcl/sample_consensus/impl/sac_model_cylinder.hpp','LICENSE.txt'])}
    for repo,(branch,files) in repositories.items():
        try:
            with urllib.request.urlopen('https://api.github.com/repos/'+repo+'/commits/'+branch,timeout=20) as r:commit=json.load(r)['sha']
        except Exception as e:
            rows.append(dict(repository=repo,error=str(e)));continue
        for file in files:
            url='https://raw.githubusercontent.com/'+repo+'/'+commit+'/'+file
            try:
                with urllib.request.urlopen(url,timeout=20) as r:data=r.read()
                target=out/(repo.replace('/','_')+'_'+Path(file).name);target.write_bytes(data)
                rows.append(dict(repository=repo,commit=commit,path=file,url=url,sha256=hashlib.sha256(data).hexdigest()));print(file,len(data),flush=True)
            except Exception as e:rows.append(dict(url=url,error=str(e)))
    (out/'manifest.json').write_text(json.dumps(rows,indent=2))
if __name__=='__main__':main()
