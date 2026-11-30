// The operation start times and job colours follow slide 6 of the original deck.
const sourceDeck = "2026_10_27班MTG_yoshioka.pdf, p.6";
const earlyStudy = "docs/research_records/2026-11-24/friday_critical_entropy/results.md";
const transferStudy = "docs/research_records/2026-11-24/friday_critical_transfer/results.md";
const swapStudy = "visualizer/output/friday_critical_paths/records/2026-11-24/201725932646/results.md";

function addSchedule(slide, kit) {
  const origin = 144;
  const unit = 65;
  const rowY = [207, 281, 355];
  const rowHeight = 45;
  const colours = {1: "#DDEBF7", 2: "#FBE5D6", 3: "#E2EFDA"};
  const machines = [
    [[1,1,0,3], [3,2,4,7,true], [2,3,7,11,true]],
    [[2,1,0,2], [1,2,3,5], [3,3,7,8]],
    [[3,1,0,4,true], [2,2,4,5], [1,3,5,7]]
  ];
  for (let t = 0; t <= 11; t++) {
    const x = origin + t * unit;
    kit.rect(slide,x,196,1,215,"#DBE2E9");
    kit.txt(slide,x-16,414,32,26,String(t),{size:16,align:"center"});
  }
  for (const [i, ops] of machines.entries()) {
    const y = rowY[i];
    kit.txt(slide,58,y,78,rowHeight,"機械"+(i+1),{size:20,bold:true,align:"center"});
    for (const [job,step,start,end,critical] of ops) {
      const x = origin + start*unit;
      const width = (end-start)*unit;
      kit.rect(slide,x+1,y,width-2,rowHeight,colours[job],critical ? "#1F4E79" : "#8A99A7",critical ? 3 : 1);
      kit.txt(slide,x+1,y,width-2,rowHeight,"J"+job+"-"+step,{size:18,align:"center",bold:!!critical,color:"#1D2F41"});
    }
  }
  kit.txt(slide,60,413,76,28,"時刻",{size:16,align:"center"});
}

