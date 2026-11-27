"""帯更新の診断結果を日本語の図・表・持ち運べる日付版レポートにする。"""

from pathlib import Path
from statistics import mean, median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from analyze_archive_update_v2 import CONTRASTS, LABELS, LIMIT, METHODS, NAMES, analyze
from analyze_entropy_elite_sa import counts, distribution, write_csv
from cli_ja import JapaneseArgumentParser, format_error
from common import resolve_path, write_json
from report_records import dated_report
from visualizer.entropy_elite_sa_report import Report, save_figure
from visualizer.plots import STYLE, plt


COLORS = ("#760951", "#987028", "#00796e", "#234d91")
LINESTYLES = (":", "-.", "-", "--")
DATA_ROOT = Path("results/research_records/2026-11-24")
TABLES = {"records":"trials.csv", "stats":"problem_stats.csv", "pairs":"pairs.csv",
          "rounds":"archive_rounds.csv", "children":"children.csv"}


def avg(rows,key):
    return mean(r[key] for r in rows)


def total(rows,key):
    return sum(r[key] for r in rows)


def steps(ax, data, key, ylabel):
    for m,color,style in zip(METHODS, COLORS, LINESTYLES):
        pts = data["curves"][m][key]
        x,y = zip(*pts)
        ax.step([e/10000 for e in x], y, where="post", color=color, ls=style, lw=1.55, label=LABELS[m])
    ax.set(xlabel="総評価回数（万回）", ylabel=ylabel)
    ax.grid(axis="y", alpha=.22)
    ax.legend(fontsize=8, ncols=2)


def draw(data,out):
    with plt.rc_context({**STYLE,"font.size":10,"svg.hashsalt":"archive-update-v2-diagnostic"}):
        fig, axes = plt.subplots(1,2,figsize=(10.8,4),layout="constrained")
        for ax in axes:
            steps(ax,data,"global_gap","最良解の平均Gap（%）")
        axes[0].set_title("初回評価から終了まで")
        axes[1].set_title("初期化後の探索（拡大）")
        axes[1].set_xlim(.404,10)
        tail = [y for m in METHODS for e,y in data["curves"][m]["global_gap"] if e >= 4040]
        tail.extend(next(y for e,y in reversed(data["curves"][m]["global_gap"]) if e <= 4040) for m in METHODS)
        axes[1].set_ylim(min(tail)-.4, max(tail)+1)
        save_figure(fig,out,"global_best")
        fig,axes = plt.subplots(2,3,figsize=(13.6,7.4),layout="constrained")
        for ax,(k,title,unit) in zip(axes.flat, (
                ("archive_best","保存集団の最良値","平均Gap（%）"),
                ("archive_mean","保存集団の平均値","平均Gap（%）"),
                ("archive_worst","保存集団の最悪値","平均Gap（%）"),
                ("archive_h","保存集団の多様性","平均H"),
                ("current_h","稼働SAの現在解の多様性","平均H"),
                ("unique_orders","保存集団の異なる機械順序","平均種類数"))):
            steps(ax,data,k,unit)
            ax.set_title(title)
        save_figure(fig,out,"archive")
        fig,axes=plt.subplots(1,3,sharey=True,figsize=(12.2,4.0),layout="constrained")
        for ax,(m,b) in zip(axes,CONTRASTS):
            for i,n in enumerate(NAMES):
                rr=sorted((r for r in data["pairs"] if (r["method"],r["baseline"],r["instance"]) == (m,b,n)),
                          key=lambda r:r["seed"])
                ax.scatter([r["gap_diff"] for r in rr],[i+(j-2)*.055 for j in range(5)],
                           color="#7297a1",s=25,label="各seed" if i==0 else None)
                ax.scatter(avg(rr,"gap_diff"),i,s=60,color="#252b32",marker="D",label="問題平均" if i==0 else None)
            ax.set_yticks(range(len(NAMES)), NAMES)
            ax.axvline(0,color="#804644",lw=.9)
            ax.set(title=f"{LABELS[m]} − {LABELS[b]}",xlabel="対応Gap差（ポイント）")
            ax.grid(axis="x",alpha=.15)
        axes[0].legend(fontsize=8)
        save_figure(fig,out,"paired_gap")
        fig,ax=plt.subplots(figsize=(7.7,4.6),layout="constrained")
        for i,(m,color,style) in enumerate(zip(METHODS,COLORS,LINESTYLES)):
            complete=[r for r in data["children"] if r["method"]==m and r["full_period"]]
            ax.plot([0,1,2],[avg(complete,k) for k in ("best_parent_gap","birth_gap","after_gap")],
                    color=color,ls=style,marker=("o","s","^","D")[i],label=LABELS[m])
        ax.set_xticks([0,1,2],["良い方の親","子の初回評価","子のSA終了時best"])
        ax.set(ylabel="平均Gap（%）", title="2,000近傍を完了した子の比較")
        ax.grid(axis="y",alpha=.2)
        ax.legend(fontsize=9)
        save_figure(fig,out,"children")


