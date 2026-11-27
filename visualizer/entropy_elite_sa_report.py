"""継続するSA・保存集団の比較結果を、オフラインで読める日付版にする。"""

from __future__ import annotations

import csv
from html import escape
from pathlib import Path
import shutil
from statistics import mean
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from common import read_json, resolve_path
from report_records import dated_report
from analyze_entropy_elite_sa import ENTROPY, RANDOM, MULTI, SINGLE, METHODS, LABELS
from visualizer.plots import plt, STYLE


COLORS = {ENTROPY:"#007266", RANDOM:"#b35d24", MULTI:"#565298", SINGLE:"#24313b"}
LINES = {ENTROPY:"-", RANDOM:"--", MULTI:"-.", SINGLE:":"}
PHASES = {"main": "本実験", "time": "固定時間", "pilot": "開発用pilot"}
CSS = """body{max-width:1160px;margin:2rem auto;padding:0 1.15rem 4rem;color:#1e2b30;background:white;
font-family:system-ui,sans-serif;line-height:1.7}h1{font-size:clamp(1.65rem,4vw,2.4rem);line-height:1.35}
h2{margin-top:2.5rem;border-bottom:2px solid #bad6cf;padding-bottom:.3rem;font-size:1.4rem}
h3{margin-top:1.6rem;font-size:1.1rem}figure{margin:1rem 0}img{max-width:100%;height:auto}
figcaption,small{color:#405c60}a{color:#006e67}table{border-collapse:collapse;min-width:85%;
font-variant-numeric:tabular-nums}th,td{padding:.4rem .6rem;border-bottom:1px solid #d4e0df;text-align:right;
white-space:nowrap}th{background:#e6f2ef}th:first-child,td:first-child{text-align:left}.scroll{overflow:auto}
p,code{overflow-wrap:anywhere}"""


class Report:
    """同じ本文と数表からMarkdown版とHTML版を作る。"""

    def __init__(self,title):
        self.md = ["# " + title]
        self.html = ["<!doctype html><html lang='ja'><meta charset='utf-8'><meta name='viewport' "
                     "content='width=device-width,initial-scale=1'><title>" + escape(title) +
                     "</title><style>" + CSS + "</style><main><h1>" + escape(title) + "</h1>"]

    def paragraph(self, text):
        self.md.append(text)
        self.html.append("<p>" + escape(text) + "</p>")

    def heading(self,text,level=2):
        self.md.append("#"*level+" "+text)
        self.html.append(f"<h{level}>"+escape(text)+f"</h{level}>")

    def table(self,headers,rows):
        rows = [[str(x) for x in row] for row in rows]
        def mdrow(row):
            return "| " + " | ".join(row) + " |"
        self.md.append("\n".join([mdrow(headers),mdrow(["---"]*len(headers)),*[mdrow(r) for r in rows]]))
        self.html.append("<div class='scroll'><table><thead><tr>"+ "".join("<th>"+escape(h)+"</th>" for h in headers)
                         +"</tr></thead><tbody>"+ "".join("<tr>"+"".join("<td>"+escape(td)+"</td>" for td in r)
                                                       +"</tr>" for r in rows)+"</tbody></table></div>")

    def figure(self,name,caption):
        self.md.append(f"![{caption}]({name}.png)\n\n[同じ図のSVG版]({name}.svg)")
        self.html.append(f"<figure><img loading='lazy' src='{name}.svg' alt='{escape(caption,quote=True)}'>"
                         f"<figcaption>{escape(caption)}　<a href='{name}.png'>PNG</a> ／ "
                         f"<a href='{name}.svg'>SVG</a></figcaption></figure>")

    def links(self,items):
        self.md.append(" ／ ".join(f"[{s}]({u})" for s,u in items))
        self.html.append("<p>"+" ／ ".join(f"<a href='{u}'>{escape(s)}</a>" for s,u in items)+"</p>")

    def save(self,path):
        path.with_suffix(".md").write_text("\n\n".join(self.md)+"\n",encoding="utf-8")
        path.with_suffix(".html").write_text("\n".join(self.html)+"</main></html>\n",encoding="utf-8")


