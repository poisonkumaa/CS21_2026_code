import fs from "node:fs/promises";
import path from "node:path";
import {fileURLToPath} from "node:url";
import {Workbook, SpreadsheetFile} from "file:///C:/Users/dokuk/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs";

const here=path.dirname(fileURLToPath(import.meta.url));
const data=JSON.parse(await fs.readFile(path.join(here,"inputs.json"),"utf8"));
const wb=Workbook.create();
const main=wb.worksheets.add("発表用");
const raw=wb.worksheets.add("試行別");
const curve=wb.worksheets.add("評価推移");
const font="Yu Gothic",navy="#183956",green="#24654D",blue="#1764A0",grey="#626A72",ink="#243549";
const pct="0.000%",pp='+0.000;-0.000;0.000';
const letters="ABCDEFGHIJKLMNOP";
const q=(s,r)=>s.getRange(r);
function frame(s,last,widths){
  s.showGridLines=false;
  const all=q(s,last);
  all.format.font={name:font,size:10,color:ink};
  all.format.rowHeightPx=24;
  all.format.verticalAlignment="center";
  widths.forEach((width,i)=>q(s,letters[i]+"1").format.columnWidthPx=width);
}
function band(s,addr,t,fill=navy,size=14){
  const r=q(s,addr);r.merge();r.values=[[t]];
  r.format.fill=fill;r.format.font={name:font,bold:true,size,color:"#FFFFFF"};r.format.rowHeightPx=34;
}
function note(s,addr,t){
  const r=q(s,addr);r.merge();r.values=[[t]];
  r.format.font={name:font,size:10,color:"#344F66"};
}
function heads(s,addr,row,hi=35){
  const r=q(s,addr);r.values=[row];r.format.fill="#D8E4EF";
  r.format.font={name:font,bold:true,size:10,color:navy};r.format.horizontalAlignment="center";
  r.format.wrapText=true;r.format.rowHeightPx=hi;
}
function tint(s,r,color){
  q(s,r).format.fill=color;
}
const ordered=data.observations;
if(ordered.length!==120||data.names.length!==8)throw Error("120対応組を構成できません。");
frame(raw,"A1:P126",[70,83,118,90,97,97,103,96,96,97,103,106,97,97,97,75]);
band(raw,"A1:P1","試行別の最良メイクスパンとGap");
note(raw,"A2:P2","追加8問 × seed 2026113000～2026113014。1行が5方式に共通する問題・seed。差は単独SAからGA＋SA（全対H選抜）を引いたポイント。");
note(raw,"A3:P3","出典　11月26日 standalone_sa_100k ／ 11月25日 all_pairs_extension・ga_only_factorial。試行ID・原本の照合結果は同梱のCSV・報告書に収録。");
band(raw,"A5:D5","試行条件",navy,11);band(raw,"E5:I5","最良メイクスパン",navy,11);band(raw,"J5:N5","既知最適値からのGap",navy,11);band(raw,"O5:P5","SA 対 H併用",navy,11);
heads(raw,"A6:P6",["難易度","問題","seed","公開最適値","単独SA","GA＋SA\n全対H","GA＋SA\n無作為","GAのみ\n全対H","GAのみ\n無作為","単独SA","GA＋SA\n全対H","GA＋SA\n無作為","GAのみ\n全対H","GAのみ\n無作為","対応差\n（pt）","SA勝敗"]);
q(raw,"A7:I126").values=ordered.map(r=>[r.difficulty,r.problem,r.seed,r.optimum,...r.scores]);
q(raw,"J7:P126").formulas=ordered.map((v,i)=>{
  const n=i+7;
  return [..."EFGHI"].map(c=>"=("+c+n+"-$D"+n+")/$D"+n).concat(["=100*(J"+n+"-K"+n+")",'=IF(E'+n+'<F'+n+',"勝",IF(E'+n+'=F'+n+',"分","敗"))']);
});
q(raw,"J7:N126").format.numberFormat=pct;q(raw,"O7:O126").format.numberFormat=pp;
q(raw,"D7:I126").format.numberFormat="#,##0";
raw.freezePanes.freezeRows(6);

