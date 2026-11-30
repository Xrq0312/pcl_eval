"""Scientific per-face coverage/purity plots; show all seeds, not just averages."""
import argparse
import json
from pathlib import Path
import numpy as np

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=Path('results/surface_refine_v5/controlled'))
    p.add_argument('--output',type=Path,default=Path('results/surface_refine_v5/report/focus.png'));a=p.parse_args()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    methods=['control','b1','b2_lm','b2_huber','b2_confidence','b3','b4','b5'];colors=plt.cm.tab10(np.arange(len(methods)))
    fig,axes=plt.subplots(1,2,figsize=(11,5.5))
    for ax,g in zip(axes,[46,48]):
        ax.fill_between([95,100],[95,95],[100,100],color='#d6efd6',zorder=0)
        ax.axvline(95,color='#888',ls='--',lw=.8);ax.axhline(95,color='#888',ls='--',lw=.8)
        for k,method in enumerate(methods):
            for seed,marker in zip([1337,2027,7331],['o','s','^']):
                file=a.root/f'seed_{seed}'/method/'scene_000065/faces.json'
                if not file.exists():continue
                row=next(r for r in json.loads(file.read_text()) if r['gt']==g)
                ax.scatter(row['coverage']*100,row['purity']*100,s=52,marker=marker,color=colors[k],edgecolors='white',linewidths=.5)
        ax.set(xlim=(-2,102),ylim=(-2,102),xlabel='Coverage (%)',ylabel='Purity (%)',title=f'scene_000065 / GT{g}')
        ax.grid(alpha=.2)
    handles=[plt.Line2D([],[],color=colors[k],marker='o',ls='',label=method) for k,method in enumerate(methods)]
    fig.legend(handles=handles,loc='lower center',ncol=4,frameon=False)
    fig.suptitle('Frozen accepted candidates | circle: 1337; square: 2027; triangle: 7331\nComplete requires correct type and both coverage and purity >=95%')
    fig.tight_layout(rect=(0,.13,1,.91));a.output.parent.mkdir(parents=True,exist_ok=True);fig.savefig(a.output,dpi=160);plt.close(fig)
if __name__=='__main__':main()
