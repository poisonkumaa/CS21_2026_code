"""実集団から選んだ2個体の機械順序の違いをガントチャートで示す。"""
from __future__ import annotations

import csv
from itertools import combinations
import json
import math
from pathlib import Path
import sys
import webbrowser

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUT = HERE / "output" / "gantt_example"
OBSERVED = ROOT / "results/research_records/2026-11-30/gantt_example_replay/populations.json"
VOTES = ROOT / "results/research_records/2026-11-30/entropy_scale_replay/runs.csv"
METHODS = {"entropy4": "全対H選抜", "random4": "同順位帯ランダム"}
sys.path.insert(0, str(ROOT / "scripts"))
from cli_ja import JapaneseArgumentParser, format_error
from report_records import dated_report, latest_file


def relative(path):
    return path.relative_to(ROOT).as_posix()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def order_information(operations, machines):
    """各機械のスケジュールと、全ジョブ対の順序を表すビット列を返す。"""
    orders = []
    signature = 0
    for machine in range(machines):
        sequence = sorted((op for op in operations if op["machine"] == machine), key=lambda op: op["start"])
        orders.append(sequence)
        rank = {op["job"]: pos for pos, op in enumerate(sequence)}
        for j, k in combinations(sorted(rank), 2):
            signature = (signature << 1) | (rank[j] < rank[k])
    return orders, signature


def choose_reversal(orders_a, orders_b):
    """両方で隣接に近く、同じ時間軸で2本のバーが見やすい逆転例を選ぶ。"""
    candidates = []
    counts = []
    for machine, (seq_a, seq_b) in enumerate(zip(orders_a, orders_b)):
        rank_b = {op["job"]: pos for pos, op in enumerate(seq_b)}
        count = 0
        for ia, ib in combinations(range(len(seq_a)), 2):
            a, b = seq_a[ia], seq_a[ib]
            ja, jb = rank_b[a["job"]], rank_b[b["job"]]
            if ja < jb:
                continue
            count += 1
            four = (a, b, seq_b[ja], seq_b[jb])
            span = max(op["end"] for op in four) - min(op["start"] for op in four)
            shortest = min(op["end"] - op["start"] for op in four)
            priority = (max(ib-ia, ja-jb), ib-ia+ja-jb, span/shortest, machine, a["job"], b["job"])
            candidates.append((priority, machine, [a["job"], b["job"]]))
        counts.append(count)
    if not candidates:
        raise ValueError("対象の2工程表に逆転したジョブ対がありません。")
    _, machine, jobs = min(candidates)
    return machine, jobs, counts


def select_examples(pop):
    with VOTES.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    relevant = [r for r in rows if r["method"] == "entropy4"]
    overall_h = sum(float(r["entropy"]) for r in relevant) / len(relevant)
    by_problem = [r for r in relevant if r["problem"] == pop["problem"]]
    chosen = min(by_problem, key=lambda r: (abs(float(r["entropy"]) - overall_h), int(r["seed"])))
    if int(chosen["seed"]) != pop["seed"] or int(chosen["generation"]) != pop["generation"]:
        raise ValueError("再生した集団が、指定したH・世代の選定条件に一致しません。")

    out = {k: pop[k] for k in ("problem", "seed", "generation", "jobs", "machines")}
    out.update(methods={}, pooled_h=overall_h)
    size = out["machines"] * math.comb(out["jobs"], 2)
    fields = pop["operation_fields"]
    for method in METHODS:
        source = pop["methods"][method]
        people, orders, signatures = [], [], []
        for raw in sorted(source["individuals"], key=lambda person: person["id"]):
            ops = [dict(zip(fields, op, strict=True)) for op in raw["operations"]]
            for op in ops:
                op["operation"] = op.pop("step")
            sequence, signature = order_information(ops, out["machines"])
            people.append({"id": raw["id"] - 1, "makespan": raw["makespan"], "operations": ops})
            orders.append(sequence)
            signatures.append(signature)
        if [s["id"] for s in people] != list(range(40)):
            raise ValueError("集団内番号が1～40の40個体を特定できません。")
        distances = [(i, j, (signatures[i] ^ signatures[j]).bit_count()) for i, j in combinations(range(len(people)), 2)]
        total = sum(d for _, _, d in distances)
        n = len(distances)
        i, j, distance = min(distances, key=lambda v: (abs(n * v[2] - total), v[0], v[1]))
        reference = next(r for r in rows if r["run_id"] == source["run_id"])
        if not math.isclose(total/n, float(reference["expected_discordant_features"]), abs_tol=1e-9):
            raise ValueError("全780組から計算した平均不一致対数が票数による計算と異なります。")
        machine, jobs, counts = choose_reversal(orders[i], orders[j])
        if sum(counts) != distance:
            raise ValueError("機械ごとの不一致対数の和と、全機械の不一致対数が異なります。")
        out["methods"][method] = dict(individuals=[people[i],people[j]], machine=machine, jobs=jobs,
                                      differences=distance, machine_differences=counts[machine], total_pairs=size,
                                      differences_by_machine=counts, mean_distance=total/n, run_id=source["run_id"],
                                      entropy=float(reference["entropy"]))
    return out


def job_label(job):
    return f"J{job+1}"


