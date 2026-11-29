"""Render GT/native/CGAL labels in the original v3 depth image topology."""
from __future__ import annotations
import argparse
import colorsys
import csv
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment
from evaluate import iou_matrix


def predictions(path):
    with path.open(newline='',encoding='utf-8') as stream:
        return np.fromiter((int(r['primitive_id']) for r in csv.DictReader(stream)),dtype=np.int32)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--experiment',type=Path,default=Path('results/v3_surface_lab/validation'))
    parser.add_argument('--output',type=Path,default=Path('results/v3_surface_lab/comparison/cases.png'))
    parser.add_argument('--scenes',default='scene_000040,scene_000033')
    args=parser.parse_args()
    root=Path(__file__).resolve().parents[1]
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    scenes=args.scenes.split(',')
    fig,axes=plt.subplots(len(scenes),4,figsize=(14,3.6*len(scenes)),squeeze=False)
    info=[]
    for row,scene in enumerate(scenes):
        sample=root/'results/abc_geometry_v3_algorithm/validation_samples'/scene
        metadata=json.loads((sample/'metadata.json').read_text())
        w,h=metadata['resolution']
        with np.load(Path(metadata['source_render'])/'point_labels.npz') as data:
            gt=data['instance_id'].astype(np.int32);pixels=data['pixel_index']
        gids,counts=np.unique(gt,return_counts=True)
        big={int(g) for g,n in zip(gids,counts) if n>=50000}
        palette={g:np.asarray(colorsys.hsv_to_rgb((rank*.61803398875)%1,.68,.90)) for rank,g in enumerate(sorted(big))}
        gray=np.asarray([.56,.58,.61]);unassigned=np.asarray([.10,.12,.16]);fragment=np.asarray([.95,.18,.65])
        paths=[None,
               root/'results/abc_geometry_v3_algorithm/native/joint_opt'/scene/'out_labels.csv',
               args.experiment/'native_common/surface_refine'/scene/'out_labels.csv',
               args.experiment/'cgal_tuned/cgal'/scene/'out_labels.csv']
        titles=['GT large faces','Previous native','Refined native','CGAL / train tuned']
        for col,(path,title) in enumerate(zip(paths,titles)):
            rgb=np.tile(gray,(len(gt),1))
            if path is None:
                for g in big:rgb[gt==g]=palette[g]
            else:
                pred=predictions(path)
                if len(pred)!=len(gt):raise ValueError('Point sequence length differs')
                allg,allp,ious,_,_=iou_matrix(gt,pred,include_masks=False)
                gi,pi=linear_sum_assignment(-ious)
                matched={int(allp[p]):int(allg[g]) for g,p in zip(gi,pi) if ious[g,p]>0}
                rgb[pred<0]=unassigned
                for pid in allp:
                    support=pred==pid
                    values,numbers=np.unique(gt[support],return_counts=True)
                    dominant=int(values[np.argmax(numbers)])
                    if dominant in big:
                        rgb[support]=palette[dominant] if matched.get(int(pid))==dominant else fragment
                records=[]
                for g in sorted(big):
                    owner=next((p for p,m in matched.items() if m==g),-1)
                    overlap=int(np.count_nonzero((gt==g)&(pred==owner))) if owner>=0 else 0
                    records.append({'gt':g,'prediction':owner,'coverage':overlap/int(np.count_nonzero(gt==g)),
                                    'purity':overlap/int(np.count_nonzero(pred==owner)) if owner>=0 else 0})
                info.append({'sample':scene,'method':title,'faces':records})
            image=np.ones((h*w,3));image[pixels]=rgb
            ax=axes[row,col];ax.imshow(image.reshape(h,w,3));ax.axis('off')
            ax.set_title(title if row==0 else '')
            if col==0:ax.text(-.02,.5,scene,rotation=90,va='center',ha='right',transform=ax.transAxes)
        print('Rendered '+scene,flush=True)
    fig.suptitle('v3 validation | same colors = matched large-face instances; magenta = competing predictions\nGray: smaller faces; dark: unassigned; same input points in each column',fontsize=11)
    fig.tight_layout(rect=(.015,0,1,.91))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(args.output,dpi=160);plt.close(fig)
    args.output.with_suffix('.json').write_text(json.dumps(info,indent=2),encoding='utf-8')


if __name__=='__main__':main()
