"""例に使った2個体を原インスタンス・機械上の時刻から検算する。"""
from collections import defaultdict
from itertools import combinations
import csv
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
QA = Path(__file__).resolve().parent
def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def verify_individual(individual, specification):
    grouped = defaultdict(list)
    by_job = defaultdict(list)
    observed = individual["operations"]
    assert len(observed) == len(specification) == 300
    assert set((op["job"], op["machine"]) for op in observed) == set(specification)
    for op in observed:
        job, machine, start, end = (op[k] for k in ("job","machine","start","end"))
        step, duration = specification[job, machine]
        assert 0 <= start < end and end - start == duration
        grouped[machine].append((start,end,job))
        by_job[job].append((step,start,end))
    for ops in grouped.values():
        ops.sort()
        assert all(a[1] <= b[0] for a,b in zip(ops,ops[1:]))
    for ops in by_job.values():
        ops.sort()
        assert all(a[2] <= b[1] for a,b in zip(ops,ops[1:]))
    assert max(op["end"] for op in observed) == individual["makespan"]
    return grouped

def inverted_pairs(a,b,jobs=20):
    changed=[]
    for machine in a:
        ai={task[2]:idx for idx,task in enumerate(a[machine])}
        bi={task[2]:idx for idx,task in enumerate(b[machine])}
        for j,k in combinations(range(jobs),2):
            if (ai[j] < ai[k]) != (bi[j] < bi[k]):
                changed.append((machine,j,k))
    return changed

def example(path):
    data=read(path)
    instance=read(ROOT/"benchmarks-main/jobshop/instances/json/ta20js.json")
    expected={(op["job"],op["machine"]):(op["step"],op["duration"]) for op in instance["operations"]}
    assert data["problem"]=="ta20js" and data["generation"]==1787 and data["seed"]==2026113003
    results = {}
    for method, case in data["methods"].items():
        a,b = [verify_individual(i,expected) for i in case["individuals"]]
        changed=inverted_pairs(a,b)
        assert len(changed) == case["differences"]
        m=case["machine"];j,k=case["jobs"]
        assert (m,min(j,k),max(j,k)) in changed
        assert sum(x[0]==m for x in changed)==case["machine_differences"]
        assert case["total_pairs"]==2850
        results[method]=dict(operations_per_schedule=300,n_disagreement=len(changed),machine_diff=case['machine_differences'],
               machine_1based=m+1, jobs_1based=[j+1,k+1],
               actual_machine_windows_1based=[[(job+1,start,end) for start,end,job in ops[m] if job in (j,k)] for ops in (a,b)])
    return results

if __name__ == "__main__":
    result=example(sys.argv[1])
    out=json.dumps(result,ensure_ascii=False,indent=2)
    (QA/"validated_example.json").write_text(out,encoding="utf8")
    print(out)
