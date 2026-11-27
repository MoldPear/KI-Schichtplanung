"""Reproduzierbare Ursachenanalyse; keine Freigaben oder Rohdatenänderungen."""
from restaurant_planning.paths import planning_database
from collections import Counter,defaultdict
from datetime import datetime,timedelta,time
from pathlib import Path
from copy import deepcopy
from zoneinfo import ZoneInfo
import json
import hashlib
import sqlite3
import pandas as pd
from restaurant_planning.pipeline import ROOT
from .service import prepare
from .domain import Shift,Assignment,PlanningContext,load_policy
from .eligibility import weekly_intervals,contains_interval,eligibility,overlap,week_cap

START=datetime(2026,11,16)
NOW=datetime(2026,11,11,18,tzinfo=ZoneInfo('Europe/Berlin'))


def matching_size(role_sets,requirements):
    """Maximale Rollenbesetzung mit verschiedenen Personen, keine Doppelzählung."""
    assigned={}
    positions=[role for role,count in requirements.items() for _ in range(count)]
    def place(pos,seen):
        for employee in sorted(role_sets.get(positions[pos],set())):
            if employee in seen: continue
            seen.add(employee)
            if employee not in assigned or place(assigned[employee],seen):
                assigned[employee]=pos; return True
        return False
    return sum(place(pos,set()) for pos in range(len(positions)))


def slot_flags(employee,slot,policy,now):
    """Unabhängige Bedingungen für eine Viertelstunde, keine Schicht-Freigabe.

    Pausen, Mindesteinsatzdauer, Tages-/Wochenbudgets und Ruhezeiten werden erst
    durch echte Kandidaten/CP-SAT geprüft. Dies ist eine optimistische Obergrenze.
    """
    a=employee.attributes; begin,end=slot.start,slot.end
    absence=any(r['status']=='Genehmigt' and overlap(begin,end,datetime.combine(datetime.fromisoformat(r['von']).date(),time()),
              datetime.combine(datetime.fromisoformat(r['bis']).date()+timedelta(days=1),time())) for r in employee.details.get('Abwesenheiten',[]))
    school={s.date() for s,_ in weekly_intervals(employee,'Schulzeiten',begin,end)}
    valid=a['status']=='Aktiv' and begin.date()>=datetime.fromisoformat(a['vertrag_seit']).date() and (not a.get('vertrag_befristet_bis') or end<=datetime.combine(datetime.fromisoformat(a['vertrag_befristet_bis']).date()+timedelta(days=1),time()))
    flags=dict(active_contract=valid,
        youth_gate=not employee.minor(begin.date()) or (policy['include_minors'] and employee.id in policy['confirmed_youth_eligibility']),
        explicit_availability=contains_interval(weekly_intervals(employee,'Verfügbarkeit',begin,end),begin,end),
        weekend_gate=begin.weekday()<5 or a.get('wochenendverfuegbar_grundsaetzlich')=='Ja',
        night_gate=6<=begin.hour<23 or a.get('bereitschaft_nachtschicht')=='Ja',
        approved_absence=not absence,school_day=begin.date() not in school)
    if a.get('arbeit_auf_abruf')=='Ja':
        call=employee.details.get('Abrufvereinbarungen',[])
        flags['on_call_contract']=len(call)==1
        flags['on_call_reference']=contains_interval(weekly_intervals(employee,'Abruf-Referenzfenster',begin,end),begin,end)
        flags['on_call_notice']=len(call)==1 and (begin.replace(tzinfo=ZoneInfo('Europe/Berlin'))-now)>=timedelta(days=int(call[0]['gesetzliche_ankundigungsfrist_tage']))
        flags['on_call_validity']=len(call)==1 and begin.date()>=datetime.fromisoformat(call[0]['gueltig_ab']).date()
    else:
        flags.update(on_call_contract=True,on_call_reference=True,on_call_notice=True,on_call_validity=True)
    return flags


def qualified(employee,role,policy):
    return any(r['qualifikation_code']==role and r['status']=='Aktiv' and float(r['niveau'])>=policy['qualification_min_level'] for r in employee.details.get('Qualifikationen',[]))