export function addCritical(p, kit, startPage=15) {
  const example = kit.newSlide(p,startPage,"クリティカルパスとメイクスパン");
  kit.txt(example,58,102,844,76,
    "機械ごとの処理順を固定し，各工程をできるだけ早く始めると，\n最も長い工程のつながりが全体の完了時刻を決める．",{size:24});
  addSchedule(example,kit);
  kit.txt(example,60,452,837,34,
    "図　6ページの工程表．太枠はクリティカルパス上の工程を示す．",{size:18,align:"center"});
  kit.txt(example,59,501,842,44,
    "J3-1　→　J3-2　→　J2-3　　　4 ＋ 3 ＋ 4 ＝ 11",{size:28,bold:true,align:"center",color:"#1F4E79"});
  kit.txt(example,61,558,837,91,
    "最初の矢印はジョブ3の工程順，次の矢印は機械1の処理順を表す．\nこの経路上で同じ機械を続けて使う区間（J3-2，J2-3）が\nクリティカルブロックである．",{size:21});
  kit.notes(example,
    "前回資料の6ページと同じ3ジョブ・3機械の実行可能スケジュールです。ジョブ3の第1工程は機械3の時刻0～4、第2工程は機械1の時刻4～7です。その終了を待ってジョブ2の第3工程が時刻7～11に同じ機械1を使います。時間4・3・4の合計はメイクスパン11です。J2-3にとってジョブ内の直前工程J2-2は時刻5に終わりますが、機械1を使えるのは時刻7です。この待ちを後ろからたどると太枠の列になります。最長経路が複数ある解もあります。\n質疑用：機械1のJ3-2とJ2-3の順を交換し、他の機械順を固定して最早開始時刻を計算し直すと、J2-3は5～9、J3-2は9～12、J3-3は12～13となり、メイクスパンは13に悪化します。クリティカルな機械順序を変えても改善は保証されません。\n出典："+sourceDeck+"（同じ工程表から最長経路を計算）。");

  const design = kit.newSlide(p,startPage+1,"クリティカルな順序対に絞るH選抜");
  kit.txt(design,58,102,844,78,
    "現世代の最良工程表で，いずれかの最長経路上にある\n同一機械の隣接仕事対を抽出する．",{size:24});
  kit.txt(design,61,205,240,38,"従来の全対H",{size:23,bold:true,color:"#1F4E79"});
  kit.txt(design,291,199,604,51,"全機械上の，全仕事対の処理順を集計する．",{size:22});
  kit.txt(design,61,269,240,38,"クリティカル限定H",{size:23,bold:true,color:"#1F4E79"});
  kit.txt(design,291,254,604,81,"抽出した対について，同順位帯の候補を加えた\nときのエリート群のHが最大になる個体を残す．",{size:21});
  kit.rect(design,61,354,833,1,"#B7C6D2");
  kit.txt(design,60,375,833,43,"なぜこの順序対に注目するのか",{size:23,bold:true,color:"#1F4E79"});
  kit.txt(design,60,431,839,75,
    "既存の30工程表で，同じ機械上の隣接交換を全9,300通り調べた．\nクリティカルな機械辺を交換したのは569通り（6.1%）だった．",{size:22});
  kit.txt(design,60,523,839,50,"改善した36通りはすべてこの569通りに含まれた．",
    {size:25,bold:true,color:"#1F4E79"});
  kit.txt(design,60,589,839,58,
    "同じ569通りのうち427通りは悪化した．交換後はほかの経路も長くなり得る．",{size:19});
  kit.notes(design,
    "上段は新しい世代交代型GAの選抜操作、下段はその動機になった別の工程表診断です。まず現世代最良個体の固定された機械順のグラフから、すべての最長経路に現れる機械隣接対の和集合を抽出します。各候補の工程順を同じ特徴集合に投影し、すでに残したエリートに候補を加えたときの二値エントロピーの平均を最大化します。1位を保護、2～5・6～9・10～13位から1個ずつ、SAは10世代ごとに最大200近傍。この条件、交叉、突然変異、乱数と同点処理は対照と共通で、SAの近傍は変更していません。該当する機械辺が0の世代は全対Hを使います。\n診断対象は保存集団型の過去の100万評価、3問題×5 seed×2方式の最終最良工程表30枚です。他の機械順を固定し、1機械の隣接2作業だけを交換、各解のメイクスパンを再計算しました。最長経路上の569通りの内訳は36改善・106同値・427悪化でした。その他8,731通りでは0改善・3,160同値・5,494悪化・77実行不能。探索全般における改善率や高速化率を示す値ではありません。\n出典："+swapStudy+" ／ "+earlyStudy+"。");

  const results = kit.newSlide(p,startPage+2,"クリティカル限定Hの性能比較");
  kit.txt(results,59,104,838,70,
    "各問題で5 seed，1試行100,001評価．4問で試した設定を固定し，\n別の8問でも測定した．",{size:23});
  kit.txt(results,59,193,839,38,"既知最適値からの平均Gap（％，小さいほど良い）",
    {size:22,bold:true,color:"#1F4E79"});
  kit.table(results,60,242,840,61,
    ["比較対象","限定H","全対H","同順位帯無作為"],
    [["予備4問","11.651","12.083","12.323"],["別の8問","9.757","9.639","10.336"]],
    {widths:[222,176,176,266],aligns:["left","center","center","center"],fontSize:22});
  kit.txt(results,59,455,844,47,"限定Hと全対Hの差は，予備4問で−0.433ポイント，",
    {size:24,bold:true,color:"#1F4E79"});
  kit.txt(results,59,500,844,47,"別の8問で＋0.117ポイントだった．",{size:24,bold:true,color:"#1F4E79"});
  kit.txt(results,59,574,844,71,"両方の問題群でHを用いる2方式の平均Gapは無作為より小さかった．\nクリティカルな対に絞った追加効果は，別の8問では再現しなかった．",{size:21});
  kit.notes(results,
    "予備はtoy la37、easy dmu03、medium dmu04、hard swv06で、各5 seed（2026112800～04）、3方式・60試行。限定Hは4問すべてで全対Hより問題平均が小さく、同じ問題・seedの20組で11勝9敗でした。別8問は各難易度2問・各5 seed（2026112700～04）、3方式・120試行。限定H対全対Hは40組で16勝1分23敗、限定H対帯内無作為は22勝2分16敗。全対Hと無作為の80件は先の8問比較の再現で、独立サンプルとして2回は数えません。先行8問の2対照の成績と予備4問の結果は、8問での限定Hの計画時に既知でした。値は問題内でseed平均を求め、問題を等重みとした平均です。全対で測った集団全体のHは予備で限定0.03668・全対0.05198・無作為0.03313、別8問では限定0.03195・全対0.04451・無作為0.02750。\n最良個体でクリティカルな対は子や別個体で変わることが、一つの仮説になります。無作為に同数の特徴を選ぶ対照は未実施で、特徴数と重要度の寄与は切り分けられていません。\n出典："+earlyStudy+" ／ "+transferStudy+"。");
}
