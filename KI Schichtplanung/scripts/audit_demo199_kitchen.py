"""Read-only Demo199 incident audit; does not change planning logic or saved plans."""
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

from restaurant_planning.ui.saved_demo import load_saved_demo
from restaurant_planning.optimization.replanning import prepare_replan, greedy_replan, solve_replan
from restaurant_planning.optimization.replan_audit import effective_work, comparison, personnel_errors, audit_replan


def main():
    root = Path(__file__).resolve().parents[1]
    _, problem, base, _ = load_saved_demo(build_candidates=True)
    original = base['assignments']
    names = {i: e.attributes['vorname']+' '+e.attributes['nachname'] for i,e in problem['employees'].items()}
    philipp = next(i for i,n in names.items() if n == 'Philipp Novak')
    day = problem['start']
    state = prepare_replan(problem, original,
        {philipp: [(day+timedelta(hours=15,minutes=30),day+timedelta(hours=23))]},
        day+timedelta(hours=13))
    print('Prepared incident and candidates', flush=True)
    result = solve_replan(state, greedy_replan(state))
    print('Solved incident', flush=True)
    old = {a.key:a for a in original}
    new = {a.key:a for a in result['assignments']}
    people = sorted({a.employee for k,a in old.items() if k not in new} |
                    {a.employee for k,a in new.items() if k not in old})

    def duty(a):
        return dict(person=names[a.employee], employee=a.employee, role=a.role, branch=a.shift.branch,
                    start=a.shift.start.isoformat(),end=a.shift.end.isoformat(),
                    breaks=[[b.isoformat(),e.isoformat()] for b,e in a.shift.breaks])

    variants = {'outage': original, 'both': result['assignments']}
    for person in people:
        removed = {k for k,a in old.items() if k not in new and a.employee==person}
        added = [a for k,a in new.items() if k not in old and a.employee==person]
        variants['only '+names[person]] = [a for a in original if a.key not in removed]+added

    # Also isolate the two time edits within the reproduced Tessa duty.
    # These are explicit manual what-if candidates, checked at incident time.
    for person in people:
        left=[a for k,a in old.items() if k not in new and a.employee==person]
        right=[a for k,a in new.items() if k not in old and a.employee==person]
        if len(left)==len(right)==1:
            a,b=left[0],right[0]
            for label,shift in [('break only',replace(a.shift,key=a.shift.key+'|audit_break',breaks=b.shift.breaks)),
                                ('start only',replace(a.shift,key=a.shift.key+'|audit_start',start=b.shift.start))]:
                candidate=replace(a,shift=shift)
                # Admit only if the existing incident eligibility accepts it.
                from restaurant_planning.optimization.eligibility import eligibility
                reason=eligibility(problem['employees'][person],candidate.shift,candidate.role,
                                   problem['policy'],state['now_aware'],state['new_context'])
                if reason:
                    raise ValueError(f'{label}: {reason}')
                state['candidate_by_key'][candidate.key]=candidate
                variants[label+' '+names[person]]=[x for x in original if x.key!=a.key]+[candidate]

    report = dict(week=day.isoformat(), incident=state['now'].isoformat(),
        changes=[dict(person=names[i],before=[duty(a) for k,a in old.items() if k not in new and a.employee==i],
                      after=[duty(a) for k,a in new.items() if k not in old and a.employee==i]) for i in people],
        solver_audit=audit_replan(state,result),variants={})
    for label, chosen in variants.items():
        rows,metrics = comparison(state, chosen)
        intervals=[]
        for slot,row in zip(problem['slots'],rows):
            if slot.branch!='F01' or not day+timedelta(hours=18)<=slot.start<day+timedelta(hours=20):
                continue
            active=[a for a in chosen if a.shift.branch==slot.branch and
                    any(b<=slot.start and e>=slot.end for b,e in effective_work(a,state['absences']))]
            intervals.append(dict(start=slot.start.strftime('%H:%M'),end=slot.end.strftime('%H:%M'),
                kitchen=[names[a.employee] for a in active if a.role=='KUECHE'],
                other_roles=[dict(person=names[a.employee],role=a.role) for a in active if a.role!='KUECHE'],
                kitchen_required=slot.roles['KUECHE'],assigned=row['assigned'],required=slot.demand,
                role_shortage=row['role_shortage']))
        report['variants'][label]=dict(metrics=metrics,personnel_errors=personnel_errors(state,chosen),
            complete=all(r['complete'] for r in rows),gaps=[r for r in rows if not r['complete']],intervals=intervals)
    target=root/'reports/demo199_kitchen_incident_audit.json'
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='variants'},ensure_ascii=False,indent=2))
    for label,v in report['variants'].items():
        print(label,json.dumps(dict(complete=v['complete'],errors=v['personnel_errors'],metrics=v['metrics']),ensure_ascii=False))
    print(json.dumps(report['variants']['outage']['intervals'],ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