def save_figure(fig,out,name):
    for ext in ("png","svg"):
        fig.savefig(out/f"{name}.{ext}",dpi=170,metadata={"Creator":"JSSP study"})
    plt.close(fig)


def plot_steps(ax, curves, key, methods, ylabel):
    for m in methods:
        pts = curves[m].get(key,[])
        if pts:
            x,y = zip(*pts)
            ax.step([n/10_000 for n in x],y,where="post",color=COLORS[m],linestyle=LINES[m],lw=1.7,label=LABELS[m])
    ax.set(xlabel="総評価回数（万回）", ylabel=ylabel)
    ax.grid(axis="y",alpha=.18)


def figures(data,pairs,out):
    curves = data["phases"]["main"]["curves"]
    with plt.rc_context({**STYLE,"font.size":10,"svg.hashsalt":"entropy-elite-sa-20261124"}):
        fig, (a,b) = plt.subplots(1,2,figsize=(11.4,4.25),layout="constrained")
        for ax in (a,b):
            plot_steps(ax,curves,"gap",METHODS,"それまでの最良解の平均Gap（%）")
        a.set_title("初期候補生成から終了まで")
        b.set_title("初期化後の推移（拡大）")
        b.set_xlim(1,10)
        bounds = [y for m in METHODS for x,y in curves[m]["gap"] if x >= 10000]
        if bounds:
            margin=max(.1,(max(bounds)-min(bounds))*.07)
            b.set_ylim(min(bounds)-margin,max(bounds)+margin)
        for ax in (a,b):
            ax.legend(fontsize=8)
        save_figure(fig,out,"best_progress")

        fig,axes=plt.subplots(2,2,figsize=(11.4,7.1),layout="constrained")
        for ax,(k,title,ylabel) in zip(axes.flat,(
                ("archive_h","保存集団","平均H"),("current_h","稼働系統の現在解","平均H"),
                ("unique_orders","保存集団内の異なる機械順序","順序の種類数（平均）"),
                ("archive_mean_gap","保存個体の品質","保存個体の平均Gap（%）"))):
            plot_steps(ax,curves,k,METHODS[:3],ylabel)
            ax.set_title(title)
            ax.legend(fontsize=8)
        save_figure(fig,out,"archive_progress")

        fig,axes=plt.subplots(1,3,sharey=True,figsize=(12.2,4.2),layout="constrained")
        for ax,m in zip(axes,METHODS[:3]):
            pairs_xy = lambda key: list(zip(*curves[m][key]))
            for key,label,ls,color in (("archive_best_gap","最良","-","#0a6459"),
                                       ("archive_mean_gap","平均","--","#37568c"),
                                       ("archive_worst_gap","最悪",":","#a45228")):
                x,y = pairs_xy(key)
                ax.step([n/10000 for n in x],y,where="post",label=label,ls=ls,color=color)
            ax.set(title=LABELS[m],xlabel="総評価回数（万回）")
            ax.legend(fontsize=8)
            ax.grid(axis="y",alpha=.18)
        axes[0].set_ylabel("保存集団のGap（%）")
        save_figure(fig,out,"archive_quality")

        main=data["phases"]["main"]
        names=list(main["instances"])
        fig, ax=plt.subplots(figsize=(9.2,5.3),layout="constrained")
        for i,name in enumerate(names):
            rs=sorted((r for r in pairs if r["stage"]=="main" and r["instance"]==name),key=lambda r:int(r["seed"]))
            ax.scatter([float(r["difference_gap"]) for r in rs],
                       [i+(j-(len(rs)-1)/2)*.016 for j in range(len(rs))],s=12,color="#8ea8b2",alpha=.75,
                       label="各seed" if i==0 else None)
            ax.scatter(main["contrasts"][RANDOM]["instances"][name]["mean"],i,s=46,marker="D",color=COLORS[ENTROPY],
                       label="問題内平均" if i==0 else None)
        ax.axvline(0,color="#42464a",lw=.9)
        ax.set(yticks=range(len(names)),yticklabels=names,xlabel="エントロピー更新 − ランダム更新のGap差（ポイント）")
        ax.invert_yaxis()
        ax.grid(axis="x",alpha=.18)
        ax.legend()
        save_figure(fig,out,"paired_scores")

        timed=data["phases"]["time"]
        problems=list(timed["instances"])
        cells={(r["instance"],r["variant"]):r for r in timed["problem_summary"]}
        fig,axes=plt.subplots(1,2,figsize=(11.4,4.0),layout="constrained")
        for ax,(field,scale,label) in zip(axes,(
                ("gap_mean",1,"平均Gap（%）"),("evaluations_mean",10_000,"平均評価回数（万回）"))):
            for i,m in enumerate(METHODS):
                ax.bar([x+(i-1.5)*.18 for x in range(len(problems))],
                       [cells[p,m][field]/scale for p in problems],width=.17,color=COLORS[m],label=LABELS[m])
            ax.set(xticks=range(len(problems)),xticklabels=problems,ylabel=label)
            ax.grid(axis="y",alpha=.18)
            ax.set_ylim(0,ax.get_ylim()[1]*1.15)
            ax.legend(fontsize=7,ncol=2,loc="upper center")
        save_figure(fig,out,"time_validation")


