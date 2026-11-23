"""Isolated C10 import, fresh/confirmed CP runs and three sickness cases.

Uses production package APIs only. Existing experiment exports are input
evidence, never executable dependencies. No source workbook/model/DB is saved.
"""
from pathlib import Path
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from dataclasses import replace
from collections import Counter
import argparse
import hashlib
import json
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from restaurant_planning.optimization.personnel_basis import import_c10,from_export
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.service import prepare,plan_rows
from restaurant_planning.optimization.solver import solve
from restaurant_planning.optimization.partial import finish,validate_assignments
from restaurant_planning.optimization.c10_audit import errors,coverage,verify_rows
from restaurant_planning.optimization.eligibility import eligibility
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan
from restaurant_planning.optimization.replan_service import payload

RUN=ROOT/'experiments/controlled_20261119/final_personnel_runs/20261119T222046_209031Z'


def read(path): return json.loads(path.read_text(encoding='utf8'))

def write(path,value):
    with path.open('x',encoding='utf8') as f: json.dump(value,f,ensure_ascii=False,indent=2,default=str)

def with_incumbent(problem,rows):
    """Validate explicit exported incumbent; no undeclared historical warm start."""
    plan=[from_export(r) for r in rows]
    if errors(problem,plan): raise ValueError('Saved incumbent fails new independent audit: '+str(errors(problem,plan)[:10]))
    universe={a.key:a for a in problem['assignments']}
    for a in plan:
        for role in {a.role}|set(problem['policy']['role_requirements']):
            b=replace(a,role=role)
            if eligibility(problem['employees'][a.employee],b.shift,b.role,problem['policy'],problem['now'],problem['context']) is None:
                universe[b.key]=b
    problem['assignments']=list(universe.values())
    assert not validate_assignments(problem,plan)
    return plan


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--seconds',type=float,default=30); ap.add_argument('--repair-seconds',type=float,default=15)
    args=ap.parse_args(); out=args.output.resolve()
    if not out.is_relative_to((ROOT/'experiments/controlled_20261119').resolve()) or out.exists():
        raise ValueError('Neue Ergebnisse benötigen einen neuen isolierten Experiment-Unterordner')
    out.mkdir(parents=True)
    source=RUN/'c10_excel_20261121'
    imported=import_c10(source/'Personalstammdaten_für_vier_Restaurants_C10_203_954.xlsx',
        source/'C10_ERFORDERLICHE_METADATEN.json',out/'c10_test.sqlite',ROOT/'data/processed/planning.sqlite')
    write(out/'import.json',imported)
    policy=profile(load_policy()); policy.update(solver_seconds=args.seconds,repair_seconds=args.repair_seconds,neighborhood_seconds=0)
    p=prepare('2026-11-16',['F01','F02','F03','F04'],policy=policy,
        now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin')),database=out/'c10_test.sqlite')
    p['progress']=True
    write(out/'inputs.json',dict(personnel=len(p['employees']),candidates=len(p['assignments']),
        policy=policy,personnel_basis=p['personnel_basis'],forecast_fingerprint=p['data_fingerprint'],
        reserve_hours=sum(a.shift.minutes for a in p['context'].reserve)/60))
    print('Fresh native C10 search; same RF model, isolated DB.',flush=True)
    fresh=solve(p)
    write(out/'fresh_plan.json',dict(plan=plan_rows(p,fresh),metrics=fresh['metrics'],role_refinement=fresh.get('role_refinement'),
                                   branch_solver_statistics=fresh.get('branch_solver_statistics')))
    old=read(RUN/'C10_reduced_confirmed/cp_hybrid.json')
    measured=with_incumbent(p,old['plan'])
    replay=finish(p,measured,'stored_c10_replay',0)
    oldmetrics=old['metrics']['All']
    assert replay['metrics']['uncovered_staff_hours']==oldmetrics['uncovered_hours']
    assert replay['metrics']['unmet_role_staff_quarters']/4==oldmetrics['role_gap_hours']
    assert replay['metrics']['unmet_minimum_staff_quarters']/4==oldmetrics['minimum_gap_hours']
    p['validated_incumbent']=measured
    print('Explicit C10-incumbent confirmation, additional search history disclosed.',flush=True)
    confirmed=solve(p)
    write(out/'confirmed_plan.json',dict(plan=plan_rows(p,confirmed),metrics=confirmed['metrics'],
        role_refinement=confirmed.get('role_refinement'),branch_solver_statistics=confirmed.get('branch_solver_statistics'),
        warm_start='Explicit independently validated historic C10 incumbent, not an equal-budget fresh comparison'))
    cases={'M0001':['M0001'],'M0136':['M0136'],'multiple':['M0136','M0138','M0139']}
    records=[]
    # Compare repairs both against the historical measured plan and the new plan.
    for label,base in [('stored_c10',measured),('new_c10',confirmed['assignments'])]:
        for case,ids in cases.items():
            print('Repair',label,case,flush=True)
            day=p['start']+timedelta(days=2)
            absent={i:[(day+timedelta(hours=12),day+timedelta(days=1,hours=12))] for i in ids}
            state=prepare_replan(p,base,absent,day+timedelta(hours=10))
            warm=greedy_replan(state); result=solve_replan(state,warm)
            assert not audit_replan(state,result)['errors']
            assert not verify_rows(p,result['assignments'],result['coverage'],absent)
            stored=payload(state,result)
            write(out/f'{label}_{case}.json',stored)
            records.append(dict(base=label,case=case,**result['metrics'],
                additions_only=result['additions_only_metrics'],audit=result['audit'],
                search_status=result['solver_status']))
    comparison=dict(imported=imported,fresh=fresh['metrics'],confirmed=confirmed['metrics'],
        historical_C10=oldmetrics,historical_replay=replay['metrics'],repairs=records,
        all_personnel_and_coverage_audits_passed=True,activated=False,
        all_three_new_plan_outages_fully_restored=all(r['additional_gap_hours']==r['additional_role_gap_hours']==r['additional_minimum_gap_hours']==0 for r in records if r['base']=='new_c10'),
        limitations=['C10 confirmation has extra historic search history','Reserve and leave credits only verified for 16–22 November 2026',
            'Incomplete base coverage and unconfirmed consents/training; no real deployment release'])
    write(out/'comparison.json',comparison)
    print(json.dumps(comparison,ensure_ascii=False,default=str),flush=True)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8'); main()
