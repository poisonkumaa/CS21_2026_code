import {Presentation, PresentationFile} from 'file:///C:/Users/dokuk/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/@oai/artifact-tool/dist/artifact_tool.mjs';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {addCritical} from './critical.mjs';
import {addAppendix} from './appendix.mjs';

const DIR=path.dirname(fileURLToPath(import.meta.url));
const FONT="BIZ UDPGothic", navy="#203864", blue="#1F4E79", ink="#202020", grey="#475569", pale="#E9F1F8";
const p=Presentation.create({slideSize:{width:960,height:720}});
let counter=0;
function rect(slide,x,y,w,h,fill,stroke='none',lw=0){
  return slide.shapes.add({name:'図形 '+(++counter),geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{fill:stroke,width:lw,style:'solid'}});
}
function txt(slide,x,y,w,h,text,opt={}){
  const s=slide.shapes.add({name:String(text).split('\n')[0].slice(0,46),geometry:"textbox",
    position:{left:x,top:y,width:w,height:h},fill:opt.fill??"none",line:{fill:opt.line??"none",width:opt.line?1:0,style:"solid"}});
  s.text=text;
  s.text.style={typeface:FONT,fontSize:opt.size??22,bold:opt.bold??false,color:opt.color??ink,
    alignment:opt.align??"left",verticalAlignment:opt.valign??"middle",autoFit:"none",wrap:opt.wrap??"square",insets:0};
  return s;
}
function newSlide(p,page,title){
  const s=p.slides.add({width:960,height:720});s.background.fill="#FFFFFF";
  txt(s,63,22,800,47,title,{size:32,bold:true,color:"#182433"});
  txt(s,872,22,34,33,String(page),{size:13,align:"right",color:"#555555"});
  rect(s,62,76,846,1.5,"#364653");return s;
}
function label(s,x,y,w,t){return txt(s,x,y,w,34,t,{size:22,bold:true,color:blue});}
function notes(s,str){s.speakerNotes.text=str;}
function table(slide,x,y,w,rowH,headers,items,opt={}){
  const data=[headers,...items];const cols=headers.length;
  const t=slide.tables.add({left:x,top:y,width:w,height:rowH*data.length,rows:data.length,columns:cols,
    columnWidths:opt.widths??Array(cols).fill(w/cols),values:data});
  t.styleOptions={headerRow:false,bandedRows:false,firstColumn:false};
  t.borders.assign({style:"solid",fill:"#C8D3DF",width:0.85});
  for(let i=0;i<data.length;i++){
    t.rows[i].height=rowH;
    for(let j=0;j<cols;j++){
      const cell=t.getCell(i,j);
      t.cells.block({row:i,column:j,rowCount:1,columnCount:1}).assign({
        fill:i===0?navy:(i%2===1?"#F0F5FA":"#FFFFFF"),
        margins:{left:8,right:8,top:4,bottom:4},anchor:"center"});
      cell.text.style={typeface:FONT,fontSize:i===0?(opt.headSize??opt.fontSize??20):(opt.fontSize??20),bold:i===0,
        color:i===0?"#FFFFFF":ink,alignment:i===0?"center":opt.aligns?.[j]??(j===0?"left":"center"),verticalAlignment:"middle"};
    }
  }
  return t;
}
function conclusion(s,y,t,h=67){
  rect(s,63,y,835,h,pale);
  txt(s,76,y+2,809,h-4,t,{size:22,bold:true,color:navy,align:"center"});
}
function band(s,x,y,w,top,bottom,fill){
  rect(s,x,y,w,83,fill,"#91A6B6",1);
  txt(s,x+3,y+6,w-6,35,top,{size:23,bold:true,align:'center',color:navy});
  txt(s,x+3,y+43,w-6,31,bottom,{size:18,align:'center'});
}
const kit={newSlide,txt,rect,table,notes,label};
const src='docs/research_records/2026-11-24/';
{
 const s=newSlide(p,15,'前回の仮説｜集団HによるSA発動判定');
 txt(s,63,102,842,68,'集団の順序がそろい，最良値の更新が止まったときに\nSAを起動する方法を検証した．',{size:24});
 label(s,63,199,839,'閾値0.35は発動を変えたか');
 txt(s,63,245,838,74,'停滞と発動間隔の条件を満たした11,510世代のすべてで H ≤ 0.35．\n同じ問題・乱数の240組で，H判定を外した場合と探索結果が一致した．',{size:21});
 label(s,63,349,835,'閾値を下げた場合の結果（検証用12問・各30,000評価）');
 table(s,64,399,832,56,['閾値','条件 H ≤ 0.35','条件 H ≤ 0.025'],[['1試行の平均SA発動回数','47.97回','36.30回'],['既知最適値からの平均Gap','13.552%','13.897%']],{widths:[350,241,241],fontSize:20});
 conclusion(s,601,'次に，Hを「次の世代にどの個体を残すか」の判断に使った．');
 notes(s,'13ページの方法を先に試しました。集団40、停滞・発動間隔も条件です。H条件だけを外した対照と比較し、0.35では対象とした240組で最良値の履歴、H、発動回数が一致しました。11,510は全世代の数ではなく他の2条件を満たした世代数です。別の検証用12問で0.025にするとSAは減り、平均スコアは悪化しました。これはSAが不要な場面をうまく選んだという結果ではありません。\n出典　docs/sa_trigger_diagnostics.md、docs/sa_threshold_0025.md');
}
{
 const s=newSlide(p,16,'提案手法｜次世代に残す4個体の選抜');
 txt(s,63,99,839,73,'現在の40個体をメイクスパンの小さい順に並べる．\n最良の1個体を必ず残し，さらに近い順位の候補から3個体を選ぶ．',{size:23});
 const starts=[64,278,492,706];const bins=[['1位','必ず保存'],['2～5位','1個を選択'],['6～9位','1個を選択'],['10～13位','1個を選択']];
 for(let i=0;i<4;i++)band(s,starts[i],196,190,bins[i][0],bins[i][1],i===0?"#E2EFDA":"#DDEBF7");
 label(s,64,315,190,'H選抜');
 txt(s,231,300,665,71,'各帯で，すでに残した個体に候補を加えたときの\n機械順序エントロピー H が最大になる個体を選ぶ．',{size:21});
 label(s,64,409,190,'無作為対照');
 txt(s,231,401,665,55,'同じ順位帯から，各1個体を一様に選ぶ．',{size:21});
 rect(s,64,492,832,1,"#C3CDD7");
 txt(s,65,515,829,72,'残り36個体を交叉・突然変異で生成する．10世代ごとに，\n次世代の最良個体へ最大200近傍のSAを適用する．',{size:22});
 txt(s,65,608,829,53,'選ぶときのHは最大4個体，効果の測定は次世代の40個体全体で行う．',{size:19,bold:true,color:blue});
 notes(s,'Hは14ページの機械別・仕事対別の0/1指標の二値エントロピーの全対平均です。実装の対数の底は2で、同じ順序に一致すると0、半々で1。各帯を1回ずつ順に処理し、これまでに選んだエリートと候補の部分集団でHを計算します。選抜後に育った集団40全体について同じ機械対のHを測るので、選抜瞬間だけの効果とは区別できます。POXと突然変異で子を作り、定期SAの条件は両方式で同じです。今回の方式ではTDGAの自由エネルギーFを最小化していません。\n出典　'+src+'friday_generational/results.md、docs/research_records/2026-11-20/entropy_selection.md');
}
{
 const s=newSlide(p,17,'実験条件｜同じ問題・乱数・評価予算で比較');
 txt(s,64,100,832,74,'公開ベンチマークの標準JSSPを使用．公開された上界と下界が\n一致する問題の最適値を基準に，各試行の最良解を評価した．',{size:23});
 table(s,64,202,832,62,['問題集合','難易度別の内訳','各問題の試行数'],[
  ['既存12問の追試','4難易度 × 3問','新しい乱数で各10回'],['追加8問で検証','4難易度 × 2問','各5回']],{widths:[269,272,291],fontSize:20});
 label(s,64,428,825,'評価指標');
 txt(s,65,473,833,45,'Gap（%）＝ 100 ×（得られたメイクスパン − 公開最適値）／ 公開最適値',{size:19,bold:true});
 txt(s,65,527,830,56,'Gapは小さいほど良い．問題内で試行平均を計算し，各問題を等重みにした．',{size:20});
 txt(s,65,610,830,59,'1試行は初期化込み100,001評価．両方式ともSAは178回・計35,600近傍．',{size:19,color:blue,bold:true});
 notes(s,'各乱数を方式間で対応づけました。toy、easy、medium、hardは参照ソルバーによる最適性の証明時間に基づく分類で、自分のソルバーでの主観的難易度ではありません。追加8問は過去の実験一覧の35問を除外し、規模・既知最適値の条件を満たす候補から、問題名ハッシュ順で各難易度2問を事前選定。元データはローカルのbenchmarks-main/jobshopです。集団Hは評価10,001～100,001区間の、世代交代直後の集団40個の全対Hを総評価数で加重平均した値です。初期解・周辺解を含め評価予算をそろえました。\n出典　'+src+'friday_generational/results.md、'+src+'friday_new_instances/results.md、configs/benchmarks/catalog.json');
}
{
 const s=newSlide(p,18,'実験結果｜H選抜で集団の多様性と解品質が向上');
 txt(s,64,104,832,64,'同じ順位帯で無作為に選ぶ方法と比べ，探索中の集団Hは20問すべてで\n上昇した．最終の問題平均Gapは，既存12問中11問，追加8問中6問で改善した．',{size:22});
 table(s,64,206,832,63,['100,001評価','H選抜','同順位帯の無作為'],[
  ['既存12問の平均Gap','11.711%','12.465%'],['追加8問の平均Gap','9.639%','10.336%'],
  ['既存12問の集団H','0.04885','0.03048'],['追加8問の集団H','0.04451','0.02750']],{widths:[350,220,262],fontSize:21});
 label(s,64,555,835,'平均Gap差（H選抜 − 無作為）の95%区間');
 txt(s,64,596,835,72,'既存12問は −1.171 ～ −0.336ポイント．\n追加8問は −1.410 ～ ＋0.026ポイントで，ゼロを含む．',{size:22});
 notes(s,'11月20日の既存12問・20 seedで11.693%対12.403%、差−0.709ポイントでした。新しい各10 seedで同じ比較を反復して差−0.754ポイント。追加8問は−0.697ポイント。区間は各問題を固定し、問題内のseedを対応づけて復元抽出した95%区間で、未知の問題全体に対する区間ではありません。既存12問で適応度上位4個をそのまま残す第三の対照は12.909%。追加8問ではla23とyn3でHは上がっても平均Gapは悪化しました。\n出典　'+src+'friday_generational/results.md、'+src+'friday_new_instances/results.md');
}
{
 const s=newSlide(p,19,'性能比較｜単独SAと探索予算');
 txt(s,64,106,830,72,'4難易度から各1問を選び，各5回試行した．評価回数をそろえた場合と，\n1試行の計算時間を3秒にそろえた場合を比較した．',{size:22});
 table(s,64,206,832,69,['4問の平均Gap','世代交代型 H選抜','同順位帯の無作為','単独SA'],[
  ['1,000,001評価','9.618%','10.235%','6.073%'],['各3秒','11.927%','12.226%','7.822%']],{widths:[206,225,237,164],fontSize:19});
 label(s,64,458,842,'単独SAは1本の解を試行全体で冷却する');
 txt(s,64,503,830,77,'100万評価で単独SAは20組中18組でH選抜より小さいメイクスパンを得た．\n世代交代型は約36%の評価をSAに配分し，残りをGAに使った．',{size:20});
 conclusion(s,606,'時間を長くしても，今回の4問では単独SAの平均Gapが最小だった．');
 notes(s,'4問はla37、dmu03、dmu04、swv06です。単独SAは温度10から0.01へ全探索を通じて冷却します。世代交代型GA＋SAではGA643,000評価、SA357,001評価。100万評価のH選抜は無作為に13勝1分6敗、問題平均は2勝2敗でswv06が全体の差に大きく寄与しました。3秒ではH選抜対無作為が9勝11敗、対単独SAが1勝19敗。平均評価数はH約13.2万、無作為約15.7万、単独SA約37.6万。100万条件は4並列でバッチ612.31秒、3秒条件は逐次60試行で188.75秒。単独SAには評価配分と冷却・連続性の違いがあり、その寄与を個別に断定することはできません。\n出典　'+src+'friday_generational_long/results.md、'+src+'friday_equal_time/results.md');
}
{
 const s=newSlide(p,20,'保存集団型｜親の多様性と品質');
 txt(s,64,106,830,69,'別の方式として，親候補を8個体保存し，4本のSAを続けた．\n交代するSAの初期解は，保存集団の親を交叉して作る．',{size:23});
 table(s,64,205,832,56,['3問 × 新しい乱数10通り','H選抜','同期した無作為対照'],[
  ['良い方の親の平均Gap','10.658%','9.615%'],['子が生まれた直後のGap','24.515%','22.106%'],['子のSA 2,000近傍後のGap','13.683%','13.000%'],['試行全体の最良解の平均Gap','8.431%','8.231%']],{widths:[369,187,276],fontSize:19});
 txt(s,64,524,833,62,'全30組で，保存した8解と稼働中のSA 4解の両方に平均Hの上昇が残った．',{size:20,bold:true,color:blue});
 txt(s,64,594,833,69,'多様な親を残す効果は子にも及んだが，親・子の平均品質も下がり，\n最終スコアの改善にはつながらなかった．',{size:21});
 notes(s,'世代交代型とは別の設計です。1試行100万評価、la37・dmu03・dmu13。同じ巡で帯内選抜するよう抽選を同期し、その巡のみH最大化か帯内一様抽選かを変え、残りの巡は両方式とも品質上位8解です。各SAは2,000近傍で子に交代します。保存8解と稼働4解のHは期間を4等分した区間平均を均等に平均し、全30組で双方にHの上昇がありました。子の指標は2,000近傍を完走した子を対象に集計。最終Gap差＋0.200ポイント、12勝1分17敗、参考95%区間−0.144～＋0.570。以前の別の15組でも最初の交叉直前の全体最良は全て同じで、親候補の平均GapはH優先20.918%対常時帯内無作為16.993%でした。後者と新規同期対照を混同しません。\n出典　'+src+'friday_matched_band/results.md、results/research_records/2026-11-24/friday_legacy_prefix/202226500775/results.md');
}
addCritical(p,kit,21);
{
 const s=newSlide(p,24,'まとめと今後の課題');
 label(s,64,113,832,'世代交代型GA＋SA');
 txt(s,64,158,836,91,'同じ順位帯から次世代のエリートを残す際に全対Hを使うと，\n既存12問・追加8問の全問で集団Hが上昇し，17問で平均Gapが改善した．',{size:22});
 rect(s,63,270,834,1,"#C4D0DB");
 label(s,64,292,832,'適用先と性能の限界');
 txt(s,64,335,836,93,'保存集団型では親の多様性と品質が両立しなかった．\n4問の長時間比較では単独SAが最良．クリティカル限定Hの\n全対Hに対する上積みは，別の8問では再現しなかった．',{size:21});
 rect(s,63,457,834,1,"#C4D0DB");
 label(s,64,482,832,'次に確かめること');
 txt(s,64,531,832,97,'クリティカルな対と同数の仕事対を無作為に選ぶ対照を加える．\n特徴数を減らした効果と，最長経路上の対を選ぶ効果を切り分ける．',{size:22,bold:true,color:navy});
 notes(s,'10月27日に挙げた、SAの適用方法、計算時間と品質、JSSP固有の解構造という3点を検証しました。発動閾値より次世代のエリートを選ぶ用途でHの効果が明瞭でした。追加8問ではスコア差の区間がゼロを含みます。保存集団型の結果は多様性の上昇がスコア向上を保証しない実例です。局所解から実際に脱出した回数は今回の停滞・再改善指標からは判定できません。次の対照は未実施です。\n出典　'+src+'friday_briefing/morning.md、'+src+'friday_critical_transfer/results.md');
}
addAppendix(p,kit);
if(p.slides.items.length!==12)throw Error("新規スライドは12枚の予定です");
await(await PresentationFile.exportPptx(p)).save(path.join(DIR,'new_content.pptx'));
console.log('新規スライド12枚を書き出しました');

