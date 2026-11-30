"""世代交代型の100万評価追試を検証し、更新点から図表と対応比較を再生成する。"""

from bisect import bisect_right
from collections import Counter
from itertools import product
from pathlib import Path
from statistics import mean
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from aggregate import load_references
from common import chromosome_errors, file_hash, read_instance, read_json, success_errors
from report_records import dated_report
from cli_ja import JapaneseArgumentParser, format_error

if __package__:
    from .plots import STYLE, plt
else:
    from plots import STYLE, plt

STUDIES = ROOT / 'results/research_records/2026-11-24'
METHODS = ('entropy4', 'random4', 'sa')
LABELS = ('Hで選抜', '同順位帯ランダム', '単独SA')
COLORS = ('#146c6b', '#ab5538', '#394b7b')
PROBLEMS = ('la37', 'dmu03', 'dmu04', 'swv06')
SEEDS = range(2026112700, 2026112705)
SHORT = 100_001
END = 1_000_001
CHECKPOINTS = (SHORT, 250_001, 500_001, 750_001, 900_001, END)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write_json(path, obj):
    import json
    with path.open('x', encoding='utf-8') as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2, allow_nan=False)


def collect(long_dir, short_dir):
    manifest = read_json(long_dir / 'manifest.json')
    summary = read_json(long_dir / 'summary.json')
    require(summary['successful_runs'] == manifest['run_count'] == 60 and summary['failed_runs'] == 0,
            '100万評価の60試行が揃っていません')
    refs = load_references(ROOT / manifest['experiment']['references'])
    inputs = {Path(p).stem: read_instance(ROOT / p) for p in manifest['experiment']['instances']}
    for problem in PROBLEMS:
        require(manifest['references'][problem]['value'] == refs[problem]['value']
                and refs[problem]['kind'] == 'optimal', f'{problem} の最適値が一致しません')
    conf_paths = {x['variant']: ROOT / x['config'] for x in manifest['trial_plan']}
    dirs = {method: read_json(path) for method, path in conf_paths.items()}
    require({k for k in dirs['entropy4'].keys() | dirs['random4'].keys()
             if dirs['entropy4'].get(k) != dirs['random4'].get(k)} == {'elite_selection'},
            '2つのGAで帯内選抜以外にも条件差があります')
    methods = {'entropy4': 'ga_periodic_sa', 'random4': 'ga_periodic_sa', 'sa': 'sa'}
    rows, curves, seen = [], {}, set()
    for item in manifest['trial_plan']:
        problem, method, seed = Path(item['instance']).stem, item['variant'], item['seed']
        key = (problem, method, seed)
        require(key not in seen, f'試行が重複しています {key}')
        seen.add(key)
        rec = read_json(long_dir / (item['run_id'] + '.json'))
        errors = success_errors(rec, inputs[problem], expected_seed=seed, expected_method=methods[method])
        errors += chromosome_errors(rec, inputs[problem])
        require(not errors and rec['status'] == 'ok', f'{key} の工程表検証に失敗 {errors}')
        require(rec['instance']['name'] == problem and rec['budget']['evaluations'] == END and
                rec['result']['termination_reason'] == 'evaluation_limit' and
                rec['run_metadata']['binary_sha256'] == manifest['executable']['sha256'] and
                rec['run_metadata']['config_sha256'] == file_hash(conf_paths[method]) and
                all(rec['config'].get(k) == v for k,v in dirs[method].items()), f'{key} の試行条件が異なります')
        trace = [(r['evaluations'], r['makespan']) for r in rec['best_improvements']]
        require(trace and trace[0][0] == 1 and trace[-1][0] <= END and
                all(x[0] < y[0] and x[1] > y[1] for x,y in zip(trace, trace[1:])) and
                trace[-1][1] == rec['result']['makespan'], f'{key} の更新履歴が不整合です')
        curves[key] = trace
        ref = refs[problem]['value']
        gap = [100*(score_at(trace, n)-ref)/ref for n in CHECKPOINTS]
        rows.append(dict(instance=problem,method=method,seed=seed,optimum=ref,
                         makespan=trace[-1][1],gap=gap[-1],seconds=rec['budget']['elapsed_seconds'],
                         ga_evals=rec['budget']['ga_evaluations'],sa_evals=rec['budget']['sa_evaluations'],
                         last_improvement=trace[-1][0],checkpoint_gaps=gap,run=item['run_id']))
    require(seen == set(product(PROBLEMS, METHODS, SEEDS)), '問題・方式・seedの集合が計画と異なります')
    short_manifest = read_json(short_dir / 'manifest.json')
    matched = []
    for item in short_manifest['trial_plan']:
        key = (Path(item['instance']).stem, item['variant'], item['seed'])
        if key not in curves or key[1] == 'sa':
            continue
        rec = read_json(short_dir / (item['run_id'] + '.json'))
        expected = [(r['evaluations'],r['makespan']) for r in rec['best_improvements']]
        matched.append({'instance':key[0],'method':key[1],'seed':key[2],
                        'identical':expected == [v for v in curves[key] if v[0] <= SHORT]})
    require(len(matched) == 40, '短期との照合対象40組が揃っていません')
    return rows, curves, matched, summary['timing']


def score_at(trace, n):
    return trace[bisect_right(trace, (n, float('inf'))) - 1][1]


