"""観測付きの子を原本に対応付け、問題・seed単位の比較を保存する。"""
import argparse
import csv
import statistics as st
from pathlib import Path

import numpy as np
from run import OUT, ROOT, SEEDS, fingerprint, read, sha, write

STANDARD=OUT.parent/"all_pairs_extension"
DOC=ROOT/"docs/research_records/2026-11-25/offspring"
METHODS=("entropy4","random4")
GROUPS=["全子","交叉あり","交叉なし","帯選抜枠の親あり","帯選抜枠の親なし",*[f"評価第{i}四分位" for i in range(1,5)]]
FIELDS={"child_gap":"子の出生時Gap","parent_gap":"良い方の親のGap","cost":"子Gap − 良い方の親Gap",
        "better":"良い方の親を超えた子率","beats_start":"世代開始最良を超えた子率",
        "record":"全探索記録を更新した子率","band_involved":"順位帯3枠の親が関与した子率",
        "elite_involved":"コピー4枠の親が関与した子率","crossed":"交叉を適用した子率",
        "top_child_gap":"各世代の最良子の平均Gap","band_parents":"全親枠に占める順位帯3枠の親率",
        "sa_elite":"全親枠に占めるSA改良済みコピー枠の親率"}

def include(row,scope):
    if scope=="全子": return True
    if scope=="交叉あり": return row["crossed"]
    if scope=="交叉なし": return not row["crossed"]
    if scope=="帯選抜枠の親あり": return row["parent_group"]==2
    if scope=="帯選抜枠の親なし": return row["parent_group"]!=2
    return scope==f"評価第{row['phase']}四分位"

def metrics(ob,ref,scope):
    rows=[r for r in ob["bins"] if include(r,scope)]
    def total(k): return sum(r[k] for r in rows)
    n=total("children")
    if n<=0: raise ValueError(f"出生数が0です：{scope}")
    def gap(ms): return 100*(ms/ref-1)
    m=dict(child_gap=gap(total("child_sum")/n),parent_gap=gap(total("better_parent_sum")/n),
           cost=100*(total("child_sum")-total("better_parent_sum"))/(n*ref),
           better=100*total("beats_parent")/n,beats_start=100*total("beats_generation_start")/n,
           record=100*total("beats_incumbent")/n,
           band_involved=100*sum(r["children"] for r in rows if r["parent_group"]==2)/n,
           elite_involved=100*sum(r["children"] for r in rows if r["parent_group"]!=0)/n,
           crossed=100*sum(r["children"] for r in rows if r["crossed"])/n,
           band_parents=100*total("band_slots")/total("parent_slots"),
           sa_elite=100*total("sa_refined_elite_slots")/total("parent_slots"))
    if scope=="全子": m["top_child_gap"]=gap(ob["best_child_sum"]/ob["full_broods"])
    return m

def csv_write(file,rows):
    with file.open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)