def candidate_coverage(problem):
    by_slot=defaultdict(lambda:defaultdict(set)); by_employee=Counter()
    for assignment in problem['assignments']:
        by_employee[assignment.employee]+=1
        for begin,end in assignment.shift.work:
            t=begin
            while t<end:
                by_slot[assignment.shift.branch,t][assignment.role].add(assignment.employee)
                t+=timedelta(minutes=15)
    return by_slot,by_employee


def compress_intervals(rows,fields):
    """Nur direkt angrenzende Intervalle mit gleichen Befunden zusammenfassen."""
    result=[]
    for row in sorted(rows,key=lambda r:(r['branch_id'],r.get('employee_id',''),r['start'])):
        same=result and result[-1]['branch_id']==row['branch_id'] and result[-1]['end']==row['start'] and all(result[-1].get(k)==row.get(k) for k in fields)
        if same:
            result[-1]['end']=row['end']; result[-1]['quarters']+=1
        else: result.append(dict(row,quarters=1))
    return result


def write_table(path,rows):
    pd.DataFrame(rows).to_csv(path,index=False,encoding='utf-8-sig')


def run(output=None):
    directory=Path(output or ROOT/'reports/phase3/diagnostics'); directory.mkdir(parents=True,exist_ok=True)
    raw_hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'data/raw').rglob('*') if p.is_file()}
    policy_hash=hashlib.sha256((ROOT/'config/planning.json').read_bytes()).hexdigest()
    policy=load_policy()
    problem=prepare(START,['F01','F02','F03','F04'],policy=policy,now=NOW)
    by_slot,by_employee=candidate_coverage(problem)
    employees=problem['employees']; slots=problem['slots']
    details=[]; bottlenecks=[]; conflicts=[]; sensitivities=[]; slot_counts=defaultdict(Counter)
    independent=defaultdict(lambda:defaultdict(set))
    chain=defaultdict(lambda:defaultdict(set))
    role_coverage=defaultdict(Counter)
    for slot in slots:
        local=[e for e in employees.values() if e.home==slot.branch]
        flags={e.id:slot_flags(e,slot,policy,NOW) for e in local}
        current={e.id for e in local}
        for name in next(iter(flags.values())):
            passing={e for e,f in flags.items() if f[name]}
            independent[slot.branch][name].update(set(flags)-passing)
            current &= passing
            chain[slot.branch][name].update(current)
        raw_available={e for e,f in flags.items() if f['explicit_availability']}
        all_gates={e for e,f in flags.items() if all(f.values())}
        roles={r:{e for e in all_gates if qualified(employees[e],r,policy)} for r in policy['role_requirements']}
        source_roles={r:{e for e in raw_available if qualified(employees[e],r,policy)} for r in policy['role_requirements']}
        candidate_roles=by_slot[slot.branch,slot.start]
        candidate_people=set().union(*candidate_roles.values()) if candidate_roles else set()
        required=sum(slot.roles.values())
        matched=matching_size(roles,slot.roles)
        candidate_matched=matching_size(candidate_roles,slot.roles)
        anyrole=set().union(*roles.values()) if roles else set()
        adult_any_skill={e for e in all_gates if any(q['status']=='Aktiv' and q['niveau']>=2 for q in employees[e].details.get('Qualifikationen',[]))}
        # R04 ist eine synthetische Schulpflichtannahme, keine individuelle Freigabe.
        # Sensitivität zählt nur potentielle Viertelstunden, erstellt keinen Jugendplan.
        young_safe={e for e,f in flags.items() if all(value for name,value in f.items() if name!='youth_gate')
                    and (not employees[e].minor(slot.start.date()) or (slot.start.weekday()<5 and 6<=slot.start.hour<20))}
        young_roles={r:{e for e in young_safe if qualified(employees[e],r,policy)} for r in slot.roles}
        # Globale Quellverfügbarkeit ist nur eine Obergrenze, keine Mobilitätsfreigabe.
        global_explicit={e.id for e in employees.values() if contains_interval(weekly_intervals(e,'Verfügbarkeit',slot.start,slot.end),slot.start,slot.end)}
        sensitivities.append(dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),
            current_hard_possible=len(candidate_people)>=slot.minimum and candidate_matched>=required,
            ideal_template_upper_bound_possible=len(anyrole)>=slot.minimum and matched>=required,
            additional_roles_upper_bound_possible=len(adult_any_skill)>=slot.minimum and matched>=required,
            youth_approval_upper_bound_possible=len(young_safe)>=slot.minimum and matching_size(young_roles,slot.roles)>=required,
            global_source_availability_count=len(global_explicit)))
        for e in all_gates: slot_counts[e]['legal_slot_hours']+=.25
        for e in anyrole: slot_counts[e]['qualified_slot_hours']+=.25
        for e in candidate_people: slot_counts[e]['candidate_cover_hours']+=.25
        for e in raw_available: slot_counts[e]['advertised_open_hours']+=.25
        for e in raw_available:
            for reason in ['weekend_gate','night_gate','youth_gate','approved_absence','school_day','on_call_reference']:
                if not flags[e][reason]: slot_counts[e][f'blocked_{reason}_hours']+=.25
            if not flags[e]['weekend_gate'] or not flags[e]['night_gate']:
                conflicts.append(dict(employee_id=e,branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),
                    weekend_conflict=not flags[e]['weekend_gate'],night_conflict=not flags[e]['night_gate']))
        row=dict(branch_id=slot.branch,start=slot.start.isoformat(),end=slot.end.isoformat(),minimum=slot.minimum,demand=slot.demand,
                 advertised_available=len(raw_available),available_after_gates=len(all_gates),qualified_any=len(anyrole),
                 kassier=len(roles['KASSE']),kitchen=len(roles['KUECHE']),matched_roles=matched,
                 candidate_people=len(candidate_people),candidate_kassier=len(candidate_roles.get('KASSE',set())),
                 candidate_kitchen=len(candidate_roles.get('KUECHE',set())),candidate_matched_roles=candidate_matched,
                 advertised_ids=','.join(sorted(raw_available)),eligible_ids=','.join(sorted(all_gates)),
                 candidate_ids=','.join(sorted(candidate_people)))
        details.append(row)
        if len(candidate_people)<slot.minimum or candidate_matched<required:
            if len(raw_available)<slot.minimum:
                category='DATENLUECKE_VERFUEGBARKEIT'
            elif len(all_gates)<slot.minimum or matched<required:
                category='DATENKONFLIKT_ODER_UNBESTAETIGTE_ANFORDERUNG'
            else:
                category='SCHICHTVORLAGEN_KONFIGURATION'
            bottlenecks.append(dict(row,category=category,
                source_kassier=len(source_roles['KASSE']),source_kitchen=len(source_roles['KUECHE'])))
    employee_rows=[]
    for e in employees.values():
        role_ok=any(qualified(e,r,policy) for r in policy['role_requirements'])
        row=dict(employee_id=e.id,branch_id=e.home,name=e.attributes['vorname']+' '+e.attributes['nachname'],
            active=e.attributes['status']=='Aktiv',minor=e.minor(START.date()),contract_hours=e.target/60,
            maximum_hours=week_cap(e,policy,START.date())/60,availability_rows=len(e.details.get('Verfügbarkeit',[])),
            missing_weekdays=','.join(d for d in ['Mo','Di','Mi','Do','Fr','Sa','So'] if d not in {r['wochentag'] for r in e.details.get('Verfügbarkeit',[])}),
            qualified_kassier=qualified(e,'KASSE',policy),qualified_kitchen=qualified(e,'KUECHE',policy),
            night_yes=e.attributes.get('bereitschaft_nachtschicht')=='Ja',weekend_yes=e.attributes.get('wochenendverfuegbar_grundsaetzlich')=='Ja',
            on_call=e.attributes.get('arbeit_auf_abruf')=='Ja',candidate_count=by_employee[e.id],**slot_counts[e.id])
        if by_employee[e.id]: reason='EINSETZBAR_IN_MINDESTENS_EINER_VORLAGE'
        elif not row['active']: reason='INAKTIV'
        elif row['minor']: reason='JUGEND_FREIGABE_FEHLT'
        elif not role_ok: reason='KEINE_EIGENSTAENDIGE_KASSEN_ODER_KUECHENQUALIFIKATION'
        elif not row.get('advertised_open_hours',0): reason='KEIN_EXPLIZITES_FENSTER_WAEHREND_OEFFNUNG'
        elif not row.get('qualified_slot_hours',0): reason='ALLE_ZEITFENSTER_DURCH_KONKRETE_FILTER_GESPERRT'
        else: reason='KEINE_PASSENDE_SCHICHTVORLAGE'
        row['week_result']=reason
        row['independent_any_skill']=any(q['status']=='Aktiv' and q['niveau']>=2 for q in e.details.get('Qualifikationen',[]))
        for column in ['legal_slot_hours','qualified_slot_hours','candidate_cover_hours','advertised_open_hours',
                       'blocked_approved_absence_hours','blocked_youth_gate_hours','blocked_school_day_hours',
                       'blocked_night_gate_hours','blocked_weekend_gate_hours','blocked_on_call_reference_hours']:
            row.setdefault(column,0)
        employee_rows.append(row)
    summaries=[]
    for branch in problem['schedule']:
        rows=[r for r in employee_rows if r['branch_id']==branch]
        relevant=[s for s in slots if s.branch==branch]
        summaries.append(dict(branch_id=branch,staff=len(rows),active=sum(r['active'] for r in rows),adults=sum(not r['minor'] for r in rows),
            minors=sum(r['minor'] for r in rows),contract_hours=sum(r['contract_hours'] for r in rows),
            adults_independent_roles=sum(not r['minor'] and (r['qualified_kassier'] or r['qualified_kitchen']) for r in rows),
            employees_with_candidates=sum(r['candidate_count']>0 for r in rows),excluded_whole_week=sum(r['candidate_count']==0 for r in rows),
            contract_hours_with_candidates=sum(r['contract_hours'] for r in rows if r['candidate_count']>0),
            minimum_staff_hours=sum(s.minimum*.25 for s in relevant),forecast_staff_hours=sum(s.demand*.25 for s in relevant),
            opening_hours=len(relevant)*.25,night_yes=sum(r['night_yes'] for r in rows),weekend_yes=sum(r['weekend_yes'] for r in rows),
            kassier_independent=sum(r['qualified_kassier'] for r in rows),kitchen_independent=sum(r['qualified_kitchen'] for r in rows)))
    stages=[]
    for branch,groups in chain.items():
        for name,survived in groups.items(): stages.append(dict(branch_id=branch,stage=name,employees_surviving_at_least_one_open_slot=len(survived),independently_affected_any_open_slot=len(independent[branch][name])))
    compressed=compress_intervals(bottlenecks,['minimum','demand','advertised_available','available_after_gates','qualified_any','kassier','kitchen','matched_roles','candidate_people','candidate_kassier','candidate_kitchen','candidate_matched_roles','category','advertised_ids','eligible_ids','candidate_ids'])
    contradiction_intervals=compress_intervals(conflicts,['employee_id','weekend_conflict','night_conflict'])
    write_table(directory/'restaurant_summary.csv',summaries)
    write_table(directory/'employee_restrictions.csv',employee_rows)
    write_table(directory/'restriction_funnel.csv',stages)
    write_table(directory/'all_open_slots.csv',details)
    write_table(directory/'bottlenecks_15min.csv',bottlenecks)
    write_table(directory/'bottlenecks_intervals.csv',compressed)
    write_table(directory/'availability_flag_conflicts.csv',contradiction_intervals)
    write_table(directory/'sensitivity_15min.csv',sensitivities)
    sensitivity_summary=[]
    for branch in problem['schedule']:
        subset=[r for r in sensitivities if r['branch_id']==branch]
        sensitivity_summary.append(dict(branch_id=branch,**{f'uncoverable_quarters__{key}':sum(not r[key] for r in subset) for key in
            ['current_hard_possible','ideal_template_upper_bound_possible','additional_roles_upper_bound_possible','youth_approval_upper_bound_possible']},
            zero_available_any_restaurant=sum(r['global_source_availability_count']==0 for r in subset)))
    write_table(directory/'sensitivity_summary.csv',sensitivity_summary)
    fit_rows=template_fit(problem)
    write_table(directory/'template_fit.csv',fit_rows)
    # Explizite Quellbelege der Öffnungszeiten, fehlender Wochentage und Grenzen.
    with sqlite3.connect(planning_database()) as db:
        opening_sources=[dict(source_path=r[0],source_kind=r[1],sheet='FILIALEN_ANNAHMEN',**json.loads(r[2])) for r in db.execute(
            "SELECT s.path,s.kind,r.attributes FROM reference_data r JOIN sources s ON s.id=r.source_id WHERE r.category='FILIALEN_ANNAHMEN'")]
        definitions=[json.loads(r[0]) for r in db.execute("SELECT attributes FROM reference_data WHERE category='Datenwörterbuch'")]
    (directory/'source_evidence.json').write_text(json.dumps(dict(opening_sources=opening_sources,
        availability_definitions=[r for r in definitions if r.get('Tabelle')=='Verfügbarkeit'],
        absent_row_explicit_semantics_found=False,
        interpretation='Fehlende Zeile liefert keine positive Verfügbarkeitsbestätigung. Keine automatische Vollverfügbarkeit; bekannte Vortagsfenster über Mitternacht bleiben wirksam.'),ensure_ascii=False,indent=2),encoding='utf-8')
    result=dict(period_start=START.isoformat(),period_end=problem['end'].isoformat(),diagnostic_as_of=NOW.isoformat(),
        restaurants=summaries,excluded_reasons={b:dict(Counter(r['week_result'] for r in employee_rows if r['branch_id']==b)) for b in problem['schedule']},
        bottleneck_quarters=len(bottlenecks),bottleneck_categories=dict(Counter(r['category'] for r in bottlenecks)),
        advertised_but_flag_conflicting_employees=len({r['employee_id'] for r in conflicts}),
        sensitivity_summary=sensitivity_summary,missing_employee_weekday_rows=sum(7-r['availability_rows'] for r in employee_rows),
        no_availability_rows=sum(r['availability_rows']==0 for r in employee_rows),
        template_windows_improvable=sum(r['additional_net_minutes']>0 for r in fit_rows),
        sum_hypothetical_extra_net_minutes=sum(r['additional_net_minutes'] for r in fit_rows),
        policy_sha256=policy_hash,
        raw_sha256=raw_hashes,
        policy_unchanged=policy_hash==hashlib.sha256((ROOT/'config/planning.json').read_bytes()).hexdigest(),
        raw_unchanged=all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in raw_hashes.items()))
    (directory/'summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    from .diagnostic_report import render
    render(directory)
    print(json.dumps(result,ensure_ascii=False,indent=2),flush=True)
    return problem,result


def template_fit(problem):
    """Maximal passende Netto-Vorlage je offenem Verfügbarkeitssegment.

    Keine Summierung als zusätzliche Wochenkapazität: Ruhe, Verträge und
    Überschneidungen können diese theoretischen Einzelverbesserungen begrenzen.
    """
    rows=[]; policy=problem['policy']
    by_branch=defaultdict(set)
    for slot in problem['slots']: by_branch[slot.branch].add(slot.start)
    for e in problem['employees'].values():
        if e.minor(problem['start'].date()): continue
        for begin,end in weekly_intervals(e,'Verfügbarkeit',problem['start'],problem['end']):
            start=max(begin,problem['start']); finish=min(end,problem['end'])
            segments=[]; cursor=start
            while cursor<finish:
                if cursor in by_branch[e.home]:
                    a=cursor
                    while cursor<finish and cursor in by_branch[e.home]: cursor+=timedelta(minutes=15)
                    segments.append((a,cursor))
                else: cursor+=timedelta(minutes=15)
            for a,b in segments:
                span=int((b-a).total_seconds()/60)
                def best(templates): return max([0]+[net for net in templates if net+(30 if net>360 else 0)<=span])
                current=best(policy['shift_net_minutes']); expanded=best(range(180,481,30))
                rows.append(dict(employee_id=e.id,branch_id=e.home,start=a.isoformat(),end=b.isoformat(),span_minutes=span,
                    current_max_net_minutes=current,expanded_max_net_minutes=expanded,additional_net_minutes=expanded-current))
    return rows


if __name__=='__main__': run()
