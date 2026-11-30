import {readFileSync} from "node:fs";

const curves = JSON.parse(readFileSync(new URL("./score_curves.json",import.meta.url),"utf8"));
const checkpoints = Array.from({length:10},(_,i)=>String(10*(i+1)));
const font = "BIZ UDPGothic";
const chapter = "docs/research_records/2026-11-24/";

export function addAppendix(p,kit) {
  const difficulty = kit.newSlide(p,25,"補足　難易度別にみたエリート選抜の効果");
  kit.txt(difficulty,59,100,844,78,"世代交代型GA＋SAを100,001評価で比較した．既存問題は各難易度3問，\n追加問題は各難易度2問で，それぞれの問題を等しく重み付けした．",{size:23});
  kit.txt(difficulty,60,205,840,37,"既知最適値からの平均Gap（％，小さいほど良い）",{size:22,bold:true,color:"#1F4E79"});
  kit.table(difficulty,60,250,840,56,
    ["難易度","既存12問\nH選抜","既存12問\n無作為","追加8問\nH選抜","追加8問\n無作為"],
    [["toy","6.018","6.309","4.368","4.395"],
     ["easy","12.777","12.719","9.634","10.817"],
     ["medium","12.093","12.863","12.379","13.431"],
     ["hard","15.954","17.969","12.176","12.703"]],
    {widths:[138,176,176,175,175],aligns:["left","center","center","center","center"],fontSize:20});
  kit.txt(difficulty,60,565,845,77,
    "無作為は同じ品質順位帯からの選抜．既存12問は各10 seed，追加8問は\n各5 seedで比較した．",{size:21});
  kit.notes(difficulty,
    "H選抜・帯内無作為はいずれも集団40、エリート4、10世代ごとに最良個体へSA最大200近傍。既存12問の内訳は、toy la37・ta01js・ta35js、easy dmu03・ta12js・dmu15、medium dmu04・ta11js・dmu05、hard swv06・swv09・dmu13。追加8問の内訳は、toy ta10js・la23、easy la29・dmu08、medium ta20js・ta18js、hard yn3・ta22js。各問題でseed平均を計算したあと同一難易度内で問題を等重み平均しました。難易度は問題集の参照ソルバーによる最適性証明時間で分類され、各層の全問題について一般化した結果ではありません。各値の表示は小数第3位まで。\n出典："+chapter+"friday_generational/results.md ／ "+chapter+"friday_new_instances/results.md ／ "+chapter+"friday_briefing/morning.md（難易度表）。");

  const trajectory = kit.newSlide(p,26,"補足　100万評価までの最良解の推移");
  kit.txt(trajectory,60,92,845,61,
    "4難易度各1問・各5 seedの20試行を，10万評価間隔で集計した．",{size:23});
  const series = [
    ["H選抜","entropy4","#1F5F88","circle"],
    ["同順位帯無作為","random4","#A85612","square"],
    ["単独SA","sa","#418053","triangle"],
  ].map(([name,key,colour,symbol])=>{
    const values = curves[key];
    if (!Array.isArray(values) || values.length!==checkpoints.length || !values.every(Number.isFinite)) {
      throw new Error("10地点すべての平均Gapを読み込めません。");
    }
    return {name,categories:checkpoints,values,valuesFormatCode:"0.000",fill:colour,
      line:{fill:colour,width:2.8,style:"solid"},marker:{symbol,size:7,fill:colour},smooth:false};
  });
  const axisText = {typeface:font,fontSize:17,fill:"#282828"};
  const axisTitle = {typeface:font,fontSize:18,fill:"#282828"};
  trajectory.charts.add("line",{
    position:{left:63,top:155,width:832,height:400},
    titlePlacement:"none",categories:checkpoints,series,
    lineOptions:{grouping:"standard",smooth:false},
    hasLegend:true,legend:{position:"top",overlay:false,textStyle:axisText},
    xAxis:{visible:true,position:"bottom",textStyle:axisText,majorGridlines:null,
      title:{text:"総評価回数（万回）",textStyle:axisTitle}},
    yAxis:{visible:true,position:"left",min:4,max:14,majorUnit:2,numberFormatCode:"0",textStyle:axisText,
      title:{text:"平均Gap（％）",textStyle:axisTitle},majorGridlines:{style:"solid",fill:"#D6DFE6",width:1}},
  });
  kit.txt(trajectory,60,574,845,79,
    "最後の10万評価でもH選抜4/20，無作為3/20，単独SA 8/20で最良解が\n更新された．今回の予算では収束の判定には至らなかった．",{size:21});
  kit.notes(trajectory,
    "各系列は同じ4問（toy la37、easy dmu03、medium dmu04、hard swv06）、各5 seed（2026112700～04）です。横軸10～100の各値は便宜上の万回表示で、初期化を含めた正確な評価回数は100,001、200,001、…、1,000,001回です。各時点までの最良makespanを公開最適値と比べてGap（%）にし、5 seedの平均を取り、4問を等重みで平均しました。線は10地点の測定値をつなぎ、個々の更新時刻は生ログにあります。単独SAの温度は100万回を通じて冷却するため、10万地点は10万評価で冷却を終了する短期設定の成績とは別です。100,001回から1,000,001回の平均GapはHで12.070%→9.618%、無作為で12.420%→10.235%、単独SAで10.607%→6.073%。900,001回から1,000,001回までの厳密改善は、H4/20、無作為3/20、単独SA8/20でした。時間停止条件の成績は別実験です。\n出典："+chapter+"friday_generational_long/results.md ／ results/research_records/2026-11-24/friday_generational_long/manifest.json および同フォルダの試行別 best_improvements。");
}