frame(main,"A1:I43",[78,100,119,137,143,121,82,74,82]);
band(main,"A1:I1","10万評価の最終解品質　単独SAとGA＋SA");
note(main,"A2:I2","8問 × 15 seed ／ 初期化を含む総評価数は各100,001回。値は既知最適値からの平均Gapで、小さいほど良い。");
note(main,"A3:I3","GA＋SAでは最良1個体を保持し、残る3個体を同じ順位帯から全対Hまたは無作為で選抜。SAは両方式とも178回。");
heads(main,"A5:I5",["難易度","問題","単独SA","GA＋SA\n全対H選抜","GA＋SA\n同帯ランダム","単独SA − H併用\n（ポイント）","SA勝","引分","SA敗"],44);
const rawRange=col=>"'試行別'!$"+col+"$7:$"+col+"$126";
for(let i=0;i<8;i++){
  const row=i+8,n=data.names[i],rec=ordered.find(r=>r.problem===n);
  q(main,"A"+row+":B"+row).values=[[rec.difficulty,n]];
  q(main,"C"+row+":I"+row).formulas=[["J","K","L"].map(c=>"=AVERAGEIF("+rawRange("B")+",$B"+row+","+rawRange(c)+")")
    .concat(["=100*(C"+row+"-D"+row+")",...["勝","分","敗"].map(v=>'=COUNTIFS('+rawRange("B")+',$B'+row+','+rawRange("P")+',"' + v + '")')])];
  if(i%2===0)tint(main,"A"+row+":I"+row,"#F1F5F9");
}
q(main,"A6:B6").values=[["全体","8問平均"]];
q(main,"C6:I6").formulas=[[..."CDE"].map(c=>"=AVERAGE("+c+"8:"+c+"15)").concat(["=100*(C6-D6)","=SUM(G8:G15)","=SUM(H8:H15)","=SUM(I8:I15)"])];
q(main,"A6:I6").format.fill="#DDEFEA";q(main,"A6:I6").format.font={name:font,size:11,bold:true,color:navy};
q(main,"C6:E15").format.numberFormat=pct;q(main,"F6:F15").format.numberFormat=pp;
const fixed=data.contrast.ci95.map(a=>(a<0?"−":"+")+Math.abs(a).toFixed(3)).join(" ～ ");
note(main,"A17:I17","観測した対応差の95%区間　"+fixed+"ポイント。問題を固定し、問題内で対応seedを2万回再標本化。");
note(main,"A18:I18","勝敗は同一問題・seedの単独SA 対 GA＋SA・H。各問題で15組、全体で120組。方式ごとに問題を等重みで平均。");
note(main,"A19:I19","単独SAは初期1評価＋100,000近傍を連続冷却。GA＋SAはGA 64,401評価＋SA 35,600評価。");
const helperHeaders=["問題","単独SA","GA＋SA・全対H","GA＋SA・無作為"];
const chart=main.charts.add("bar",{chartType:"bar"});
chart.barDirection="column";chart.barGrouping="clustered";
chart.title="問題別の最終平均Gap";chart.titleTextStyle.typeface=font;chart.titleTextStyle.fontSize=14;
for(const [j,c] of [..."CDE"].entries()){
 const series=chart.series.add(helperHeaders[j+1]);series.categoryFormula="'発表用'!$B$8:$B$15";series.formula="'発表用'!$"+c+"$8:$"+c+"$15";series.fill=[green,blue,grey][j];
}
chart.hasLegend=true;chart.legend={position:"top",textStyle:{typeface:font,fontSize:12}};
chart.xAxis={axisType:"textAxis",textStyle:{typeface:font,fontSize:12}};
chart.yAxis={numberFormatCode:"0%",numberFormatSourceLinked:false,min:0,textStyle:{typeface:font,fontSize:12}};
chart.setPosition("A21","I38");

frame(curve,"A1:D115",[164,164,188,198]);
band(curve,"A1:D1","総評価回数ごとの最良Gap");
note(curve,"A2:D2","各評価地点までの最良値を問題内15 seedで平均し、8問を等重みにした。");
note(curve,"A3:D3","1評価は各方式の最初の1解。GAの初期集団40個体がそろうのは40評価。");
note(curve,"A4:D4","出典　11月26日 sa_100k_figures/curve_means.csv（8問平均）");
heads(curve,"A6:D6",["総評価回数","単独SA","GA＋SA・全対H","GA＋SA・同帯ランダム"]);
q(curve,"A7:D"+(6+data.curve.length)).values=data.curve.map(v=>[v[0],...v.slice(1).map(x=>x/100)]);
q(curve,"A7:A"+(6+data.curve.length)).format.numberFormat="#,##0";
q(curve,"B7:D"+(6+data.curve.length)).format.numberFormat=pct;curve.freezePanes.freezeRows(6);
wb.recalculate();
for(const [c,m] of [["C","sa"],["D","entropy4"],["E","random4"]]){
 const v=q(main,c+"6").values[0][0];
 if(typeof v!=="number"||Math.abs(100*v-data.conditions[m].gap)>1e-9)throw Error("全体の平均Gapが元の集計と一致しません "+c+" "+v);
}
for(const [i,c] of [..."GHI"].entries()){
 const actual=q(main,c+"6").values[0][0];
 if(actual!==data.contrast.lower_equal_higher_pairs[i])throw Error("勝分敗の再計算結果が一致しません "+actual);
}
for(const [sheet,range,name] of [["発表用","A1:I38","summary"],["試行別","A1:P12","paired"],["評価推移","A1:D16","curve"]]){
 const blob=await wb.render({sheetName:sheet,range,scale:1.0,format:"png"});
 await fs.writeFile(path.join(here,name+".png"),new Uint8Array(await blob.arrayBuffer()));
}
const dest=path.join(here,"candidate.xlsx");
const file=await SpreadsheetFile.exportXlsx(wb);
await file.save(dest);console.log(dest);
