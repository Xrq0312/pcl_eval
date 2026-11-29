"""Visualize the unchanged v3 inputs and independently evaluated v4 profiles."""
import argparse
import colorsys
import csv
import json
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment
from evaluate import iou_matrix


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('results/surface_refine_v4'))
    parser.add_argument('--output',type=Path,default=Path('results/surface_refine_v4/final_report/cases.png'))
    args=parser.parse_args();root=Path(__file__).resolve().parents[1]
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    scenes=['scene_000065','scene_000071','scene_000090']
    columns=[('GT large faces',None),('Original surface_refine',args.root/'experiments_r1/seed_1337/baseline'),
             ('Finite safety + connectivity',args.root/'safe_experiments/seed_1337/safe_connectivity'),
             ('Joint interaction + connectivity',args.root/'interactions/seed_1337/guard_prior_connected')]
    fig,axes=plt.subplots(3,4,figsize=(14,10));gray=np.array([.57,.59,.62])
    for row,scene in enumerate(scenes):
        sample=root/'results/abc_geometry_v3_algorithm/validation_samples'/scene
        metadata=json.loads((sample/'metadata.json').read_text());w,h=metadata['resolution']
        with np.load(Path(metadata['source_render'])/'point_labels.npz') as data:gt=data['instance_id'];pixels=data['pixel_index']
        gids,counts=np.unique(gt,return_counts=True);large=[int(g) for g,n in zip(gids,counts) if n>=50000]
        palette={g:colorsys.hsv_to_rgb((i*.61803398875)%1,.7,.90) for i,g in enumerate(large)}
        for col,(title,folder) in enumerate(columns):
            rgb=np.tile(gray,(len(gt),1))
            if folder is None:
                for g in large:rgb[gt==g]=palette[g]
            else:
                with (folder/scene/'out_labels.csv').open(newline='') as stream:
                    reader=csv.reader(stream);next(reader);pred=np.fromiter((int(r[-1]) for r in reader),dtype=np.int32,count=len(gt))
                g,p,ious,_,_=iou_matrix(gt,pred,include_masks=False);gi,pi=linear_sum_assignment(-ious)
                matching={p[j]:g[i] for i,j in zip(gi,pi) if ious[i,j]>0}
                rgb[pred<0]=[.08,.10,.13]
                for pid in p:
                    mask=pred==pid;values,numbers=np.unique(gt[mask],return_counts=True);dominant=int(values[numbers.argmax()])
                    if dominant in large:rgb[mask]=palette[dominant] if matching.get(pid)==dominant else [.95,.15,.65]
            image=np.ones((w*h,3));image[pixels]=rgb
            ax=axes[row,col];ax.imshow(image.reshape(h,w,3));ax.axis('off')
            if row==0:ax.set_title(title,fontsize=10)
            if col==0:ax.text(-.02,.5,scene,rotation=90,va='center',ha='right',transform=ax.transAxes)
        print('Rendered '+scene,flush=True)
    fig.suptitle('v3 fixed regression inputs | gray: smaller faces; dark: unassigned; magenta: competing predictions\nInspect scene 65: more complete faces overall does not remove its remaining cylinder failures.',fontsize=11)
    fig.tight_layout(rect=(.01,0,1,.94));args.output.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(args.output,dpi=160);plt.close(fig)


if __name__=='__main__':main()
