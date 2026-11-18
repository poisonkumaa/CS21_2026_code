"use strict";
(() => {
  const report = JSON.parse(document.getElementById("report-data").textContent);
  const names = {ga:"GA",ga_periodic_sa:"Periodic SA",ga_entropy_sa:"Entropy SA"};
  const colors = {ga:"#2878b5",ga_periodic_sa:"#e58a2b",ga_entropy_sa:"#32965c"};
  const methods = Object.keys(names);
  const expSelect = document.getElementById("experiment");
  const difficultySelect = document.getElementById("difficulty");
  const instanceSelect = document.getElementById("instance");
  const summary = document.getElementById("summary");
  const gallery = document.getElementById("gallery");
  let view = "benchmark";
  const el = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const number = (x, digits=3) => Number.isFinite(x) ? x.toLocaleString("en-US",{minimumFractionDigits:digits,maximumFractionDigits:digits}) : "—";
  const option = (value,text) => {const node=el("option",text);node.value=value;return node;};
  for (const experiment of report.experiments) {
    const budget=experiment.analysis?.budget?.label;
    expSelect.append(option(experiment.id,budget?`${experiment.label} — ${budget}`:experiment.label));
  }
  const selectedExperiment = () => report.experiments.find(exp=>exp.id===expSelect.value);
  const selectedAnalysis = exp => difficultySelect.value==="all"?exp.analysis:exp.difficulty?.groups[difficultySelect.value]?.analysis;
  const instanceDifficulty = (exp,name) => exp.difficulty?.by_instance[name]?.difficulty || "unknown";
  const difficultyLabel = id => id==="unknown"?"未分類":id;
  const addCell = (row,text,header=false,className) => row.append(el(header?"th":"td",text,className));
  const referenceName = ref => ref?.kind === "optimal" ? "最適値（証明済み）" : ref?.kind === "best_known" ? "既知最良値（最適性は未証明）" : "記録された参照値";
  function renderBenchmark(exp,details) {
    const comparison=exp.benchmark;
    const row=comparison?.instances.find(item=>item.instance===instanceSelect.value);
    if(!row)return;
    const ref=row.reference;
    const target=el("div",undefined,"benchmark-reference");
    const heading=el("div");
    heading.append(el("p",`${row.instance} / 公開ベンチマークの基準`,"eyebrow"));
    heading.append(el("h2",ref?referenceName(ref):"参照値なし"));
    heading.append(el("p",`公開分類: ${difficultyLabel(instanceDifficulty(exp,row.instance))}`,"muted"));
    const score=el("div",ref?number(ref.value,0):"—","target-score");
    score.append(el("span","makespan","unit"));
    heading.append(score);
    const explanation=el("div",undefined,"benchmark-explanation");
    explanation.append(el("p","makespanは全工程が完了する時刻です。小さいほど良い結果になります。"));
    if(ref?.kind==="optimal") {
      explanation.append(el("p","この基準値より良い解は存在しないと証明されています。最適値と一致すれば最適解です。"));
    } else if(ref?.kind==="best_known") {
      explanation.append(el("p","公開記録にある最小の実行可能解です。さらに良い解が存在する可能性があり、最適値とは限りません。"));
    } else if(!ref) {
      explanation.append(el("p","この実験に保存された基準値がないため、超過率・到達回数は表示しません。"));
    }
    if(Number.isFinite(ref?.lower_bound)&&Number.isFinite(ref?.upper_bound)) {
      explanation.append(el("p",`公開記録の下界 ${number(ref.lower_bound,0)} / 上界 ${number(ref.upper_bound,0)}`,"muted"));
    }
    if(ref?.source)explanation.append(el("p",`比較元: ${ref.source}（実験時に保存された値）`,"muted"));
    target.append(heading,explanation);summary.append(target);
    const wrap=el("div",undefined,"table-wrap"),table=el("table");
    table.append(el("caption",`${row.instance}：各手法 ${row.seed_count} seedの結果と公開基準値の比較`));
    const thead=el("thead"),tr=el("tr");
    const reachLabel=ref?.kind==="optimal"?"最適値に一致":"参照値以下に到達";
    ["手法","平均makespan","最良makespan","平均の超過率","最良の超過率",reachLabel].forEach(text=>addCell(tr,text,true));
    thead.append(tr);table.append(thead);
    const body=el("tbody");
    for(const method of methods) {
      const stats=row.methods[method];if(!stats)continue;
      const cells=el("tr");
      addCell(cells,names[method]);addCell(cells,number(stats.mean_makespan,2));addCell(cells,number(stats.best_makespan,0));
      addCell(cells,Number.isFinite(stats.mean_gap_percent)?`${number(stats.mean_gap_percent)} %`:"—");
      addCell(cells,Number.isFinite(stats.best_gap_percent)?`${number(stats.best_gap_percent)} %`:"—");
      const hits=ref?.kind==="optimal"?stats.equal_reference_count:stats.at_or_better_count;
      addCell(cells,Number.isFinite(hits)?`${hits} / ${stats.seed_count} 回 (${number(100*hits/stats.seed_count,1)}%)`:"—");
      body.append(cells);
    }
    table.append(body);wrap.append(table);details.append(wrap);
    const formula=el("p","超過率（Gap）= 100 × (自分たちのmakespan − 公開基準値) / 公開基準値。0%は基準値と一致、5%は基準値より5%長いことを示します。","benchmark-formula");
    details.append(formula);
    if(ref?.kind==="best_known")details.append(el("p","既知最良値との差は、真の最適値との差とは限りません。","muted"));
    details.append(el("p","最良値は全seedのうち最小の値、平均値は全seedの平均です。公開基準値は解の品質の目標であり、同じ計算時間での他ソルバーとの速度比較を意味しません。","muted"));
    for(const warning of comparison.warnings||[])details.append(el("p",warning,"warning"));
  }
  function renderSummary(exp) {
    summary.replaceChildren();
    const details=document.getElementById("detail-table");details.replaceChildren();
    if(view==="benchmark") {renderBenchmark(exp,details);return;}
    if (view !== "overview" || !exp.analysis) return;
    const analysis = selectedAnalysis(exp);
    if(!analysis?.instances.length)return;
    const metrics = el("div",undefined,"metrics");
    for (const method of methods) {
      const stats = analysis.overall.methods[method];
      const card = el("article",undefined,"metric");
      const title = el("h2");
      const dot = el("span",undefined,"dot");dot.style.background=colors[method];
      title.append(dot,document.createTextNode(names[method]));
      const value = el("div",number(stats.macro_mean_gap_percent),"value");
      value.append(el("span","%","unit"));
      card.append(title,value,el("p",`公開基準値からの平均超過率 · ${analysis.overall.referenced_instance_count} 問題を等重み`));
      card.append(el("p",`平均探索時間 ${number(stats.macro_mean_elapsed_seconds,4)} s`));
      metrics.append(card);
    }
    summary.append(metrics);
    const wrap = el("div",undefined,"table-wrap"), table=el("table");
    table.append(el("caption","問題別の平均Gap（%）／小さいほど良い・太字は同率を含む最良平均"));
    const head=el("thead"), row=el("tr");
    ["問題","公開分類","参照値","対応seed数",...methods.map(m=>names[m])].forEach(x=>addCell(row,x,true));
    head.append(row);table.append(head);
    const body=el("tbody");
    for (const item of analysis.instances) {
      const tr=el("tr");
      addCell(tr,item.instance);addCell(tr,difficultyLabel(instanceDifficulty(exp,item.instance)));addCell(tr,item.reference?`${item.reference.value} / ${referenceName(item.reference)}`:"参照値なし");
      addCell(tr,String(item.seed_count));
      for (const method of methods) addCell(tr,number(item.methods[method].mean_gap_percent),false,item.mean_winners.includes(method)?"best":undefined);
      body.append(tr);
    }
    table.append(body);wrap.append(table);details.append(wrap);
  }
  function renderQuality(exp) {
    const container=document.getElementById("quality");container.replaceChildren();
    container.append(el("p",`入力: ${exp.source_directory}`));
    if(exp.difficulty) {
      const d=exp.difficulty;
      container.append(el("p",`難易度分類の出典: ${d.source?.path||"不明"}。${d.source_type==="archived"?"実験時に保存された分類を使用。":"既存実験に対して可視化時に分類を付与。元の実験記録は変更していません。"}`));
      container.append(el("p","分類は参照ソルバーが最適性を証明するまでの時間に基づき、自作GAにとっての難しさと一致するとは限りません。closed/openは解決状況を含む分類で、単純な難易度順ではありません。"));
      const definitions=el("ul");
      for(const category of d.categories)definitions.append(el("li",`${difficultyLabel(category.id)}: ${category.description}`));
      container.append(definitions);
      for(const warning of d.warnings||[])container.append(el("p",warning,"warning"));
    }
    if (exp.analysis) {
      const q=exp.analysis.quality;
      container.append(el("p",`採用: ${q.complete_triplets} / ${q.expected_triplets} 組（1組 = 同一問題・seedの3手法）。失敗ファイル: ${q.failed_files}、重複キー: ${q.duplicates.length}、除外組: ${q.excluded_triplets.length}。`));
      container.append(el("p","予算・設定・入力・実行バイナリの整合を確認し、3手法がそろった組だけを比較しています。参照値は実験時に保存されたmanifestから読み込みます。異なる実験の結果は混合しません。"));
      if (q.excluded_triplets.length || q.unidentified_files.length || q.unexpected_runs.length) {
        container.append(el("pre",JSON.stringify({excluded_triplets:q.excluded_triplets,unidentified_files:q.unidentified_files,unexpected_runs:q.unexpected_runs},null,2)));
      }
    } else {
      container.append(el("p","単一の結果JSONを表示しています。手法間の統計比較はありません。保存されたスケジュールの整合性を確認しています。"));
    }
    const notes=[
      "Gap = 100 × (makespan / 参照値 − 1)。最適値と既知最良値の区別は問題別の表に記載しています。参照値のない問題にGapを補いません。",
      "改善推移の線は対応seedの中央値、帯は25–75パーセンタイルです。記録点の間は直前の観測値を使い、全表示手法・seedが観測された共通区間を表示します。改善が実際に起きた時刻はログ間隔の範囲で不明です。",
      "エントロピーとガントチャートは手法ごとの代表試行です。既定では最小makespan、同率なら最小seedを選びます。平均的な挙動を表すとは限りません。--seed 指定時はそのseedを表示します。",
      "SAの印はhistoryに記録された適用点のみです。log_intervalで省略された適用点は復元しません。entropy=nullは未計測として線を途切れさせます。閾値だけでSAの発動は決まらず、停滞・適用間隔も条件です。",
      "標準偏差・四分位範囲は試行のばらつきです。信頼区間や有意差・同等性の検定結果ではありません。同じseedでも手法ごとに乱数の消費は異なります。"
    ];
    const list=el("ul");notes.forEach(text=>list.append(el("li",text)));container.append(list);
    for (const warning of exp.warnings || []) container.append(el("p",warning,"warning"));
    for (const warning of exp.benchmark?.warnings || []) container.append(el("p",warning,"warning"));
  }
  function render() {
    const exp=selectedExperiment();if(!exp)return;
    instanceSelect.disabled=view==="overview" || !instanceSelect.options.length;
    document.querySelectorAll("[data-view]").forEach(button=>button.setAttribute("aria-pressed",String(button.dataset.view===view)));
    const selected=selectedAnalysis(exp);
    const matched=exp.analysis?`${selected?.instances.reduce((sum,item)=>sum+item.seed_count,0)||0} 組の対応seed / ${selected?.overall.included_instance_count||0} 問題（${difficultySelect.value==="all"?"全分類":difficultyLabel(difficultySelect.value)}）`:"単一試行";
    document.getElementById("selection-note").textContent=matched;
    const notes={
      benchmark:"公開ベンチマークの最適値・既知最良値を目標として、保存された自分たちの結果を比較します。問題を切り替えると基準値・グラフ・数値表が連動します。",
      overview:difficultySelect.value==="all"
        ?"難易度別比較ではtoy・easy・medium・hardごとに、問題別の平均Gapを等重みで平均します。各群の集計問題数を表示し、データのない分類は0%にしません。続く全体比較・問題別比較には全分類を含みます。対象問題での結果であり、分類全体への一般的な優越を示すものではありません。"
        :"選択した難易度の問題だけを対象に、問題別の平均Gapを等重みで平均し直します。各問題では採用した全対応seedを使います。少数の対象問題から分類全体の優劣は判断できません。",
      convergence:"評価回数と探索時間の両方で改善を比較します。線は中央値、帯は四分位範囲（IQR）です。--seed はこの集計には適用しません。",
      entropy:"各手法の代表試行の多様性を表示します。凡例にseed、図の説明に選択基準を記載しています。",
      schedule:"各手法の代表試行の最良スケジュールです。横軸は時刻、縦軸は機械、色はジョブ。表示番号は1から始まります。"
    };
    document.getElementById("view-note").textContent=notes[view];
    renderSummary(exp);renderQuality(exp);gallery.replaceChildren();
    const assets=report.assets.filter(a=>a.experiment===exp.id&&a.kind===view&&(view==="overview"?(a.difficulty||"all")===difficultySelect.value:a.instance===instanceSelect.value));
    for (const asset of assets) {
      const figure=el("figure",undefined,"figure"),header=el("header"),links=el("div",undefined,"exports");
      header.append(el("h2",asset.title));
      for (const format of ["png","svg"]) {const a=el("a",`${format.toUpperCase()} ↓`);a.href=asset[format];a.download="";links.append(a);}
      header.append(links);figure.append(header);
      const image=el("img");image.src=asset.png;image.alt=asset.title;image.loading="lazy";image.decoding="async";
      figure.append(image,el("figcaption",asset.caption));gallery.append(figure);
    }
    if(!assets.length)gallery.append(el("p",selected?.instances.length===0?"この難易度で採用できる結果はありません。未実験、または比較条件を満たす試行がない分類です。":view==="benchmark"?"この条件には比較に使える公開基準値がありません。":"この条件で表示できる図はありません。集計対象・読み方・除外理由を確認してください。","empty"));
  }
  function changeDifficulty() {
    const exp=selectedExperiment(),previous=instanceSelect.value;
    const names=exp.detail_instances.filter(name=>difficultySelect.value==="all"||instanceDifficulty(exp,name)===difficultySelect.value);
    instanceSelect.replaceChildren();names.forEach(name=>instanceSelect.append(option(name,name)));
    if(names.includes(previous))instanceSelect.value=previous;
    render();
  }
  function changeExperiment() {
    const exp=selectedExperiment(),previous=difficultySelect.value;
    difficultySelect.replaceChildren(option("all","すべて"));
    for(const category of exp.difficulty?.categories||[]) {
      const count=exp.difficulty.groups[category.id]?.instance_count||0;
      difficultySelect.append(option(category.id,`${difficultyLabel(category.id)} (${count}問)`));
    }
    if([...difficultySelect.options].some(item=>item.value===previous))difficultySelect.value=previous;
    const overview=document.querySelector('[data-view="overview"]');overview.disabled=!exp.analysis;
    const benchmark=document.querySelector('[data-view="benchmark"]');benchmark.disabled=!exp.benchmark;
    if(!exp.analysis&&(view==="overview"||view==="benchmark"))view="convergence";
    changeDifficulty();
  }
  expSelect.addEventListener("change",changeExperiment);
  difficultySelect.addEventListener("change",changeDifficulty);
  instanceSelect.addEventListener("change",render);
  document.querySelectorAll("[data-view]").forEach(button=>button.addEventListener("click",()=>{view=button.dataset.view;render();}));
  changeExperiment();
})();
