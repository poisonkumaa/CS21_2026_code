"""2つの10万評価追試を同じ軸で表示し、世代交代型の選抜手順を描く。"""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from common import read_json
from report_records import dated_report
if __package__:
    from .plots import plt, STYLE
else:
    from plots import plt, STYLE


def problem_fig(stage):
    data = ROOT/'results/research_records/2026-11-24'
    labels, diffs, entropy, y, colors = [], [], [], [], []
    names = ('friday_generational','friday_new_instances')
    palette = ('#15746f','#ab552e')
    for idx, name in enumerate(names):
        by_problem = read_json(data/name/'analysis.json')['by_problem']
        for problem, part in by_problem.items():
            labels.append(f"{part['difficulty']}   {problem}")
            diffs.append(part['pairs']['random4']['gap_pct']['difference'])
            entropy.append(part['pairs']['random4']['mean_h']['difference'])
            y.append(len(y) + idx)
            colors.append(palette[idx])
    fig, (left,right) = plt.subplots(1,2,sharey=True,figsize=(8.8,7.1),layout='constrained')
    for ax,values,title in ((left,diffs,'最終Gapの差（ポイント）'),(right,entropy,'集団Hの差')):
        ax.axvline(0,color='#63757d',lw=.9)
        ax.hlines(y,0,values,color=colors,alpha=.55,lw=1.4)
        ax.scatter(values,y,s=26,c=colors,zorder=2)
        ax.axhline(12,color='#b0bcba',lw=.8,linestyle='--')
        ax.grid(axis='x',alpha=.18)
        ax.set_title(title,pad=10)
    left.set_yticks(y,labels)
    left.invert_yaxis()
    left.set_xlabel('左ほどH選抜の解が良い')
    right.set_xlabel('右ほどH選抜の集団が多様')
    for label,color in zip(('既存12問・各10 seed','未使用8問・各5 seed'),palette):
        left.plot([],[],marker='o',label=label,linestyle='',color=color)
    fig.legend(loc='outside upper center',ncol=2,frameon=False)
    fig.savefig(stage/'problem_effects.png',dpi=180)
    plt.close(fig)


def flow(stage):
    import matplotlib.patches as patches
    fig,ax=plt.subplots(figsize=(9.6,3.7),layout='constrained')
    ax.set(xlim=(0,10),ylim=(0,4))
    ax.axis('off')
    def box(x,y,w,h,title,subtitle,emphasis=False):
        face='#e4f1ee' if emphasis else '#f3f6f6'
        edge='#30726e' if emphasis else '#85979b'
        ax.add_patch(patches.FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0.04,rounding_size=0.09',
                                            facecolor=face,edgecolor=edge,linewidth=1.15))
        ax.text(x+w/2,y+h*.66,title,ha='center',va='center',fontsize=12,fontweight='bold',color='#183c42')
        ax.text(x+w/2,y+h*.33,subtitle,ha='center',va='center',fontsize=10,color='#243b42',linespacing=1.3)
    def arrow(start,end):
        ax.annotate('',xy=end,xytext=start,arrowprops=dict(arrowstyle='-|>',lw=1.7,color='#49676b'))
    box(.10,2.15,2.50,1.23,'集団40個体','メイクスパンで順位付け')
    box(3.03,2.15,3.94,1.23,'エリート4個体を保存','1位と、2〜5・6〜9・10〜13位から各1個',True)
    box(7.40,2.15,2.49,1.23,'次世代の40個体','交叉・突然変異で36個を追加')
    arrow((2.65,2.77),(2.99,2.77));arrow((7.02,2.77),(7.35,2.77))
    box(6.36,.38,3.53,1.10,'10世代ごとにSA','最良1個体に最大200近傍')
    box(.10,.38,3.70,1.10,'最良解を記録','予算まで次世代の選抜を繰り返す')
    arrow((8.64,2.10),(8.64,1.52));arrow((6.30,.93),(3.86,.93))
    fig.savefig(stage/'selection_flow.png',dpi=190)
    plt.close(fig)


def main():
    with dated_report(ROOT/'visualizer/output/friday_methods','friday_figures',first_export=False) as (stage,dest):
        with plt.rc_context(STYLE):
            problem_fig(stage)
            flow(stage)
    print(dest)


if __name__=='__main__':
    main()
