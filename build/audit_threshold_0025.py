"""Audit threshold runs against archived plans; aggregates strictly paired seeds."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import mean, median

from audit_sa_trigger import (ROOT, ENTROPY, STAGNATION, check_events, fingerprint,
                             load_runs, read, state, without_clocks)

CATEGORIES = ('toy', 'easy', 'medium', 'hard')
BASELINE = 'entropy_035'
LOW = 'entropy_0025'
UNGATED = 'stagnation'
SEEDS = set(range(20))


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def omit(mapping, *keys):
    return {k: v for k, v in mapping.items() if k not in keys}


def load(directory, threshold, methods):
    manifest, runs = load_runs(directory)
    summary = read(directory / 'summary.json')
    names = {Path(path).stem for path in manifest['experiment']['instances']}
    assert set(runs) == {(n, s, m) for n in names for s in SEEDS for m in methods}
    assert set(manifest['experiment']['seeds']) == SEEDS
    assert summary['failed_runs'] == 0 and summary['total_runs'] == summary['successful_runs'] == len(runs)
    assert {r['config']['entropy_threshold'] for r in runs.values()} == {threshold}
    assert len({digest(omit(r['config'], 'method')) for r in runs.values()}) == 1
    assert len(names) == len(manifest['experiment']['instances'])
    lean = {}
    for (name, seed, method), r in runs.items():
        ref = manifest['references'][name]
        assert ref['kind'] in ('optimal', 'best_known') and ref['value'] > 0
        if ref['kind'] == 'optimal':
            assert ref['lower_bound'] == ref['value'] == ref['upper_bound']
        meta = r['run_metadata']
        catalog = manifest['difficulty_catalog']['instances'][name]
        assert catalog['sha256'] == meta['instance_sha256']
        assert (catalog['jobs'], catalog['machines']) == (r['instance']['jobs'], r['instance']['machines'])
        assert meta['experiment_sha256'] == manifest['experiment_file']['sha256']
        check_events(r)
        events = r['sa_events']
        ct = r['diagnostics']['trigger_counts']
        assert ct['total_decisions'] == ct['entropy_observed']
        assert ct['entropy_unobserved_eligible'] == 0
        assert all(e['entropy_condition_met'] == (e['entropy_before_sa'] <= threshold) for e in events)
        assert all(e['target_index'] == 0 and e['interval_condition_met'] and e['stagnation_condition_met'] for e in events)
        if method == ENTROPY:
            assert all(e['entropy_condition_met'] for e in events)
        assert sum([r['budget']['sa_evaluations'], r['budget']['ga_evaluations']]) == 30000
        assert ct['started_decisions'] <= ct['selected_decisions'] <= ct['stagnation_interval_eligible']
        counts = {
            **ct, 'sa_calls': len(events), 'sa_evaluations': r['budget']['sa_evaluations'],
            'ga_evaluations': r['budget']['ga_evaluations'],
            'global_improved_calls': sum(e['global_best_after'] < e['global_best_before'] for e in events),
            'individual_improved_calls': sum(e['individual_makespan_after'] < e['individual_makespan_before'] for e in events),
            'interrupted_calls': sum(e['interrupted'] for e in events),
            'started_above_035': sum(e['entropy_before_sa'] > .35 for e in events),
        }
        invariant_events = [omit(e, 'entropy_condition_met') for e in without_clocks(events)]
        signatures = {k: digest(v) for k, v in state(r).items()}
        signatures.update({
            'events_except_threshold_flag': digest(invariant_events),
            'trigger_counts_except_threshold_fields': digest(omit(ct, 'entropy_threshold_met', 'entropy_blocked_eligible')),
            'trigger_generation_sequence': digest([e['generation'] for e in events]),
        })
        lean[name, seed, method] = {
            'instance_sha256': meta['instance_sha256'], 'makespan': r['result']['makespan'],
            'gap': 100 * (r['result']['makespan'] - ref['value']) / ref['value'],
            'config_core': digest(omit(r['config'], 'method', 'entropy_threshold')),
            'config': r['config'], 'ref_value': ref['value'], 'ref_kind': ref['kind'],
            'difficulty': catalog['difficulty'], 'stats': counts, 'signatures': signatures,
        }
    return manifest, lean


def compare(pairs, names, left, right):
    scores, gaps, instance_diffs = [], [], []
    for name in names:
        deltas = []
        for seed in sorted(SEEDS):
            x, y = pairs[name, seed][left], pairs[name, seed][right]
            d = x['makespan'] - y['makespan']
            scores.append(d)
            diff = 100 * d / y['ref_value']
            gaps.append(diff)
            deltas.append(diff)
        instance_diffs.append(mean(deltas))
    eq = Counter()
    for name in names:
        for seed in sorted(SEEDS):
            a, b = pairs[name,seed][left]['signatures'], pairs[name,seed][right]['signatures']
            for k in a: eq[k] += a[k] == b[k]
    return {
        'win_tie_loss': [sum(d < 0 for d in scores), scores.count(0), sum(d > 0 for d in scores)],
        'instance_mean_win_tie_loss': [sum(d < 0 for d in instance_diffs), instance_diffs.count(0), sum(d > 0 for d in instance_diffs)],
        'mean_gap_difference_pp': mean(instance_diffs),
        'median_seed_gap_difference_pp': median(gaps),
        'matches': dict(eq),
    }


def summary(pairs, names):
    out = {'instances': sorted(names), 'pairs': len(names)*len(SEEDS), 'methods': {}, 'comparisons': {}}
    for key in (LOW, BASELINE, UNGATED):
        records = [pairs[name,seed][key] for name in names for seed in sorted(SEEDS)]
        counts = Counter()
        for r in records: counts.update(r['stats'])
        out['methods'][key] = {'counts': dict(counts),
            'mean_gap_pct': mean(mean(pairs[n,s][key]['gap'] for s in sorted(SEEDS)) for n in names),
            'calls_per_trial': counts['sa_calls'] / len(records),
            'global_improvement_rate': counts['global_improved_calls'] / counts['sa_calls'] if counts['sa_calls'] else None,
            'blocked_fraction_of_eligible': counts['entropy_blocked_eligible'] / counts['stagnation_interval_eligible']
                if counts['stagnation_interval_eligible'] else None,
        }
    for left, right in [(LOW, BASELINE), (LOW, UNGATED), (BASELINE, UNGATED)]:
        out['comparisons'][left + '_vs_' + right] = compare(pairs, names, left, right)
    return out


def analyze(tag):
    new_name = 'sa_threshold_0025_' + tag
    old_name = 'sa_trigger_evaluations' if tag == 'original' else 'sa_threshold_035_holdout'
    new_dir, old_dir = (ROOT / 'results' / name for name in (new_name, old_name))
    nm, new = load(new_dir, .025, [ENTROPY, STAGNATION])
    om, old = load(old_dir, .35, [ENTROPY, STAGNATION] if tag == 'original' else [ENTROPY])
    assert nm['executable']['sha256'] == om['executable']['sha256']
    for k in ('references_file', 'difficulty_catalog_file', 'references', 'instances'):
        assert nm[k] == om[k], k
    original_manifest = read(ROOT / 'results' / 'sa_trigger_evaluations' / 'manifest.json')
    assert nm['references_file'] == original_manifest['references_file'] and nm['difficulty_catalog_file'] == original_manifest['difficulty_catalog_file']
    names = sorted(nm['references'])
    if tag == 'holdout':
        assert set(names).isdisjoint(original_manifest['references'])
    pairs = {}
    old_stagnation_matches = Counter()
    for n in names:
        for s in sorted(SEEDS):
            comparable = {LOW:new[n,s,ENTROPY], BASELINE:old[n,s,ENTROPY], UNGATED:new[n,s,STAGNATION]}
            assert len({v['instance_sha256'] for v in comparable.values()}) == 1
            assert len({v['config_core'] for v in comparable.values()}) == 1
            assert len({v['ref_value'] for v in comparable.values()}) == 1
            if tag == 'original':
                prev, now = old[n,s,STAGNATION], comparable[UNGATED]
                assert prev['config_core'] == now['config_core'] and prev['instance_sha256'] == now['instance_sha256']
                for k,v in prev['signatures'].items():
                    assert v == now['signatures'][k], (n,s,k)
                    old_stagnation_matches[k] += 1
            pairs[n,s] = comparable
    cat = lambda n: pairs[n, 0][LOW]['difficulty']
    assert set(map(cat, names)) == set(CATEGORIES)
    datasets = {k: summary(pairs, [n for n in names if cat(n) == k]) for k in CATEGORIES}
    overall = summary(pairs, names)
    per_instance = {n:summary(pairs, [n]) for n in names}
    result = {'manifests': {p.name:fingerprint(p/'manifest.json') for p in (new_dir, old_dir)},
              'solver_sha256':nm['executable']['sha256'], 'reference_kinds':dict(Counter(pairs[n,0][LOW]['ref_kind'] for n in names)),
              'overall':overall, 'categories':datasets, 'by_instance':per_instance,
              'old_vs_new_stagnation_matches': dict(old_stagnation_matches),
              'paired_scores': [{'instance':n,'seed':s, 'ref':records[LOW]['ref_value'],
                                 'makespans': {m:v['makespan'] for m,v in records.items()}}
                                 for (n,s),records in pairs.items()]}
    out = ROOT / 'build' / ('sa_threshold_0025_audit_' + tag + '.json')
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(out.name, 'seeds', overall['pairs'], 'references', result['reference_kinds'])
    for k, row in {**datasets, 'all':overall}.items():
        cmp = row['comparisons'][LOW+'_vs_'+BASELINE]
        print(k, 'gaps', [round(row['methods'][m]['mean_gap_pct'], 6) for m in (LOW,BASELINE,UNGATED)],
              'difference', round(cmp['mean_gap_difference_pp'], 6), 'WTL', cmp['win_tie_loss'], 'instance WTL', cmp['instance_mean_win_tie_loss'])
    print('old entropy / stagnation matches', overall['comparisons'][BASELINE+'_vs_'+UNGATED]['matches'])
    print('new/old stagnation checks', dict(old_stagnation_matches))
    print(json.dumps(overall['methods'], indent=2))
    print('low vs high and low vs ungated',json.dumps(overall['comparisons'], indent=2))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Hの閾値比較を保存済みの実験結果から独立に検証します。')
    ap.add_argument('set',choices=['original','holdout'])
    analyze(ap.parse_args().set)

