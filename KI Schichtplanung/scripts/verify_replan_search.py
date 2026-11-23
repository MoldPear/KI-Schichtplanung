"""Finalize this search comparison without altering existing evidence files."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import ast
import hashlib
import json
import xml.etree.ElementTree as ET

from restaurant_planning.pipeline import ROOT


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def legacy_equivalence(old_path,new_path):
    old=ast.parse(old_path.read_text(encoding='utf-8'))
    new=ast.parse(new_path.read_text(encoding='utf-8'))
    oldf=next(n for n in old.body if isinstance(n,ast.FunctionDef) and n.name=='solve_replan')
    newf=next(n for n in new.body if isinstance(n,ast.FunctionDef) and n.name=='solve_replan')
    def assigned(node,name):
        return isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in node.targets)
    def prefix(fn):
        start=next(i for i,n in enumerate(fn.body) if assigned(n,'started'))
        end=next(i for i,n in enumerate(fn.body) if assigned(n,'objectives'))
        return [ast.dump(n) for n in fn.body[start:end+1]]
    def search_loop(fn):
        return next(n for n in fn.body if isinstance(n,ast.For) and isinstance(n.target,ast.Tuple)
                    and isinstance(n.target.elts[0],ast.Name) and n.target.elts[0].id=='stage')
    helpers={n.name:ast.dump(n) for n in old.body if isinstance(n,ast.FunctionDef) and n.name!='solve_replan'}
    return dict(model_prefix_unchanged=prefix(oldf)==prefix(newf),
                legacy_search_loop_unchanged=ast.dump(search_loop(oldf))==ast.dump(search_loop(newf)),
                eligibility_and_personnel_helpers_unchanged=all(ast.dump(n)==helpers[n.name]
                    for n in new.body if isinstance(n,ast.FunctionDef) and n.name in helpers))


def main():
    work=ROOT/'data/processed/search_strategy_20261116'
    report=ROOT/'reports/phase4/search_comparison_20261116'
    output=report/'verification.json'
    if output.exists(): raise FileExistsError('Verification already exists')
    before=read(work/'inputs_before.json')
    changed=[name for name,digest in before.items() if not (ROOT/name).is_file() or sha(ROOT/name)!=digest]
    assert not changed,changed
    original_source=read(work/'source_before.json')
    changed_tests=[name for name,digest in original_source.items() if name.startswith('tests/') and sha(ROOT/name)!=digest]
    assert not changed_tests,changed_tests
    changed_code=[name for name,digest in original_source.items()
                  if name.endswith('.py') and name.startswith(('src/','scripts/')) and sha(ROOT/name)!=digest]
    assert set(changed_code)=={
        'src/restaurant_planning/optimization/replanning.py',
        'src/restaurant_planning/optimization/replan_service.py',
        'src/restaurant_planning/ui/replanning.py',
        'scripts/investigate_phase4.py','scripts/probe_phase4_search.py'},changed_code
    equivalence=legacy_equivalence(work/'replanning_before.py',ROOT/'src/restaurant_planning/optimization/replanning.py')
    assert all(equivalence.values()),equivalence
    xml=work/'full_1/tests.xml'; tree=ET.parse(xml)
    tests=tree.findall('.//testcase')
    assert len(tests)==264,len(tests)
    assert not tree.findall('.//failure')+tree.findall('.//error')+tree.findall('.//skipped')
    monitor=read(work/'full_1/run.json')
    assert monitor['exit_code']==0 and not monitor['timed_out'] and monitor['input_files_unchanged']
    rows=read(report/'summary.json'); assert len(rows)==12
    comparisons=[]
    for label in ['M0001','M0136','multiple']:
        for repeat in [1,2]:
            old=next(r for r in rows if r['scenario']==label and r['repeat']==repeat and r['strategy']=='legacy_v1')
            new=next(r for r in rows if r['scenario']==label and r['repeat']==repeat and r['strategy']=='stable_v2')
            assert new['additional_gap_hours']<=old['additional_gap_hours']
            assert new['primary_optimality_proven'] and new['assignment_changes_optimality_proven']
            comparisons.append(dict(scenario=label,repeat=repeat,
                extra_outage_restoration_hours=new['outage_restored_hours']-old['outage_restored_hours'],
                changes_before=old['changed_assignments'],changes_after=new['changed_assignments'],
                cost_difference_eur=round(new['wage_cost_eur']-old['wage_cost_eur'],2)))
    benchmark_sources=read(report/'environment.json')['source_sha256']
    assert all(sha(ROOT/name)==digest for name,digest in benchmark_sources.items())
    payload=dict(checked_at=datetime.now(timezone.utc).isoformat(),
        original_inputs_unchanged=True,checked_original_files=len(before),changed_original_files=changed,
        original_test_files_unchanged=True,changed_original_test_files=changed_tests,
        modified_existing_code_files=changed_code,
        original_file_groups=dict(Counter(name.split('/')[0] for name in before)),
        legacy_equivalence=equivalence,benchmark_and_full_tests_use_same_sources=True,
        full_tests=dict(passed=len(tests),failed=0,errors=0,skipped=0,
                        seconds=sum(float(s.attrib['time']) for s in tree.findall('.//testsuite')),
                        junit=xml.relative_to(ROOT).as_posix(),sha256=sha(xml)),
        full_test_process=monitor,comparisons=comparisons,
        source_sha256={p.relative_to(ROOT).as_posix():sha(p) for folder in ['src','tests','scripts']
                       for p in (ROOT/folder).rglob('*.py') if '__pycache__' not in p.parts})
    output.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in payload.items() if k!='source_sha256'},ensure_ascii=False,indent=2))


if __name__=='__main__': main()