def build_text(data,out):
    r = Report("JSSP保存集団の帯更新を修正した診断実験")
    rec, pairs = data["records"], data["pairs"]
    groups = {m:[v for v in rec if v["method"]==m] for m in METHODS}
    settings = data["settings"]
    F = lambda x:f"{x:.4f}"
    pct = lambda a,b:f"{100*a/b:.1f}%" if b else "—"
    r.paragraph("2026年11月24日計画。既存pilotと同じ3問題、各5 seed（100～104）を用いた。"
                "4方式を同じバイナリで逐次実行し、60試行すべてが100,000評価に到達した。失敗0件。"
                "すべての最終工程表について、機械上の重複、ジョブの工程順、makespanを独立に検証した。")
    r.heading("1．旧方式で最悪値が残る理由")
    r.paragraph("v1は最良解を1つ保護し、残りをmakespan順に整列する。優先する帯から1個を選ぶたびに帯全体を捨てる。"
                "容量8・帯上限4・順位の異なる12候補なら、保護後の幅は4, 2, 1, 1, 1, 1, 1となり、"
                "最後の5枠には選択の余地がない。品質ゲートは旧最悪値W以下だけを通し、旧集団自体も候補に残るため、"
                "末尾を取るとWが保存される。この説明が実問題の各巡に当てはまるかを旧W・全候補の記録と照合した。")
    r.paragraph("人工順位の全列挙では、この12候補からv1が作る8通りの選択経路すべてに最下位が残った。"
                "v2では16,384通りすべてで最下位が外れた。一方、9候補ではv2の128経路中64経路で最下位が残った。"
                "旧本実験12問題を再集計したところ、更新2方式の114,720巡すべてで最悪makespanは不変だった。"
                "以下の実験はこのうちの問題を使う小規模な診断である。")
    r.table(["方式","更新巡の合計","最悪値を厳密に改善した巡","一度以上改善した試行／15","改善可能な巡","可能でもWを維持した巡"],
            [[LABELS[m],total(a,"rounds"),total(a,"improved"),sum(v["improved"]>0 for v in a),
              total(a,"possible"),total(a,"possible_retained")] for m,a in groups.items()])
    r.paragraph("改善可能はWより厳密に良い異なる染色体が8個以上ある巡。Wと同点の別個体を残した場合も「Wを維持」に数えた。")
    r.heading("2．変更点と比較条件")
    r.paragraph("v2は選んだ1個だけを候補から除く。帯の上限と幅の式、帯内の選択基準、最良解保護、品質ゲートと重複除去は共通である。"
                "初期化は4方式とも従来の帯全体除去＋H選抜を使用した。15組すべてで初期候補の指紋、保存集団、稼働SAの状態が一致した。"
                "旧pilotのv1に対応する30件は、最終染色体・工程表・初期状態、全体最良の改善履歴、区間別SAの温度・受理数・現在解とbest、"
                "各子と各巡の従来の非計時フィールドが再現した。")
    r.paragraph(f"初期候補{settings['initial_candidates']}本を各{settings['sa_chunk_evaluations']}近傍で予熱し、"
                f"保存数{settings['archive_size']}、稼働{settings['active_chains']}本。各系統の寿命は{settings['chain_lifetime_evaluations']:,}近傍。"
                f"温度{settings['sa_initial_temperature']:g}から{settings['sa_min_temperature']:g}まで冷却する。"
                f"交叉率{settings['crossover_rate']:g}・突然変異率{settings['mutation_rate']:g}。"
                f"ランダム化した試行順のseedは{data['order_seed']}。探索の時間上限、停滞停止、既知解到達停止は使用しなかった。")
    r.table(["問題","データセット内の難易度","既知最適makespan"],
            [[n,data["problems"][n]["difficulty"],data["problems"][n]["reference"]] for n in NAMES])
    r.paragraph("データセットに添付された上下界が一致する値を基準とし、Gap（%）を100 ×（試行のmakespan − 既知最適値）／既知最適値とした。小さいほど良い。")
    r.heading("3．選択の機会と集団の推移")
    r.table(["方式","候補／巡","適格Q／巡","重複／巡","全候補保存の巡","帯幅1枠","帯幅2枠","帯幅3枠","帯幅4枠","幅1割合"],
            [[LABELS[m],*[f"{total(a,k)/total(a,'rounds'):.2f}" for k in ("candidate_count","eligible_proposals","duplicates")],
              total(a,"copy_all"),*[total(a,f"width_{i}") for i in range(1,5)],pct(total(a,"width_1"),total(a,"slots"))] for m,a in groups.items()])
    r.paragraph("初期化の巡は除外した。候補数は完全一致染色体の重複除去後、適格Qはゲート通過直後、重複は全候補での発生回数。"
                "全候補が容量以下で丸ごと保存した巡と、保護した最良個体は帯幅の分母に含まない。")
    r.table(["方式","Wより良い候補／巡","Wと同点の候補／巡","Wと同点の採用／巡","新規適格Q","新規採用","採用率",
             "末尾停滞（巡・中央値）","最長停滞（巡・中央値）","末尾停滞（評価・中央値）"],
            [[LABELS[m],*[f"{total(a,k)/total(a,'rounds'):.2f}" for k in ("better_than_prior_worst","equal_to_prior_worst","retained_equal_to_prior_worst")],
              total(a,"new_eligible"),total(a,"new_admitted"),pct(total(a,"new_admitted"),total(a,"new_eligible")),
              *[f"{median(v[k] for v in a):g}" for k in ("terminal_flat_rounds","longest_flat_rounds","terminal_flat_evals")]] for m,a in groups.items()])
    r.paragraph("新規適格Qは旧集団にない染色体を巡ごとに重複除去した数。採用率は採用数／新規適格数。"
                "末尾停滞は最終改善（改善なしなら初期化）から終了まで、巡数は改善のない完了巡だけを数えた。")
    r.table(["方式","初期平均Gap","終了時平均Gap","初期最悪Gap","終了時最悪Gap","保存H（区間平均）","保存H（最終）","機械順序数（最終）"],
            [[LABELS[m],*[F(avg(a,k)) for k in ("initial_archive_mean_gap","final_archive_mean_gap","initial_archive_worst_gap",
              "final_archive_worst_gap","mean_archive_h","final_archive_h","final_unique_orders")]] for m,a in groups.items()])
    r.figure("archive","保存集団の品質と構造多様性の推移。各巡の値を次の更新まで保持し、同じ評価番号で15試行を平均した。")
    r.paragraph("Hは各機械のジョブ対の先後関係に関する二値エントロピーの平均。保存Hの区間平均は初期化終了（4,040評価）から100,000評価までの階段関数の積分を区間長で割った。機械順序数は保存個体で異なる機械上の順序の組合せを数える。")
    entropy,random = groups["v2_entropy"],groups["v2_random"]
    r.paragraph(f"v2で帯を使った巡には幅1の枠がなかった。ただし、容量以下の候補を全採用した巡はH選抜で{total(entropy,'copy_all'):,}巡、"
                f"ランダム選抜で{total(random,'copy_all'):,}巡あった。v2ランダムでは最悪値の改善に伴い品質ゲートが厳しくなった。"
                f"適格な新規Q自体は{total(random,'new_eligible'):,}件で、H選抜の{total(entropy,'new_eligible'):,}件より少なかった。"
                "採用率にはゲート通過後の候補数の差も関係する。")
    r.heading("4．同じ選択基準でのv2とv1")
    r.paragraph("下表の差は同じ問題・seedの左方式から右方式を引いた値。負のGap差は左方式が良い。問題別は5 seed、全体は3問題の平均を等重みとした。勝・分・敗は対応する最終makespanを整数で比較した。")

    def compare(items):
        rows = []
        for m,b in items:
            sub=[v for v in pairs if (v["method"],v["baseline"]) == (m,b)]
            for n in (*NAMES,"全体"):
                rr = sub if n=="全体" else [v for v in sub if v["instance"]==n]
                d = distribution([v["gap_diff"] for v in rr])
                smaller,ties,larger=counts([v["h_diff"] for v in rr])
                rows.append([f"{LABELS[m]} − {LABELS[b]}",n,F(d["mean"]),F(d["median"]),F(d["sd_sample"]),
                             "／".join(map(str,counts([v["makespan_diff"] for v in rr]))),
                             F(avg(rr,"h_diff")),f"{larger}／{ties}／{smaller}"])
        r.table(["対応比較","問題","平均Gap差（pt）","中央値","標本SD","勝／分／敗","平均H差","H高／同／低"],rows)
    compare(CONTRASTS[:2])
    r.heading("5．v2でHを使う効果")
    compare(CONTRASTS[2:])
    r.figure("paired_gap","同じ問題・seedでの最終Gap差。点が左ほど左の方式が良く、菱形は各問題の平均。")
    r.heading("6．最終解・探索費用と親子の系統")
    r.table(["方式","総合平均Gap（%）","探索秒／試行（平均）","探索秒（中央値）","プロセス秒（平均）","初期選抜秒（平均）",
             "更新選抜秒（平均）","更新選抜／探索","評価数／試行"],
            [[LABELS[m],F(avg(a,"gap")),F(avg(a,"search_seconds")),F(median(v["search_seconds"] for v in a)),
              F(avg(a,"process_seconds")),F(avg(a,"initial_selection_seconds")),F(avg(a,"update_selection_seconds")),
              pct(total(a,"update_selection_seconds"),total(a,"search_seconds")),LIMIT] for m,a in groups.items()])
    r.paragraph("探索秒はソルバー内部、プロセス秒は起動と終了を含む経過時間。更新選抜時間は探索秒の内数で、候補構築・重複確認・選抜を含む。"
                "全方式を同じ計測コードで逐次再計測した。固定時間で得られる品質はこの実験からは決まらない。")
    r.table(["問題","方式","makespan平均","中央値","標本SD","Gap平均（%）","中央値","標本SD","最小","最大"],
            [[x["instance"], LABELS[x["method"]],f"{x['makespan_mean']:.1f}",f"{x['makespan_median']:g}",f"{x['makespan_sd_sample']:.2f}",
              *[F(x[f"gap_{k}"]) for k in ("mean","median","sd_sample","best","worst")]] for x in data["stats"]])
    r.figure("global_best","厳密な改善が記録された評価番号でのみ個々の履歴を更新した後、同じ評価番号で平均した。")
    r.table(["方式","子の総数","寿命完了数","良い親の平均Gap","出生時Gap","SA後best Gap","出生時に親超え",
             "SA後に親超え","出生時劣後→同等以上","子1本の評価費用"],
            [child_row(m,[c for c in data["children"] if c["method"]==m]) for m in METHODS])
    r.paragraph("親2個の小さいmakespanを基準にした。品質と割合の対象は2,000近傍を完了した子。"
                "「親超え」は厳密改善、「出生時劣後→同等以上」の分母は出生時に良い親より悪かった子。"
                "終了直前に生まれた打切り系統は生存期間が短いため分けた。全系統の親2個・実近傍回数・観測bestは子のCSVに収録した。")
    r.paragraph("v2の両方式で、子はSAによって出生時から平均Gapを縮めた。H選抜では子のSAで良い親を厳密に上回る割合がより高かったが、"
                "比較基準である親自体の平均Gapも大きかった。子の勝率と試行全体の最終Gapは異なる指標である。")
    r.figure("children","同じ子について、良い方の親・生成した子・子のSA中の最良解の平均Gapを比較。折れ線は3条件の対応を示す。")
    r.heading("7．診断から得られたことと次の比較")
    for m,b in CONTRASTS:
        rr=[v for v in pairs if (v["method"],v["baseline"]) == (m,b)]
        val=avg(rr,"gap_diff")
        r.paragraph(f"{LABELS[m]}は{LABELS[b]}に対し、平均Gapが{abs(val):.4f}ポイント"
                    + ("小さかった。" if val<0 else "大きかった。" if val>0 else "の差だった。")
                    + f"同じ組での平均保存H差は{avg(rr,'h_diff'):+.5f}だった。")
    h,rnd=METHODS[2:]
    rr=[v for v in pairs if (v["method"],v["baseline"])==(h,rnd)]
    if avg(rr,"h_diff") > 0 and avg(rr,"gap_diff") >= 0:
        r.paragraph("v2のH選抜は保存集団のHを高めた一方、平均最終Gapに同じ方向の利点は現れなかった。")
    elif avg(rr,"h_diff") > 0 and avg(rr,"gap_diff") < 0:
        r.paragraph("v2のH選抜はこの診断標本で保存集団のHと平均最終Gapの両方を改善方向に動かした。")
    r.paragraph("機械順序の多様性や最悪個体の改善は、局所最適解からの脱出を直接観測した量ではない。再使用した3問題の5 seedだけでは未知問題への優位性や収束を判断できない。"
                "この規模では検定を行わず、問題ごとの対応差とばらつきを示した。")
    r.paragraph("次の比較は、仕様を固定したv2・H選抜とv2・ランダム選抜の未使用seedによる対応比較とする。"
                "対象問題・seed・評価予算・判定指標を実行前に固定し、問題ごとに最終Gap差と保存H差を確認する。"
                "同一問題での新しい乱数系列に対する再現性を問う設計である。再加熱をそろえた再出発方針の差や、置換前bestまでの回復時間は今回の診断範囲外である。")
    r.heading("図表の元データ")
    r.links([("試行別の集計","trials.csv"),("問題別分布","problem_stats.csv"),("対応差","pairs.csv"),
             ("全更新巡・各枠の帯幅","archive_rounds.csv"),("親と子の系統","children.csv"),("階段関数の座標・設定","analysis.json")])
    r.save(out/"index")