def summarize(rows):
    tables, pairs = {}, {}
    for scope in ('all', *PROBLEMS):
        subset = [r for r in rows if scope == 'all' or r['instance'] == scope]
        tables[scope], pairs[scope] = {}, {}
        for method in METHODS:
            part = [r for r in subset if r['method'] == method]
            tables[scope][method] = dict(
                n=len(part),gap=mean(r['gap'] for r in part),seconds=mean(r['seconds'] for r in part),
                checkpoints=[mean(col) for col in zip(*(r['checkpoint_gaps'] for r in part))],
                improved_tail=sum(r['last_improvement'] > CHECKPOINTS[-2] for r in part),
                tail_drop=mean(r['checkpoint_gaps'][-2]-r['gap'] for r in part),
                ga_evals=mean(r['ga_evals'] for r in part),sa_evals=mean(r['sa_evals'] for r in part))
        lookup = {(r['instance'],r['seed'],r['method']):r for r in subset}
        for control in ('random4','sa'):
            diff = [r['gap']-lookup[r['instance'],r['seed'],control]['gap']
                    for r in subset if r['method']=='entropy4']
            signs = Counter((d>0)-(d<0) for d in diff)
            pairs[scope][control] = dict(difference=mean(diff),wins=signs[-1],ties=signs[0],losses=signs[1])
    return tables, pairs


def draw(stage, rows, curves):
    _, ax = plt.subplots(figsize=(8.6,4.7), layout='constrained')
    for method,label,color,ls in zip(METHODS,LABELS,COLORS,('-','--','-.')):
        traces = [curves[(r['instance'],method,r['seed'])] for r in rows if r['method']==method]
        refs = [r['optimum'] for r in rows if r['method']==method]
        # Each strict global improvement changes the equal-weight mean by its own gap increment.
        first = 10_001
        changes = {}
        for trace, ref in zip(traces, refs):
            for before, after in zip(trace, trace[1:]):
                if after[0] > first:
                    changes[after[0]] = changes.get(after[0],0.0) + (after[1]-before[1])*100/ref/len(refs)
        x = [first]
        y = [mean(100*(score_at(t,first)-r)/r for t,r in zip(traces,refs))]
        for n,delta in sorted(changes.items()):
            x.append(n)
            y.append(y[-1]+delta)
        ax.step(np.array(x+[END])/1e4, y+[y[-1]], where='post',label=label,color=color,linestyle=ls,lw=2.3)
    ax.set(xlabel='累積評価回数（万回）',ylabel='既知最適値からの平均Gap（%）')
    ax.grid(axis='y',alpha=.23)
    ax.legend()
    ax.figure.savefig(stage/'long_trajectory.png',dpi=180)
    plt.close(ax.figure)


def main(argv=None):
    import webbrowser
    import html
    p=JapaneseArgumentParser(description='世代交代型の100万評価を対応比較し、日付別に可視化します。')
    p.add_argument('--long-dir',type=Path,default=STUDIES/'friday_generational_long')
    p.add_argument('--short-dir',type=Path,default=STUDIES/'friday_generational')
    p.add_argument('--open',action='store_true',help='新しい版をブラウザーで開きます')
    args=p.parse_args(argv)
    try:
        rows,curves,matched,timing=collect(args.long_dir,args.short_dir)
        tables,pairs=summarize(rows)
        with dated_report(ROOT/'visualizer/output/friday_generational_long','generational_long',first_export=False) as (stage,dest):
            write_json(stage/'analysis.json',dict(methods=tables,pairs=pairs,trials=rows,checkpoints=CHECKPOINTS,
                                                 short_prefix_audit=matched,timing=timing))
            with plt.rc_context(STYLE):
                draw(stage,rows,curves)
            entries=[]
            for scope, group in tables.items():
                entries.append('<tr><th>'+html.escape('4問平均' if scope=='all' else scope)+'</th>'+
                               ''.join(f'<td>{group[m]["gap"]:.3f}%</td>' for m in METHODS)+'</tr>')
            with (stage/'index.html').open('x',encoding='utf-8') as fh:
                fh.write('<!doctype html><html lang="ja"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                         '<title>世代交代型GA＋SAの100万評価追試</title><style>body{max-width:850px;margin:4vh auto;padding:1em;font:17px/1.6 sans-serif;color:#172a37}img{max-width:100%}td,th{padding:.35em .8em;text-align:right}table{border-collapse:collapse}tr{border-bottom:1px solid #ccc}</style>'
                         '<h1>世代交代型GA＋SAの100万評価追試</h1><p>各難易度から1問、各5 seed。横軸は同じ試行の経過、縦軸はその時点までの最良解と公開最適値の差です。表示は1万評価から終端までです。</p>'
                         '<img src="long_trajectory.png" alt="100万評価までの3方式の平均Gap"><table><tr><th>問題</th>'+
                         ''.join('<th>'+l+'</th>' for l in LABELS)+'</tr>'+''.join(entries)+'</table>'
                         '<p><a href="analysis.json">全試行、終盤の改善、計算時間、短期試行との照合結果（JSON）</a></p></html>')
        print(dest/'index.html')
        if args.open:
            webbrowser.open((dest/'index.html').as_uri())
        return 0
    except (OSError,ValueError,KeyError,RuntimeError) as error:
        print(f'長時間追試の集計に失敗しました。{format_error(error)}',file=sys.stderr)
        return 1
