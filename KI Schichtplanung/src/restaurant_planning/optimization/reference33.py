"""Isolierter synthetischer Phase-3.3-Test; niemals Originaldaten schreiben."""
from restaurant_planning.paths import planning_database
from collections import Counter
from copy import deepcopy
from datetime import datetime,timedelta
from fractions import Fraction
from pathlib import Path
import argparse
import hashlib
import json
import math
import platform
import xml.etree.ElementTree as ET

import pandas as pd
import ortools

from restaurant_planning.pipeline import ROOT
from .diagnostics import slot_flags,qualified,matching_size
from .domain import load_policy
from .eligibility import DAYS,contains_interval,weekly_intervals,week_cap
from .problem import build_problem
from .service import prepare,save_result
from .solver import solve,indices
from .partial import validate_assignments

SCENARIO_PATH=ROOT/'config/reference_phase33.json'


def protected_inputs():
    """Relative Prüfsummen der Quellen, Modelle, Originalprofile und Altberichte."""
    paths=list((ROOT/'data/raw').rglob('*'))+list((ROOT/'models').glob('*.joblib'))
    paths+=[planning_database(),ROOT/'config/planning.json',ROOT/'config/planning_phase3_original.json']
    paths += [p for p in (ROOT/'reports').rglob('*')
              if 'phase3_3' not in p.relative_to(ROOT/'reports').parts
              and 'node_modules' not in p.parts and '__pycache__' not in p.parts]
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(paths)) if p.is_file()}


def load_scenario(path=None):
    scenario=json.loads(Path(path or SCENARIO_PATH).read_text(encoding='utf-8'))
    if scenario.get('synthetic') is not True:
        raise ValueError('Referenzszenario muss ausdrücklich synthetisch sein')
    if set(scenario['opening_hours'])!={'F01','F02','F03','F04'}:
        raise ValueError('Referenzszenario muss alle vier Filialen enthalten')
    availability=scenario['additional_availability']
    if availability['population']!='adults_with_existing_independent_assignment_qualification' or availability['weekdays']!=DAYS:
        raise ValueError('Nicht unterstützte hypothetische Verfügbarkeit')
    # Validate times using the same interval parser as the personal filter.
    from restaurant_planning.models.time import interval
    begin,finish=interval(datetime.fromisoformat(scenario['start']).date(),availability['from'],availability['until'])
    if begin.date()!=finish.date() or finish<=begin:
        raise ValueError('Nur gleichentägige zusätzliche Verfügbarkeit unterstützt')
    return scenario


def prepare_reference(path=None):
    scenario=load_scenario(path)
    base_policy=load_policy()
    now=datetime.fromisoformat(scenario['planning_now'])
    base=prepare(scenario['start'],sorted(scenario['opening_hours']),policy=base_policy,now=now,
                 test_scenario={'opening_hours':scenario['opening_hours']})
    employees=deepcopy(base['employees'])
    changes=[]
    # Opening deltas are against the unchanged imported assumptions.
    from restaurant_planning.forecasting.data import load_data
    _,original_schedule=load_data((planning_database()).resolve())
    for branch,hours in scenario['opening_hours'].items():
        changes.append(dict(kind='opening_hours',entity=branch,before=list(original_schedule[branch]),after=hours,
                            reason='Hypothetischer Tagesbetrieb, alle sieben Tage',synthetic=True))
    addition=scenario['additional_availability']
    for employee in employees.values():
        if employee.minor(base['start'].date()) or not any(qualified(employee,r,base_policy) for r in base_policy['assignment_roles']):
            continue
        for d,weekday in enumerate(DAYS):
            day=base['start']+timedelta(days=d)
            begin=datetime.combine(day.date(),datetime.strptime(addition['from'],'%H:%M').time())
            finish=datetime.combine(day.date(),datetime.strptime(addition['until'],'%H:%M').time())
            if contains_interval(weekly_intervals(employee,'Verfügbarkeit',begin,finish),begin,finish):
                continue
            before=deepcopy([r for r in employee.details.get('Verfügbarkeit',[]) if r['wochentag']==weekday])
            row=dict(wochentag=weekday,verfuegbar_ab=addition['from'],verfuegbar_bis=addition['until'],bis_folgetag='Nein')
            employee.details.setdefault('Verfügbarkeit',[]).append(row)
            changes.append(dict(kind='additional_availability',entity=employee.id,date=day.date().isoformat(),
                before=before,after=row,reason='Nur hypothetische Ergänzung in der Referenzwoche',synthetic=True))
    policy=deepcopy(base_policy)
    policy['profile']=scenario['scenario_id']
    policy['synthetic_reference_scenario']=scenario
    policy['release_blockers'].append('SYNTHETIC REFERENCE: hypothetical availability and opening hours; never a real deployment confirmation')
    problem=build_problem(base['demand_frame'],base['schedule'],employees,policy,base['start'],base['end'],now)
    problem.update(demand_frame=base['demand_frame'],forecast_method=base['forecast_method'],data_fingerprint=base['data_fingerprint'])
    return problem,changes