def child_row(method,rows):
    complete=[c for c in rows if c["full_period"]]
    lagged=[c for c in complete if c["birth"]>c["better_parent"]]
    return [LABELS[method],len(rows),len(complete),*[f"{avg(complete,k):.3f}" for k in ("best_parent_gap","birth_gap","after_gap")],
            f"{sum(c['birth']<c['better_parent'] for c in complete)}/{len(complete)}",
            f"{sum(c['best_after_sa']<c['better_parent'] for c in complete)}/{len(complete)}",
            f"{sum(c['best_after_sa']<=c['better_parent'] for c in lagged)}/{len(lagged)}","1＋2,000"]


def main(argv=None):
    parser=JapaneseArgumentParser(description=__doc__)
    parser.add_argument("--input",default=DATA_ROOT/"archive_update_v2_diagnostic",help="今回の60試行の保存先")
    parser.add_argument("--previous-pilot",default=DATA_ROOT/"elite_sa_pilot",help="再現照合する旧pilotの保存先")
    parser.add_argument("--output",default=ROOT/"visualizer"/"output"/"archive_update_v2",help="日付版を追加する出力先")
    args=parser.parse_args(argv)
    data=analyze(args.input,args.previous_pilot)
    with dated_report(resolve_path(args.output),"archive_update_v2",first_export=False) as (stage,target):
        for k,name in TABLES.items():
            write_csv(stage/name,data[k])
        write_json(stage/"analysis.json",{k:v for k,v in data.items() if k not in TABLES})
        draw(data,stage)
        build_text(data,stage)
    print(f"60試行を照合し、診断レポートを保存しました。{target / 'index.html'}")
    return 0


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as e:
        raise SystemExit(format_error(e)) from e

