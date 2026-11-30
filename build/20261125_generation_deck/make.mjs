import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {Presentation, PresentationFile} from 'file:///C:/Users/dokuk/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
const dir=path.dirname(fileURLToPath(import.meta.url));
const curves=JSON.parse(await fs.readFile(path.join(dir,'chart_data.json'),'utf8'));
const p=Presentation.create({slideSize:{width:960,height:720}});
const navy='#203864',ink='#1B293A',blue='#1764A0',grey='#626A72',font='BIZ UDPGothic';
const ticks=Array.from({length:1788},(_,i)=>i);
function box(s,x,y,w,h,fill) {
 return s.shapes.add({name:'区切り',geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{fill:'none',width:0}});
}
function text(s,x,y,w,h,t,size,opt={}) {
 const a=s.shapes.add({name:t.slice(0,44),geometry:'textbox',position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 a.text=t; a.text.style={typeface:font,fontSize:size,color:opt.color??ink,bold:!!opt.bold,alignment:opt.align??'left',verticalAlignment:'middle',autoFit:'none',wrap:'none',insets:0};
 return a;
}
function slide(title,num,sub) {
 const s=p.slides.add();s.background.fill='#FFFFFF';
 text(s,59,21,835,46,title,32,{bold:true});text(s,874,19,34,32,String(num),13,{align:'right',color:grey});
 box(s,59,76,845,1.5,navy);text(s,59,86,849,32,sub,19,{color:'#30465B'});
 return s;
}
function legend(s){
 box(s,573,129,30,3,blue);text(s,610,116,106,29,'全対H選抜',17,{color:blue,bold:true});
 for(let k=0;k<3;k++)box(s,718+k*10,129,7,3,grey);
 text(s,756,116,153,29,'同順位帯ランダム',17,{color:grey});
}
function draw(s,name,column,x,y,w,h,xTitle,bounds,major){
 const arr=curves[name];
 const axes={typeface:font,fontSize:15,fill:'#354557'};
 const isH=column===1;
 const series=[['entropy4','全対H選抜',blue,'solid'],['random4','同順位帯ランダム',grey,'dashed']].map(([method,label,color,style])=>({
     name:label,xValues:ticks,values:arr[method][column].map(v=>Number(v.toFixed(9))),valuesFormatCode:isH?'0.00':'0',xValuesFormatCode:'0',
     line:{fill:color,width:2,style},fill:color,marker:{symbol:'none'},smooth:false,
 }));
 s.charts.add('scatter',{position:{left:x,top:y,width:w,height:h},hasLegend:false,titlePlacement:'none',
    series,scatterOptions:{style:'line'},chartFill:'#FFFFFF',plotAreaFill:'#FFFFFF',
    xAxis:{visible:true,position:'bottom',min:0,max:1800,majorUnit:600,numberFormatCode:'0',textStyle:axes,majorGridlines:null,
      ...(xTitle?{title:{text:'完了世代数',textStyle:{...axes,fontSize:17}}}:{})},
    yAxis:{visible:true,position:'left',min:bounds[0],max:bounds[1],majorUnit:major,numberFormatCode:isH?'0.00':'0',textStyle:axes,majorGridlines:{fill:'#DFE6EB',width:0.7,style:'solid'}}});
}
{
 const s=slide('集団Hの差は第1世代から現れた',14,'GA＋周期SA  ｜  追加8問 × 新規15 seed、各問題を等重みで集計');legend(s);
 text(s,64,127,380,30,'その世代までの最良Gap（%）',19,{bold:true,color:navy});
 draw(s,'ALL',0,62,159,839,197,false,[8,28],5);
 text(s,64,365,575,30,'現在の40個体の機械順序エントロピー H',19,{bold:true,color:navy});
 draw(s,'ALL',1,62,399,839,205,true,[0,.35],.10);
 text(s,65,616,838,34,'第16世代以降、平均最良Gapは全対H選抜が小さかった。',22,{bold:true,color:navy});
 text(s,65,652,838,37,'第1,787世代の平均Gapは全対H選抜 9.561%、同順位帯ランダム 10.270%。',18);
 s.speakerNotes.text='青が全対H選抜、灰色の破線が同順位帯ランダムです。個体数、順位帯、SAの周期と予算をそろえています。世代0は初期集団です。各点は完了した世代の交代と、その世代のSAを反映した時点です。初期集団を含む1,788点をすべて描きました。最良Gapは同一試行でその時点までに得た最低メイクスパンを最適値からの超過率に変換して平均しました。平均集団Hは第1世代から全対H選抜が高く、平均Gapは第2世代で一度H有利となり、序盤に符号が入れ替わった後、第16世代から最後までHが小さくなりました。16は観測後の記述で、検定で定めた転換点ではありません。各試行のHは個々の世代で逆転します。末尾の未完了世代は線に加えず、付属CSVに保存しました。';
}
{
 const s=slide('多様性が高くても、問題ごとに最終結果は分かれた',15,'新規15 seedの最終結果が対照的だった2問。各問題で15試行すべてを平均した。');legend(s);
 text(s,75,149,385,31,'ta20js（medium）',22,{bold:true,align:'center',color:navy});
 text(s,495,149,390,31,'la23（toy）',22,{bold:true,align:'center',color:navy});
 text(s,64,183,410,28,'その世代までの最良Gap（%）',17,{bold:true});
 draw(s,'ta20js',0,59,211,410,143,false,[0,30],10);
 draw(s,'la23',0,482,211,410,143,false,[0,30],10);
 text(s,64,363,465,28,'現在の40個体の機械順序エントロピー H',17,{bold:true});
 draw(s,'ta20js',1,59,394,411,168,true,[0,.4],.1);
 draw(s,'la23',1,482,394,411,168,true,[0,.4],.1);
 text(s,65,572,403,40,'最終Gap　11.830% ／ 13.121%',18,{color:navy,bold:true,align:'center'});
 text(s,485,572,410,40,'最終Gap　1.034% ／ 0.620%',18,{color:navy,bold:true,align:'center'});
 text(s,64,629,837,38,'ta20jsでは第20世代以降は全対Hが、la23では第519世代以降はランダムが良かった。',17);
 s.speakerNotes.text='比較例は最終結果を知ったうえで選びました。両図の上段は累積最良Gap（小さいほど良い）、下段は現集団Hです。最終値の順は青の全対H選抜、灰色の同順位帯ランダム。ta20jsは第20世代からHの平均最良Gapが常に小さく、最後は1.291ポイントの差です。la23では50世代の平均Gapは3.928%対4.935%でHが良かったものの、第519世代から最後まではランダムが良く、最終Hは0.05625対0.02549でした。世代は観測後の記述で、統計的な変化点ではありません。全8問の同じ図・元データを同梱しました。';
}
const file=await PresentationFile.exportPptx(p);
await file.save(path.join(dir,'candidate.pptx'));