def plan_reference(path=None):
    problem,changes=prepare_reference(path)
    result=solve(problem)
    result.update(scenario_id=problem['policy']['profile'],synthetic=True)
    return problem,result,changes


def audit_reference(problem,result):
    """Vom CP-Modell getrennte Prüfung; Stunden/Kosten nochmals aus UTC-Zeiten."""
    chosen=result['assignments']
    # Coverage deficits are acceptance failures, not personal-rule violations.
    # Evaluate them explicitly below, including for honestly labelled partial plans.
    errors=validate_assignments(problem,chosen)
    rows=[]
    for employee in problem['employees'].values():
        duties=[a for a in chosen if a.employee==employee.id]
        minutes=sum((a.shift.end_utc-a.shift.start_utc)-sum(
            int((b-a).total_seconds()/60) for a,b in a.shift.breaks) for a in duties)
        # No DST in this reference week; independent UTC totals must agree.
        if minutes!=sum(a.shift.minutes for a in duties): errors.append(f'{employee.id}: hours_mismatch')
        cost=Fraction(minutes*employee.wage_cents,6000)
        rows.append(dict(employee_id=employee.id,branch_id=employee.home,net_minutes=minutes,
                         net_hours=minutes/60,wage_cents=employee.wage_cents,wage_cost_eur=float(cost)))
    coverage=[]
    for slot in problem['slots']:
        active=[a for a in chosen if a.shift.branch==slot.branch and a.shift.covers(slot)]
        role_deficits={r:max(0,n-sum(a.role==r for a in active)) for r,n in slot.roles.items()}
        coverage.append(dict(branch_id=slot.branch,start=slot.start.isoformat(),required=slot.demand,assigned=len(active),
            shortage=max(0,slot.demand-len(active)),minimum_shortage=max(0,slot.minimum-len(active)),
            role_shortage=sum(role_deficits.values())))
    full=bool(coverage) and all(r['shortage']==r['minimum_shortage']==r['role_shortage']==0 for r in coverage)
    required=sum(r['required'] for r in coverage)/4
    uncovered=sum(r['shortage'] for r in coverage)/4
    computed=dict(required_staff_hours=required,covered_staff_hours=required-uncovered,
        uncovered_staff_hours=uncovered,coverage_ratio=(required-uncovered)/required if required else 1,
        unmet_minimum_staff_quarters=sum(r['minimum_shortage'] for r in coverage),
        unmet_role_staff_quarters=sum(r['role_shortage'] for r in coverage))
    for key,value in computed.items():
        if not math.isclose(value,result['metrics'].get(key,-1),abs_tol=1e-8): errors.append(f'{key}_mismatch')
    hours=sum(r['net_minutes'] for r in rows)/60
    cost=round(float(sum((Fraction(r['net_minutes']*r['wage_cents'],6000) for r in rows),Fraction())),2)
    if not math.isclose(hours,result['metrics'].get('staff_hours',-1),abs_tol=1e-8): errors.append('total_hours_mismatch')
    if not math.isclose(cost,result['metrics'].get('wage_cost_eur',-1),abs_tol=.01): errors.append('total_cost_mismatch')
    if result.get('complete')!=full or (result['status']=='COMPLETE')!=full: errors.append('false_complete_status')
    if result.get('legally_released') is not False: errors.append('false_legal_release')
    return dict(complete=full,synthetic=True,legally_released=False,errors=errors,checked_assignments=len(chosen),
        checked_slots=len(coverage),staff_hours=hours,wage_cost_eur=cost,
        required_staff_hours=required,covered_staff_hours=required-uncovered,
        uncovered_staff_quarters=sum(r['shortage'] for r in coverage),
        minimum_deficit_quarters=sum(r['minimum_shortage'] for r in coverage),
        role_deficit_quarters=sum(r['role_shortage'] for r in coverage),employee_accounting=rows)