def main(obs,std,docs):
    obs_manifest=read(obs/"manifest.json")
    baseline=read(std/"manifest.json")
    runs={(Path(t["instance"]).stem,t["seed"],t["variant"]):t for t in baseline["trial_plan"]}
    refs=obs_manifest["references"]
    names=list(refs)
    if len(names)!=8 or len(obs_manifest["trial_plan"])!=80: raise ValueError("予定件数が異なります。")
    if obs_manifest["standard_binary_sha256"]!=baseline["executable"]["sha256"]: raise ValueError("標準実行ファイルが異なります。")
    data={};checks=[]; scan=[]; raw_counts={mode:0 for mode in METHODS}
    for plan in obs_manifest["trial_plan"]:
        file=obs/(plan["id"]+".json");row=read(file)
        key=name,seed,method=row["name"],row["seed"],row["variant"]
        base_id=runs[key]["run_id"]; raw_path=std/"raw"/(base_id+".json")
        ref=refs[name]
        if ref!=baseline["references"][name]["value"] or not raw_path.exists():
            raise ValueError(f"原本か最適値を確認できません：{key}")
        raw=read(raw_path); original=read(std/(base_id+".json"))
        if sha(raw_path)!=original["run_metadata"]["raw_sha256"] or not original["validation"]["independent_schedule_check"]:
            raise ValueError(f"原本のハッシュか最終工程表の検査が不一致です：{key}")
        if row["base_trajectory_sha256"]!=fingerprint(raw) or key in data:
            raise ValueError(f"観測の有無で探索記録が一致しません：{key}")
        if [row["budget"][k] for k in ("evaluations","ga_evaluations","sa_evaluations","sa_calls")] != [100001,64401,35600,178]:
            raise ValueError(f"評価配分が不一致です：{key}")
        ob=row["observation"]
        n=sum(v["children"] for v in ob["bins"])
        if ob["full_broods"]!=n//36 or n!=64361 or len(ob["bins"])!=24: raise ValueError(f"出生数・区分数が不正です：{key}")
        raw_counts[method]+=n
        checks.append(dict(instance=name,seed=seed,method=method,observed=plan["id"],original=base_id,
                           original_sha256=sha(raw_path),trajectory_sha256=row["base_trajectory_sha256"],observed_sha256=sha(file),
                           n_children=n,complete_broods=ob["full_broods"],compute_seconds=row["budget"]["elapsed_seconds"],
                           process_seconds=row["process_seconds"]))
        data[key]={s:metrics(ob,ref,s) for s in GROUPS}
        for b in ob["bins"]: scan.append(dict(instance=name,seed=seed,method=method,optimal=ref,**b))
    if len(data)!=80: raise ValueError("対応する80試行を取り込めません。")
    rng=np.random.default_rng(2026112502)
    # 問題ごとにseed対応差を再標本化。各指標で共通の抽選表を使う。
    ix=rng.integers(0,len(SEEDS),size=(20000,len(names),len(SEEDS)))
    methods_tables=[]; summaries={}; problem_means=[]
    for group in GROUPS:
        available=data[names[0],SEEDS[0],METHODS[0]][group].keys()
        summaries[group]={}
        for metric in available:
            h=np.asarray([[data[name,s,"entropy4"][group][metric] for s in SEEDS] for name in names])
            r=np.asarray([[data[name,s,"random4"][group][metric] for s in SEEDS] for name in names])
            d=h-r; draws=d[np.arange(len(names))[None,:,None],ix].mean(axis=(1,2))
            lo,hi=np.quantile(draws,[.025,.975])
            summaries[group][metric]=dict(H=float(h.mean()),random=float(r.mean()),diff=float(d.mean()),ci=[float(lo),float(hi)])
            for i,name in enumerate(names):
                problem_means.append(dict(instance=name,scope=group,metric=metric,H=float(h[i].mean()),
                                     random=float(r[i].mean()),diff=float(d[i].mean())))
                for j,s in enumerate(SEEDS):
                    methods_tables.append(dict(instance=name,seed=s,scope=group,metric=metric,H=h[i,j],random=r[i,j],diff=d[i,j]))
    elapsed={m:[row["compute_seconds"] for row in checks if row["method"]==m] for m in METHODS}
    timing=read(obs/"timing.json")
    docs.mkdir(parents=True,exist_ok=False)
    csv_write(docs/"paired_birth_metrics.csv",methods_tables)
    csv_write(docs/"by_instance.csv",problem_means)
    csv_write(docs/"birth_counts.csv",scan)
    csv_write(docs/"replay_verification.csv",checks)
    result=dict(measure_names=FIELDS,n_runs=len(data),raw_counts=raw_counts,equal_problem_weight_effects=summaries,
                bootstrap=dict(resamples=20000,seed=2026112502,unit="各問題内の対応seed",fixed_instances=names),
                timing=dict(**timing,total_compute_seconds=sum(map(sum,elapsed.values())),
                            mean_compute_seconds={m:st.mean(v) for m,v in elapsed.items()}))
    write(docs/"summary.json",result)
    def num(x): return f"{x:.3f}"
    def delta(a): return f"{a['diff']:+.3f}"
    all_=summaries["全子"]
    text=["# 全対H選抜の世代交代型GA＋SAで、どんな子が生まれたか",
          "",f"追加8問×新規5 seedの40対応組を、H選抜／同順位帯無作為の両方で再生した。各方式の出生を{raw_counts['entropy4']:,}件ずつ観測した。全80回で、観測を外した標準実行と時刻・環境を除く出力が一致した。",
          "",
          f"全対Hの子全体の平均出生時Gap差は {delta(all_['child_gap'])}ポイントで、95%区間はゼロを含んだ。一方、良い方の親を厳密に上回った子の率はH {num(all_['better']['H'])}%、無作為 {num(all_['better']['random'])}%で、8問すべてでHが高かった。36子のうち最良の子で見ると、平均Gap差は {delta(all_['top_child_gap'])}ポイントだった。よい出生が増える一方で、子が良い方の親から平均でどれだけ悪化するかもHの方が大きかった（差 {delta(all_['cost'])}ポイント）。",
          "","## 子と親の比較","",
          "親は現在の40個体から3者トーナメントで選ぶ。各世代で4個体をコピーし36個体を新しく生成する。作った子を評価した後、10世代ごとに集団最良へSAをかける。したがって出生時の比較には、その子を生成した世代のSAの改善量は入らない。過去のSAに改良された解は親になり得る。",
          "","| 指標（%） | H | 無作為 | H − 無作為（ポイント） | 対応差の95%区間 |","|---|---:|---:|---:|---:|"]
    order=["parent_gap","child_gap","cost","better","top_child_gap","beats_start","record","elite_involved","band_involved","band_parents","sa_elite","crossed"]
    for k in order:
        a=all_[k]; lo,hi=a["ci"]
        text.append(f"| {FIELDS[k]} | {num(a['H'])} | {num(a['random'])} | {delta(a)} | [{lo:+.3f}, {hi:+.3f}] |")
    text+=["","Gapは公開最適値を分母とした超過率。交叉では2親のよい方を、交叉なしなら唯一の親を比較相手にした。クローンと同点を出生の母数に含めた。世代最良子の指標だけは36子が揃った1,787世代の平均。他は最終の部分世代29子も含めて計64,361子／試行。4枠のコピーは前世代から継承された親を示し、順位帯3枠はその部分集合（最良の固定保存枠を除く）。コピー枠に由来するSA改善個体を含む。",
           "","## 問題別の対応差（H − 無作為、ポイント）","","| 問題 | 親Gap | 子Gap | 世代最良子Gap | 良い方の親を超えた子率 |","|---|---:|---:|---:|---:|"]
    for name in names:
        eff={x["metric"]:x["diff"] for x in problem_means if x["instance"]==name and x["scope"]=="全子"}
        text.append(f"| {name} | {eff['parent_gap']:+.3f} | {eff['child_gap']:+.3f} | {eff['top_child_gap']:+.3f} | {eff['better']:+.3f} |")
    text+=["","## 親の由来・時期別の対応差（ポイント）","","| 対象 | 子Gap | 親Gap | 子Gap − 親Gap | 良い方の親を超えた子率 |","|---|---:|---:|---:|---:|"]
    for group in GROUPS[1:]:
        table=summaries[group]
        text.append("| "+group+" | "+" | ".join(delta(table[k]) for k in ("child_gap","parent_gap","cost","better"))+" |")
    text+=["","## 比較単位・時間・再現","",
           "各試行の子を集約し、同一問題・seedで対応を取った。問題内の5 seedを平均し、8問を等重みで平均した。区間は8問を固定し、各問題内で5個のH対無作為のペアを復元抽出したパーセンタイル・ブートストラップ（20,000回、2.5%・97.5%、乱数2026112502）。多数の機構指標を探索的に観測しており、区間は個別の指標ごとで多重比較補正はしていない。良い子の絶対スコアと、親との比較で厳密に改善した頻度は異なる。選抜は後続の親集団自体を変えるため、帯親ありに絞った集計から個々の親を選んだ純粋な因果効果は推定できない。",
           "",f"観測記録付きの探索時間は1試行平均でH {st.mean(elapsed['entropy4']):.3f}秒、無作為 {st.mean(elapsed['random4']):.3f}秒。80試行の探索時間合計 {sum(map(sum,elapsed.values())):.1f}秒、{timing['workers']}並列のバッチ実時間 {timing['wall_seconds']:.1f}秒。他のバッチも同時に実行したため固定時間の性能比較には使わない。出生観測の80回は同じ標準版80試行を再生した追加作業であり、新しい80性能標本には数えない。",
           "","[事前計画](../../../../configs/2026-11-25_offspring/protocol.md)・[観測実験の条件](../../../../results/research_records/2026-11-25/offspring/manifest.json)・[観測コード](../../../../scripts/nov25_offspring/birth_observer.hpp)・[問題・seed別効果](paired_birth_metrics.csv)・[区分別カウンタ](birth_counts.csv)・[原本照合](replay_verification.csv)・[集計JSON](summary.json)",
           "",'''再実行例（研究ルートから）。各出力には未使用のフォルダ名を指定する。''',"","\x60\x60\x60powershell",
           "python scripts/nov25_offspring/build.py --dest build/offspring_rerun",
           "python scripts/nov25_offspring/run.py --build build/offspring_rerun --output results/offspring_rerun --workers 3",
           "python scripts/nov25_offspring/analyze.py --source results/offspring_rerun --docs docs/offspring_rerun",
           "\x60\x60\x60",""]
    with (docs/"results.md").open("x",encoding="utf-8") as f: f.write("\n".join(text))
    print("80再生を照合し、親と子の比較を保存しました。",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=OUT);p.add_argument("--standard",type=Path,default=STANDARD)
    p.add_argument("--docs",type=Path,default=DOC)
    a=p.parse_args();main(a.source.resolve(),a.standard.resolve(),a.docs.resolve())