def describe(pair):
    m = pair["machine"] + 1
    j, k = map(job_label, pair["jobs"])
    return f"同じ機械M{m}で、個体Aは {j} → {k}、個体Bは {k} → {j} の順に処理した。"


def render_section(ui, folder=None):
    if folder is None:
        saved = latest_file(OUTPUT, "gantt_example", "example.json")
        if not saved.is_file():
            return ""
        folder = saved.parent
    d = ui.json(relative(folder / "example.json"))
    h, random = (d["methods"][m] for m in METHODS)
    example_rows = []
    for method, label in METHODS.items():
        pair = d["methods"][method]
        a,b = pair["individuals"]
        example_rows.append((label, f'{pair["entropy"]:.5f}', f'{pair["mean_distance"]:.2f}', pair["differences"],
                             f'{a["id"]+1} ／ {b["id"]+1}', f'{a["makespan"]} ／ {b["makespan"]}'))
    return f"""<section id="gantt-example"><h2>ガントチャートで見る「順序が違う1対」</h2>
<p>{d['problem']}（20ジョブ・15機械）の第{d['generation']:,}世代から、全対H選抜の集団Hが{h['entropy']:.5f}だった実例を取り出した。
横軸は時刻、帯の長さは処理時間。上下の段は同じ世代に共存した別々の工程表である。</p>
{ui.figure(describe(h),relative(folder/"entropy4_detail.png"))}
<p><strong>{describe(h)}</strong> この逆転を1対と数える。同じ機械で開始時刻がずれても、2つのジョブの前後関係が同じなら不一致は0対。
この2個体では、全15機械の{h['total_pairs']:,}対のうち<strong>{h['differences']}対</strong>で順序が逆だった。</p>
<h3>同じ2個体の工程表全体</h3>
{ui.figure("同じ時刻軸で全15機械を比較。色付きの2つのジョブと、拡大した機械の行を対応させて読める。",relative(folder/"entropy4_full.png"))}
<details><summary>同じseedのランダム選抜でも逆転例を見る</summary>
{ui.figure(describe(random),relative(folder/"random4_detail.png"))}
<p>同順位帯ランダムの40個体から同じ基準で選んだ2個体では、{random['total_pairs']:,}対のうち{random['differences']}対で順序が異なった。</p></details>
<h3>どの試行と個体を示したか</h3>
{ui.table(("選抜方法","40個体のH","780組の平均不一致対数","図の2個体の不一致対数","個体番号 A ／ B","メイクスパン A ／ B"),example_rows)}
<p class="note">前の分析の8問平均H（{d['pooled_h']:.5f}）に全対H選抜が最も近いta20jsのseedを、15個から選んだ（seed {d['seed']}）。両方式で同じseedを使い、各集団の780組から、その集団の平均不一致対数に最も近い2個体を選んだ。同点なら個体番号順。拡大する1対は両工程表で処理順が隣接するものを優先した。Hは40個体から計算し、図の不一致対数は選んだ2個体で数えた。</p>
<p class="links">{ui.download("図の4個体の工程時刻を保存（CSV、番号は1始まり）",relative(folder/"operations.csv"))}</p>
{ui.links([("再生した2集団の全工程表",relative(OBSERVED)),("全240試行の票数と不一致率",relative(VOTES))])}
</section>"""


def main(argv=None):
    parser = JapaneseArgumentParser(description="保存した実集団の工程表を比較するガントチャートを作成します。")
    parser.add_argument("--open", action="store_true", help="ガントチャートをブラウザーで開く")
    args = parser.parse_args(argv)
    if __package__:
        from . import research_overview as overview
        from .gantt_example_plots import plot_example
    else:
        import research_overview as overview
        from gantt_example_plots import plot_example
    try:
        example = select_examples(read(OBSERVED))
        with dated_report(OUTPUT, "gantt_example", first_export=False) as (stage, target):
            (stage/"example.json").write_text(json.dumps(example, ensure_ascii=False), encoding="utf-8")
            with (stage/"operations.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(("method","individual","individual_id","job","step","machine","start","end"))
                for method,pair in example["methods"].items():
                    for letter,person in zip(("A","B"),pair["individuals"]):
                        for op in person["operations"]:
                            writer.writerow((method,letter,person["id"]+1,op["job"]+1,op["operation"]+1,
                                             op["machine"]+1,op["start"],op["end"]))
            plot_example(stage, example)
            body = render_section(overview.Report(), stage)
            css = (HERE/"research_overview.css").read_text(encoding="utf-8")
            js = (HERE/"research_overview.js").read_text(encoding="utf-8")
            page = ('<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<title>ガントチャートで見る機械順序の違い</title><style>'+css+'</style></head><body>'
                    '<main class="wrap">'+body+'</main>'+overview.ZOOM_DIALOG+'<script>'+js+'</script></body></html>')
            (stage/"index.html").write_text(overview.for_directory(page,target), encoding="utf-8")
        overview.publish()
        print(f"ガントチャート：{target / 'index.html'}")
        if args.open:
            webbrowser.open((target/"index.html").as_uri())
    except (OSError,KeyError,ValueError) as error:
        print(f"ガントチャートを作成できませんでした。{format_error(error)}",file=sys.stderr)
        return 1
    return 0