def fmt(v,d=3):
    return "対象外" if v is None else f"{v:,.{d}f}"


def signed(v):
    return f"{v:+.3f}"


def win(v):
    return " / ".join(map(str,v))


def generate_details(data,out):
    report=Report("問題・方式別の全統計")
    report.paragraph("各行は同じ問題・方式の全seed。SDは標本標準偏差（分母n−1）、最良・最悪は全seedでの最小・最大です。")
    for stage in PHASES:
        phase=data["phases"][stage]
        report.heading(PHASES[stage])
        report.table(["問題","方式","n","最良Cmax","平均Cmax","中央値Cmax","SD Cmax","最悪Cmax",
                      "最良Gap %","平均Gap %","中央値Gap %","SD Gap（pt）","最悪Gap %"],
                     [[c["instance"],LABELS[c["variant"]],c["n"],*[
                         fmt(c[f"{k}_{metric}"],3 if k=="gap" else 2)
                         for k in ("makespan","gap") for metric in ("best","mean","median","sd_sample","worst")]]
                      for c in phase["problem_summary"]])
    report.links([("比較の本文","index.html"),("全列をCSVで読む","problem_summary.csv")])
    report.save(out/"statistics")


def describe(data, out):
    main, timed, pilot = (data["phases"][s] for s in ("main","time","pilot"))
    s = main["summaries"]
    c = main["contrasts"][RANDOM]
    time_c = timed["contrasts"][RANDOM]
    time_limit = data["time_limit_seconds"]
    report = Report("機械順序エントロピーで保存集団を更新するGA＋継続SA")
    report.paragraph(f"研究日 2026年11月24日。集計版 {data['created_jst']}。保存用の解と探索を続けるSA系統を分け、"
                     "一定の品質帯で保存個体を選び直す規則を比較した。主比較は探索中の更新時エントロピーと更新時ランダム。")
    report.heading("100,000評価での主比較")
    report.paragraph(f"12問・20 seed・240対応組。最終平均Gapはエントロピー更新{fmt(s[ENTROPY]['gap'])}%、"
                     f"ランダム更新{fmt(s[RANDOM]['gap'])}%。差は{signed(c['mean_difference'])}ポイントで、"
                     f"エントロピー更新は{c['counts'][0]}勝{c['counts'][1]}同点{c['counts'][2]}敗だった。"
                     f"問題内平均で改善したのは12問中{c['problem_counts'][0]}問。"
                     f"初期化後の保存集団の時間軸を評価回数に取った平均Hは順に{fmt(s[ENTROPY]['mean_archive_h'],5)}、"
                     f"{fmt(s[RANDOM]['mean_archive_h'],5)}だった。保存Hが高かったのは問題平均で"
                     f"12問中{main['archive_h_contrast']['problem_higher_equal_lower'][0]}問。")
    report.table(["方式","最終平均Gap %","保存集団の平均H","保存Hの最終観測値","稼働current群Hの最終観測値",
                  "異なる機械順序数の最終観測値","探索秒 / 試行"],
                 [[LABELS[m],fmt(s[m]["gap"]),fmt(s[m]["mean_archive_h"],5),fmt(s[m]["final_archive_h"],5),
                   fmt(s[m]["final_current_h"],5),fmt(s[m]["final_unique_orders"],2),fmt(s[m]["search_seconds"])] for m in METHODS])
    report.paragraph("Gap (%) = 100 × (最良makespan − 公開最適値) / 公開最適値。小さいほど良い。"
                     "seedの平均を問題ごとに取り、問題間を等重みにした。平均Hは初期集団選抜完了から予算終端まで、その時点の"
                     "保存集団Hを次の一巡の更新まで保持して評価回数で重み付けした。最終観測値は最後に完了した一巡の値。"
                     "単独SAは集団を持たず、Hは対象外。固定評価実験の並列計時は速度の目安。")
    report.table(["参照方式","平均Gap差（pt）","試行の勝 / 同 / 敗","問題平均の勝 / 同 / 敗"],
                 [[LABELS[k],signed(v["mean_difference"]),win(v["counts"]),win(v["problem_counts"])]
                  for k,v in main["contrasts"].items()])
    report.paragraph("差・勝敗はすべてエントロピー更新から見た値。多始点SA・単独SAとの比較には初期化、"
                     "SA冷却、親選択、交叉による系統入替えの違いも含まれる。")
    report.heading("問題別の結果")
    table_cells={(r["instance"],r["variant"]):r for r in main["problem_summary"]}
    report.table(["分類","問題","公開最適値",*[LABELS[m]+" %" for m in METHODS],"主対照Gap差（pt）","勝 / 同 / 敗","主対照平均H差"],
                 [[p["difficulty"] or "—",n,p["reference"],*[fmt(table_cells[n,m]["gap_mean"]) for m in METHODS],
                   signed(c["instances"][n]["mean"]),win(c["instances"][n]["counts"]),
                   f"{main['archive_h_contrast']['instances'][n]['mean_difference']:+.5f}"]
                  for n,p in main["instances"].items()])
    best_problem=min(c["instances"],key=lambda n:c["instances"][n]["mean"])
    worst_problem=max(c["instances"],key=lambda n:c["instances"][n]["mean"])
    report.paragraph(f"エントロピー更新 − ランダム更新の問題平均差は、最小の{best_problem}で"
                     f"{signed(c['instances'][best_problem]['mean'])}ポイント、最大の{worst_problem}で"
                     f"{signed(c['instances'][worst_problem]['mean'])}ポイントだった。")
    diff_labels = [d for d in ("toy","easy","medium","hard") if any(p["difficulty"]==d for p in main["instances"].values())]
    if diff_labels:
        report.table(["難易度",*[LABELS[m]+" 平均Gap %" for m in METHODS]],
                     [[d,*[fmt(mean(table_cells[n,m]["gap_mean"] for n,p in main["instances"].items() if p["difficulty"]==d))
                           for m in METHODS]] for d in diff_labels])
    report.figure("paired_scores","図1　同じ問題・seedのGap差。0から左が更新時エントロピーの改善。各点が1組、菱形が問題内平均。")
    report.links([("全段階の問題別平均・中央値・標準偏差・最良・最悪","statistics.html"),
                  ("問題別統計CSV","problem_summary.csv"),("対応組ごとの数値CSV","paired_differences.csv")])
    report.heading("探索途中の最良解と集団の変化")
    report.figure("best_progress","図2　目的関数の総評価番号ごとの最良Gap。各試行の厳密改善の評価番号を使い、全試行の平均を階段関数で表示した。")
    report.figure("archive_progress","図3　保存集団H、稼働中の現在解群のH、保存された機械順序の種類数、保存個体の平均Gap。"
                  "保存集団が初めて成立した評価時点から表示した。")
    report.figure("archive_quality","図4　試行ごとに保存集団内で算出した最良・平均・最悪makespanをGapに換算し、問題・seed間で平均した。")
    report.paragraph("保存Hは全機械・全ジョブ対それぞれの処理順が保存個体間でどれだけ分かれたかを、二項エントロピーで測った平均（0〜1）。"
                     "多始点参照の保存集団は初期選抜で固定し、稼働中の現在解群はSA受理によって変化する。"
                     "階段の水平区間は対象が最後に観測された値を表す。")
    update_curves=[main["curves"][m] for m in (ENTROPY,RANDOM)]
    full_diversity=all(all(abs(v-8)<1e-10 for _,v in curve["unique_orders"]) for curve in update_curves)
    steady_worst=all(max(v for _,v in curve["archive_worst_gap"])-min(v for _,v in curve["archive_worst_gap"])<1e-10
                     for curve in update_curves)
    if full_diversity and steady_worst:
        report.paragraph(f"両更新法とも保存した異なる機械順序は初期選抜から最後まで平均8種類で、保存容量8に達していた。"
                         "Hの差は、同じ数の順序の間で個々のジョブ対の前後関係がどう分かれたかを表す。"
                         f"保存集団の最悪Gapの平均も、初期値{fmt(update_curves[0]['archive_worst_gap'][0][1])}%を維持した。"
                         f"終了時の保存個体全体の平均Gapは順に{fmt(update_curves[0]['archive_mean_gap'][-1][1])}%と"
                         f"{fmt(update_curves[1]['archive_mean_gap'][-1][1])}%だった。")
        report.paragraph("最悪値が残る理由を帯の幅から確認できる。旧集団8個、新候補は一巡最大4個で、"
                         "全体最良を別に加えても最大13個。全体最良1個を先に確保した後は、残り7枠に対する候補の余りは最大5個。"
                         "帯幅4では最初の帯で余りを最大3個、次の帯で残りを使い切るため、末尾の最悪順位は1候補だけの帯として選ばれる。"
                         "旧集団も候補に入り、ゲートが旧集団最悪より悪い候補を除くので、少なくとも同じ最悪値の個体が残る。"
                         "次の子の親はこの集団から一様に選ぶため、低い順位の保存枠が残ることは親候補の質を制約し得る。"
                         "最終最良解の方式間差への寄与は、この実験では切り分けていない。")
    report.heading("SA系統と保存集団の更新")
    report.table(["方式","近傍評価","悪化受理","全受理","系統最良の厳密更新","系統入替え","完了一巡"],
                 [[LABELS[m],*[fmt(s[m][k],1) for k in ("neighbors","worse","accepted","chain_improvements","replacements","rounds")]]
                  for m in METHODS])
    report.paragraph("各欄は1試行当たりの平均。系統の最良値は各系統に固有で、同じ試行の全探索最良値とは異なる。"
                     "単独SAは初期評価1回を除く残りが近傍評価だった。")
    report.table(["更新方式","Q候補","品質ゲートで除外","候補集合の重複","新規適格","Qからの新規保存","新規保存 / 新規適格 %","新規保存 / 全Q %",
                  "更新時の選抜秒","初期選抜秒"],
                 [[LABELS[m],*[fmt(s[m][k],1) for k in ("proposals","gate_rejected","duplicates","new_eligible","new_admitted")],
                   fmt(100*s[m]["admission_per_eligible"],2) if s[m]["admission_per_eligible"] is not None else "対象外",
                   fmt(100*s[m]["admission_per_proposal"],2) if s[m]["admission_per_proposal"] is not None else "対象外",
                   fmt(s[m]["update_selection_seconds"],4),fmt(s[m]["initial_selection_seconds"],4)] for m in (ENTROPY,RANDOM)])
    report.paragraph("Qは完了した一巡の各SA系統の最良候補。品質ゲートは旧保存集団の最悪makespan以下を通す。"
                     "重複は旧集団・適格Q・全探索最良解を合わせた候補群で除いた同一染色体。"
                     "新規適格はゲート通過後、旧集団にない異なるQ染色体の数。新規保存率はこれを分母とする値と、"
                     "重複や再提案を含む全Qを分母とする値を、全試行の合計から計算した。選抜秒は探索秒に含まれる。")
    report.links([("全系統ごとの近傍数・改善数・悪化受理数・親ID","chains.csv")])
    report.heading("固定時間での確認")
    ts = timed["summaries"]
    report.paragraph(f"対象は{', '.join(timed['instances'])}の3問、seed {timed['seeds'][0]}〜{timed['seeds'][-1]}、"
                     f"1方式15試行の確認実験。開発用の各問題・方式の探索秒中央値の最大値を0.5秒単位で切り上げ、"
                     f"全方式を{time_limit:g}秒に固定し、1試行ずつ実行した。時間上限には初期化・更新・計測も含む。")
    report.table(["方式","最終平均Gap %","実評価数 / 試行","実探索秒 / 試行","プロセス秒 / 試行"],
                 [[LABELS[m],fmt(ts[m]["gap"]),fmt(ts[m]["evaluations"],1),fmt(ts[m]["search_seconds"],4),
                   fmt(ts[m]["process_seconds"],4)] for m in METHODS])
    report.table(["問題","主対照の平均Gap差（pt）","勝 / 同 / 敗",*[LABELS[m]+" 実評価数" for m in METHODS]],
                 [[name,signed(tc["mean"]),win(tc["counts"]),*[
                     fmt(next(r["evaluations_mean"] for r in timed["problem_summary"]
                              if r["instance"]==name and r["variant"]==m),1) for m in METHODS]]
                  for name,tc in time_c["instances"].items()])
    report.paragraph(f"同一時間の主対照との差は{signed(time_c['mean_difference'])}ポイント、"
                     f"{win(time_c['counts'])}（勝 / 同 / 敗）。12問の固定評価実験と3問の時限実験では対象問題数と予算が異なる。"
                     "時間による打切りはOS負荷の影響も受ける。")
    report.figure("time_validation",f"図5　1試行{time_limit:g}秒の逐次実験。各問題で5 seedの最終Gapと実評価回数を平均した。")
    report.heading("実験計画・検証と計算時間")
    report.table(["段階","問題数","seed","方式数","正常 / 計画","初期状態が3方式で同一","並列数","バッチ実経過（秒）"],
                 [[PHASES[k],len(phase["instances"]),f"{phase['seeds'][0]}〜{phase['seeds'][-1]}",4,
                   f"{phase['runs']} / {phase['runs']}",f"{phase['initial_states_matched']} / {phase['matched_pairs']}",
                   phase["workers"],fmt(phase["workers_timing"]["batch_wall_seconds"],2)]
                  for k,phase in (("pilot",pilot),("main",main),("time",timed))])
    pilot_max=max(r["search_seconds_median"] for r in pilot["problem_summary"])
    report.paragraph(f"開発用pilotの問題別・方式別の探索秒中央値の最大値は{pilot_max:.5f}秒。"
                     "新規3方式は初期候補40個を各100近傍育成してからエントロピーで8個を保存し、4系統を始動した。"
                     "初期化は4,040評価。提案2方式は各系統を100近傍ずつ巡回し、通算2,000近傍で入替え、一巡後に保存集団を更新する。"
                     "更新時ランダムも初期集団の選抜にはHを用いる。多始点参照は初期4系統をつなぎ、残予算全体で冷却。"
                     "単独SAは一つの現在解で全体冷却を行う。")
    report.paragraph("生結果の実験・実行ファイル・設定・問題のハッシュをmanifestと照合し、全最終スケジュールを再検証した。"
                     "初期状態は同一問題・seedの新規3方式で指紋を比較した。各試行について評価内訳、SA区間での累積回数、"
                     "厳密改善履歴と最終makespan、停止理由を照合した。固定評価本実験で使用した12問の公開参照値はいずれも上下界の一致する最適値。"
                     f"参照ファイルSHA-256は {main['references']['sha256']}。")
    report.heading("解釈と次の検証")
    def direction(d):
        return "小さかった" if d<0 else "大きかった" if d>0 else "同じだった"
    d=c["mean_difference"]
    dh=s[ENTROPY]["mean_archive_h"]-s[RANDOM]["mean_archive_h"]
    report.paragraph(f"本実験で更新時エントロピーの保存集団Hは更新時ランダムより{'高かった' if dh>0 else '低かった' if dh<0 else '同じだった'}。"
                     f"同じ総評価予算では最終平均Gapが{direction(d)}。"
                     f"3問に限った同じ実時間の比較では、最終平均Gapは{direction(time_c['mean_difference'])}。")
    report.paragraph(f"同じ機構で保存集団の更新だけを変えたときの平均Gap差は{signed(c['mean_difference'])}ポイント、"
                     f"評価回数で重み付けした保存集団の平均H差は"
                     f"{s[ENTROPY]['mean_archive_h']-s[RANDOM]['mean_archive_h']:+.5f}だった。"
                     f"単独SAとの差は{signed(main['contrasts'][SINGLE]['mean_difference'])}ポイント、"
                     f"多始点参照との差は{signed(main['contrasts'][MULTI]['mean_difference'])}ポイント。"
                     "新方式と多始点参照の差には保存集団の更新に加え、寿命後の子の生成と冷却期間の違いが含まれる。")
    report.paragraph("この実験は過去に使用した12問でseedを新しくした対応比較で、未知の問題への再現性と長時間での順位は未測定である。"
                     "悪化受理や停滞後の更新だけでは、探索途中に確認済みの局所解から抜け出したかは判断できない。"
                     "次の一つの検証では、共通初期化、保存集団のH選抜、2,000近傍ごとの寿命と温度曲線・再加熱、"
                     "総評価予算を揃え、寿命時の次の出発解だけを変える。一方は保存集団の親から作った子、"
                     "他方は直前のcurrentを引き継ぐ。どちらもその出発解を実際に再復号して1評価を計上し、"
                     "同じ問題・seedで100,000評価時の最終Gap差を測る。これにより、冷却期間を固定したまま出発解の置き換えの寄与を調べられる。")
    def relative(p):
        return Path(p).relative_to(ROOT).as_posix() if Path(p).is_relative_to(ROOT) else str(p)
    report.heading("再集計")
    cmd="python scripts/analyze_entropy_elite_sa.py "+" ".join(
        f'--{k} "{relative(data["phases"][k]["source"])}"' for k in ("pilot","main","time"))
    report.paragraph("研究フォルダをカレントディレクトリにして実行すると、新しい日付版に保存される。")
    report.md.append("\n".join(["```powershell",cmd,"```"]))
    report.html.append("<pre style='overflow:auto'><code>"+escape(cmd)+"</code></pre>")
    report.links([("研究記録Markdown","report.md"),("全試行の数値","trials.csv"),("集計JSON・曲線","analysis.json"),
                  ("問題別全統計","statistics.html")])
    report.save(out/"report")
    (out/"report.html").rename(out/"index.html")