def restaurant_metrics(problem,result):
    rows=[]
    for branch in sorted(problem['schedule']):
        slots=[r for r in result['coverage'] if r['branch_id']==branch]
        duties=[a for a in result['assignments'] if a.shift.branch==branch]
        demand=sum(r['required']*r['slot_hours'] for r in slots)
        covered=sum(min(r['required'],r['assigned'])*r['slot_hours'] for r in slots)
        rows.append(dict(branch_id=branch,required_staff_hours=demand,covered_staff_hours=covered,
            coverage_ratio=covered/demand if demand else 1,staff_hours=sum(a.shift.minutes for a in duties)/60,
            employees_scheduled=len({a.employee for a in duties}),
            minimum_deficit_quarters=sum(r['minimum_shortage'] for r in slots),
            role_deficit_quarters=sum(r['role_shortage'] for r in slots),
            wage_cost_eur=round(sum(a.shift.minutes*problem['employees'][a.employee].wage_cents/6000 for a in duties),2)))
    return rows


def diagnose_original():
    """Überlappende Ursachen, keine kausale Addition und kein Personalbedarfsbeweis."""
    scenario=load_scenario()
    problem=prepare(scenario['start'],sorted(scenario['opening_hours']),now=datetime.fromisoformat(scenario['planning_now']))
    saved=json.loads((ROOT/'reports/phase3_2/cp_sat/result.json').read_text(encoding='utf-8'))
    saved_coverage={(r['branch_id'],r['start']):r for r in saved['coverage']}
    cover,by_employee=indices(problem)
    details=[]
    for i,slot in enumerate(problem['slots']):
        people=[e for e in problem['employees'].values() if e.home==slot.branch]
        flags={e.id:slot_flags(e,slot,problem['policy'],problem['now']) for e in people}
        available={e.id for e in people if flags[e.id]['explicit_availability']}
        allowed={e.id for e in people if all(flags[e.id].values())}
        skilled={e.id for e in people if e.id in allowed and any(qualified(e,r,problem['policy']) for r in problem['policy']['assignment_roles'])}
        role_sets={r:{e.id for e in people if e.id in allowed and qualified(e,r,problem['policy'])} for r in slot.roles}
        instant_match=matching_size(role_sets,slot.roles)
        options=[problem['assignments'][j] for j in cover[i]]
        candidate_people={a.employee for a in options}
        candidate_match=matching_size({r:{a.employee for a in options if a.role==r} for r in slot.roles},slot.roles)
        original=saved_coverage[slot.branch,slot.start.isoformat()]
        open_start,open_end=scenario['opening_hours'][slot.branch]
        minute=slot.start.hour*60+slot.start.minute
        details.append(dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),required=slot.demand,
            assigned=original['assigned'],shortage=original['shortage'],source_available=len(available),
            after_personal_rules=len(allowed),qualified_people=len(skilled),instant_role_matching=instant_match,
            candidate_people=len(candidate_people),candidate_role_matching=candidate_match,
            missing_availability=len(available)<slot.demand,
            missing_qualification=(len(skilled)<len(allowed) and len(skilled)<slot.demand) or (len(allowed)>=sum(slot.roles.values()) and instant_match<sum(slot.roles.values())),
            missing_mandatory_roles=original['role_shortage']>0,
            outside_synthetic_daytime_opening=not open_start<=minute<open_end,
            personal_rule_reduction=len(allowed)<len(available),
            shift_model_reduction=len(candidate_people)<len(skilled) or candidate_match<instant_match,
            combined_week_limits_or_search=original['shortage']>0 and len(candidate_people)>=slot.demand and candidate_match==sum(slot.roles.values()),
            **{f'blocked_{rule}_people':sum(e in available and not f[rule] for e,f in flags.items())
               for rule in next(iter(flags.values())) if rule!='explicit_availability'}))
    frame=pd.DataFrame(details)
    summaries=[]
    fields=['missing_availability','missing_qualification','missing_mandatory_roles','outside_synthetic_daytime_opening',
            'personal_rule_reduction','shift_model_reduction','combined_week_limits_or_search']
    for branch,group in frame.groupby('branch_id'):
        gaps=group[group.shortage.gt(0)|group.missing_mandatory_roles]
        summaries.append(dict(branch_id=branch,original_opening_minutes=problem['schedule'][branch],
            opening_origin='synthetic FILIALEN_ANNAHMEN; not confirmed',
            uncovered_staff_hours=group.shortage.sum()/4,
            **{f'{field}_gap_slots':int(gaps[field].sum()) for field in fields},
            candidate_weekly_cap_hours=sum(week_cap(e,problem['policy'],problem['start'].date()) for e in problem['employees'].values() if e.home==branch and by_employee.get(e.id))/60,
            personal_filter_person_quarters={c:int(group[c].sum()) for c in group.columns if c.startswith('blocked_')}))
    return frame,summaries


