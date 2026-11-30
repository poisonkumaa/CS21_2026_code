"""同一3秒条件の工程表を検証し、対応する最終Gapと実評価数を集計する。"""

from collections import Counter
from pathlib import Path
from statistics import mean
from itertools import product
import sys

from aggregate import load_references
from common import ROOT, read_json, read_instance, success_errors, chromosome_errors, file_hash
from cli_ja import JapaneseArgumentParser, format_error
from research_records import reserve_dated_directory
import json

METHODS = ('entropy4','random4','sa')
PROBLEMS = ('la37','dmu03','dmu04','swv06')


def analyze(folder):
    manifest = read_json(folder/'manifest.json')
    summary = read_json(folder/'summary.json')
    if not (manifest['workers']==1 and manifest['run_count']==summary['successful_runs']==60 and
            summary['failed_runs']==0):
        raise ValueError('3秒の逐次計測60件が揃っていません')
    inputs = {Path(p).stem:read_instance(ROOT/p) for p in manifest['experiment']['instances']}
    refs = load_references(ROOT/manifest['experiment']['references'])
    seen, rows = set(), []
    for item in manifest['trial_plan']:
        name,seed,variant = Path(item['instance']).stem,item['seed'],item['variant']
        record = read_json(folder/(item['run_id']+'.json'))
        method = 'sa' if variant=='sa' else 'ga_periodic_sa'
        errors = success_errors(record,inputs[name],expected_seed=seed,expected_method=method)
        errors += chromosome_errors(record,inputs[name])
        actual, requested = record['config'], read_json(ROOT/item['config'])
        if ((name,seed,variant) in seen or errors or record['status']!='ok' or
            record['instance']['name']!=name or record['result']['termination_reason']!='time_limit' or
            actual['time_limit_seconds']!=3 or actual['max_evaluations']!=0 or
            any(actual.get(k)!=v for k,v in requested.items()) or
            record['run_metadata']['config_sha256']!=file_hash(ROOT/item['config']) or
            record['run_metadata']['binary_sha256']!=manifest['executable']['sha256'] or
            refs[name]['kind']!='optimal' or refs[name]['value']!=manifest['references'][name]['value']):
            raise ValueError(f'計測条件・工程表・最適値を照合できません {name} {variant} {seed} {errors}')
        seen.add((name,seed,variant))
        cost,ref=record['result']['makespan'],refs[name]['value']
        rows.append(dict(problem=name,seed=seed,method=variant,makespan=cost,optimum=ref,gap=100*(cost-ref)/ref,
                         evaluations=record['budget']['evaluations'],seconds=record['budget']['elapsed_seconds']))
    if seen!=set(product(PROBLEMS,range(2026112700,2026112705),METHODS)):
        raise ValueError('問題・seed・方式の組が事前計画と異なります')
    metrics = {}
    for group in ('all',*PROBLEMS):
        selected=[r for r in rows if group=='all' or r['problem']==group]
        methods={}
        pairs={}
        for method in METHODS:
            part=[r for r in selected if r['method']==method]
            methods[method]={k:mean(r[k] for r in part) for k in ('gap','evaluations','seconds')}
        for control in METHODS[1:]:
            scores={(r['problem'],r['seed']):r['gap'] for r in selected if r['method']==control}
            diff=[r['gap']-scores[r['problem'],r['seed']] for r in selected if r['method']==METHODS[0]]
            signs=Counter((x>0)-(x<0) for x in diff)
            pairs[control]=dict(delta=mean(diff),wins=signs[-1],ties=signs[0],losses=signs[1])
        metrics[group]=dict(methods=methods,pairs=pairs)
    return dict(summary=metrics,trials=rows,timing=summary['timing'],source=str(folder))


def main():
    parser=JapaneseArgumentParser(description='同一3秒の結果を新しい記録として集計します。')
    parser.add_argument('--input',type=Path,default=ROOT/'results/research_records/2026-11-24/friday_equal_time')
    args=parser.parse_args()
    try:
        obj=analyze(args.input)
        out=reserve_dated_directory(ROOT/'results/research_records','friday_equal_time_analysis')
        with (out/'analysis.json').open('x',encoding='utf-8') as fh:
            json.dump(obj,fh,ensure_ascii=False,indent=2,allow_nan=False)
        print(out/'analysis.json')
        return 0
    except (OSError,ValueError,KeyError) as error:
        print('実時間比較の集計に失敗しました。'+format_error(error),file=sys.stderr)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