def publish(data,source):
    # 入力を再利用しても新しい日付版のみ公開する。
    with dated_report(ROOT/"visualizer/output/entropy_elite_sa","elite_sa") as (out,target):
        for name in ("analysis.json","trials.csv","paired_differences.csv","problem_summary.csv","chains.csv"):
            shutil.copyfile(source/name,out/name)
        with (source/"paired_differences.csv").open(encoding="utf-8-sig",newline="") as f:
            pairs=list(csv.DictReader(f))
        figures(data,pairs,out)
        generate_details(data,out)
        describe(data,out)
    return target/"index.html"


def main(argv=None):
    parser=JapaneseArgumentParser(description="保存済みの継続SA実験の集計から、図・比較レポートを新しい日付版に保存します。")
    parser.add_argument("--analysis-dir",required=True,help="analysis.jsonと集計CSVの保存フォルダ")
    parser.add_argument("--open",action="store_true",help="保存後に新しい版をブラウザで開きます")
    args=parser.parse_args(argv)
    try:
        src=resolve_path(args.analysis_dir)
        page=publish(read_json(src/"analysis.json"),src)
        print(f"比較レポートを保存しました。{page}")
        if args.open:
            webbrowser.open(page.as_uri())
        return 0
    except (OSError,KeyError,ValueError,TypeError) as exc:
        print(f"比較レポートの可視化に失敗しました。{format_error(exc)}",file=sys.stderr)
        return 1


if __name__=="__main__":
    raise SystemExit(main())