def run(output=None,reuse=False):
    output=Path(output or ROOT/'reports/phase3_3').resolve()
    # An explicit output must never overwrite a prior reference or source tree.
    allowed=(ROOT/'reports/phase3_3').resolve()
    if output!=allowed and not allowed in output.parents:
        raise ValueError('Ausgabe ausschließlich unter reports/phase3_3 erlaubt')
    before=protected_inputs()
    output.mkdir(parents=True,exist_ok=True)
    diagnostic,causes=diagnose_original()
    diagnostic.to_csv(output/'original_slot_causes.csv',index=False)
    (output/'original_causes.json').write_text(json.dumps(causes,ensure_ascii=False,indent=2),encoding='utf-8')
    problem,changes=prepare_reference()
    problem['progress']=True
    print(f"Synthetische Referenz: {len(problem['assignments'])} Kandidaten",flush=True)
    if reuse:
        from .reporting32 import read_assignments
        payload=json.loads((output/'cp_sat/result.json').read_text(encoding='utf-8'))
        if payload['policy']!=problem['policy'] or payload['data_fingerprint']!=problem['data_fingerprint']:
            raise ValueError('Gespeicherter Plan gehört nicht zum aktuellen Referenzszenario')
        if payload['period_start']!=problem['start'].isoformat() or payload['period_end']!=problem['end'].isoformat():
            raise ValueError('Gespeicherter Plan hat einen anderen Zeitraum')
        result={k:v for k,v in payload.items() if k not in ['plan','policy','period_start','period_end','forecast_method','data_fingerprint']}
        result['assignments']=read_assignments(payload)
    else:
        result=solve(problem)
    checked=audit_reference(problem,result)
    if checked['errors']: raise RuntimeError(f"Referenzprüfung fehlgeschlagen: {checked['errors'][:10]}")
    result['scenario_id']=problem['policy']['profile']; result['synthetic']=True
    save_result(problem,result,output/'cp_sat')
    problem['demand_frame'].to_csv(output/'forecast_and_demand.csv',index=False)
    (output/'scenario_changes.json').write_text(json.dumps(changes,ensure_ascii=False,indent=2),encoding='utf-8')
    (output/'audit.json').write_text(json.dumps(checked,ensure_ascii=False,indent=2),encoding='utf-8')
    pd.DataFrame(checked['employee_accounting']).to_csv(output/'employee_accounting.csv',index=False)
    restaurants=restaurant_metrics(problem,result)
    pd.DataFrame(restaurants).to_csv(output/'restaurant_comparison.csv',index=False)
    after=protected_inputs()
    if before!=after: raise RuntimeError('Geschützte Originaleingaben oder Altberichte verändert')
    summary=dict(scenario=load_scenario(),status=result['status'],complete=result['complete'],synthetic=True,legally_released=False,
        metrics=result['metrics'],audit_errors=checked['errors'],changes_by_type=dict(Counter(r['kind'] for r in changes)),
        changed_employees=len({r['entity'] for r in changes if r['kind']=='additional_availability'}),
        protected_inputs_unchanged=True,protected_sha256=before,original_causes=causes,
        restaurants=restaurants,versions=dict(python=platform.python_version(),ortools=ortools.__version__),
        scenario_sha256=hashlib.sha256(SCENARIO_PATH.read_bytes()).hexdigest(),
        global_optimality_proven=result['coverage_optimality_proven'])
    tests=output/'tests.xml'
    if tests.exists():
        suite=ET.parse(tests).getroot().find('testsuite')
        summary['last_saved_test_run']={k:suite.get(k) for k in ['tests','failures','errors','skipped','time','timestamp']}
    (output/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    write_report(summary,output)
    print(json.dumps({k:v for k,v in summary.items() if k in ['status','complete','metrics','changes_by_type','changed_employees']},ensure_ascii=False),flush=True)
    return summary


def write_report(summary,output):
    m=summary['metrics']
    lines=['# Phase 3.3 – synthetische Referenzwoche','',
        '**Ausschließlich synthetischer Integrationstest. Keine reale Einsatzbestätigung oder Betriebsfreigabe.**','',
        f"Status: {summary['status']}; Bedarfsdeckung {m['coverage_ratio']:.2%}; offene Stunden {m['uncovered_staff_hours']:g}.",
        f"Netto-Planstunden {m['staff_hours']:g}; modellierte Bruttolohnkosten {m['wage_cost_eur']:.2f} EUR; eingesetzte Personen {m['employees_scheduled']}.",
        'Kosten = hinterlegter Bruttostundenlohn × produktive Nettozeit; keine Zuschläge/Arbeitgeberanteile oder Vergütungsfreigabe.','',
        f"Vertrags-Sollstundenunterschreitung {m['contract_shortfall_hours']:g} Stunden; kein Nachweis erfüllter Beschäftigungs-/Entgeltpflichten. COMPLETE bezeichnet ausschließlich die vollständige Bedarfs-/Pflichtrollendeckung im gewählten Regelprofil.",
        'Filialbezogene Bedarfsdeckung, Nettozeiten und Kosten: restaurant_comparison.csv. Kein globaler Optimalitätsnachweis für Kosten oder Überschussbesetzung.','',
        '## Getrennte Szenarioannahmen','',*['- '+s for s in summary['scenario']['assumptions']],'',
        f"Vier Öffnungsänderungen, {summary['changes_by_type'].get('additional_availability',0)} zusätzliche Wochenzeitfenster für {summary['changed_employees']} Personen. Keine zusätzlichen Qualifikationen benötigt.",
        'Jeder Delta-Eintrag mit Person/Filiale, Datum, vorherigem Wert, Ergänzung und Grund: scenario_changes.json. Zusätzliche Fenster wirken nur auf die in-memory-Kopie dieser Woche.','',
        '## Ursachen des unveränderten Ausgangslaufs','',
        'original_slot_causes.csv trennt für jede Viertelstunde fehlende positive Verfügbarkeit, fehlende eigenständige Qualifikation, tatsächliche Pflichtrollenlücken, Öffnungsannahmen, persönliche Vertrags-/Arbeitszeitfilter und Schichtmodellverluste.',
        'Die Ursachenindikatoren überlappen. Eine Viertelstunden-Obergrenze beweist keine gemeinsam erfüllbare Woche. combined_week_limits_or_search lässt Vertragskopplungen, Ruhe, Wochenbudgets und Suchlimit ausdrücklich ungetrennt; kein unbelegter Kausalnachweis.',
        'original_causes.json summiert die betroffenen Lücken-Viertelstunden je Filiale und Ursache sowie die Person-Viertelstunden je persönlichem Filter. candidate_weekly_cap_hours ist nur die Summe der Wochenobergrenzen von Personen mit mindestens einem Kandidaten, keine zeitlich verfügbare Deckung.',
        'F01: keine dokumentierte Verfügbarkeit 02–06 bei 24/7-Annahme. F02: Nachtlücken bei 06–02. F03: Küche insbesondere Mittwoch 19:30–23 und Sonntag 07–10. F04: Kassen-/Zweitpersonenlücken bei 07–01.',
        'Abwesenheiten, Schul-/Abrufbedingungen, Wochenend-/Nachtbereitschaft und Jugendgate reduzieren den Kandidatenraum; Mindestschichtlängen, Pausenlage und Start-Raster reduzieren die zeitpunktbezogene Obergrenze zusätzlich. Gemeinsame Grenzen bleiben im Solver zwingend.',
        'Die Tagesbetriebsreferenz entfernt einen großen Teil der Öffnungsstunden und ergänzt Verfügbarkeit; ihre Deckungsquote ist deshalb nicht als Verbesserung der Planung unter ursprünglichen Betriebsannahmen interpretierbar.','',
        '## Prüfung und Grenzen','',
        'audit.json prüft unabhängig vom CP-Modell den tatsächlichen Ergebnisplan: sämtliche Slots/Bedarfe/Pflichtrollen, Personalregeln, Kandidatenmitgliedschaft, Verfügbarkeit und Abwesenheiten; employee_accounting.csv rekonstruiert Netto-Minuten und Lohnkosten.',
        'Quellen, Datenbank, Modelle, Originalprofile und bisherige Berichte sind per SHA-256 unverändert; Nachweise: summary.json. Keine RF-Neuschulung. Alle 173 Stammpersonen bleiben vorhanden, Minderjährige bleiben ausgeschlossen; keine Mobilität erfunden.',
        'Der bestehende Regelumfang wird nicht erweitert oder gelockert. Vor-/Folgewoche, individuelle Tarif-/Feiertags-/Jugendfragen und weitere Freigabevorbehalte bleiben offen. Selbst COMPLETE setzt legally_released nicht auf true.',
        'Phase 4 wurde nicht implementiert. Der vollständige Referenztest ist eine technische Grundlage; Ausfallworkflow, feste laufende Dienste und vollständige Randwochenkonten sind nächste Aufgaben.','',
        '## Automatisierte Tests','',
        json.dumps(summary.get('last_saved_test_run',{'status':'Gesamttest noch nicht gespeichert'}),ensure_ascii=False),'',
        'Reproduktion: `.venv/Scripts/python.exe -m restaurant_planning.optimization.reference33`; Tests: `.venv/Scripts/python.exe -m pytest -q`.']
    (output/'planning_report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit-existing',action='store_true',help='Gespeicherten CP-SAT-Plan bei identischen Eingaben neu prüfen und Berichte aktualisieren, ohne erneute Suche')
    args=parser.parse_args()
    run(reuse=args.audit_existing)


if __name__=='__main__': main()
