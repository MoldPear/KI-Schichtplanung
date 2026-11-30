"""Wochenplanung, unveränderliche Szenarioartefakte und Excel-Export."""
from restaurant_planning.paths import planning_database
from dataclasses import asdict
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from io import BytesIO
import argparse
import copy
import hashlib
import json
import sqlite3
import time
import joblib
import pandas as pd
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter
from restaurant_planning.pipeline import ROOT
from restaurant_planning.forecasting.data import load_data,fingerprint
from restaurant_planning.forecasting.model import forecast
from restaurant_planning.capacity import derive_staff,CapacityAssumptions
from .domain import load_policy,validate_policy,PlanningContext
from .problem import load_employees,build_problem
from .solver import solve,baseline


def apply_test_scenario(policy,schedule,scenario):
    """Nur explizite Tests der unbestätigten Betriebsannahmen, keine Personalregeln."""
    policy=copy.deepcopy(policy); schedule=copy.deepcopy(schedule)
    if scenario is None: return policy,schedule
    if not isinstance(scenario,dict): raise ValueError('Testszenario muss ein JSON-Objekt sein')
    if set(scenario)-{'opening_hours','role_requirements'}: raise ValueError('Testszenario darf nur Öffnungszeiten und Rollenanforderungen verändern')
    opening=scenario.get('opening_hours',{})
    if not isinstance(opening,dict): raise ValueError('opening_hours muss ein Objekt je Restaurant sein')
    for branch,hours in opening.items():
        if branch not in schedule or not isinstance(hours,list) or len(hours)!=2 or any(type(m) is not int or m<0 or m>=1440 or m%15 for m in hours):
            raise ValueError('Test-Öffnungszeiten: bekannte Filiale und zwei Minutenwerte 0..1439 auf 15-Minuten-Raster erforderlich')
        schedule[branch]=tuple(hours)
    roles=scenario.get('role_requirements')
    if roles is not None:
        if not isinstance(roles,dict): raise ValueError('role_requirements muss ein Objekt je Pflichtrolle sein')
        if set(roles)!=set(policy['role_requirements']): raise ValueError('Nur bestehende Pflichtrollen sind im Testszenario erlaubt')
        policy['role_requirements']=roles
    policy['test_scenario']=scenario
    policy['profile']='UNCONFIRMED_TEST_SCENARIO'
    policy['release_blockers'].append('Unconfirmed test opening hours / role requirements; original configuration retained')
    return validate_policy(policy),schedule


def prepare(start,branches,method='random_forest',policy=None,now=None,context=None,test_scenario=None,*,database=None,model_path=None,week_document=None,_build_candidates=True):
    policy=copy.deepcopy(policy or load_policy())
    now=now or datetime.now(ZoneInfo('Europe/Berlin'))
    if now.tzinfo is None: raise ValueError('Aktueller Zeitpunkt muss eine Zeitzone besitzen')
    start=datetime.combine(pd.Timestamp(start).date(),datetime.min.time())
    if start.date()<=now.astimezone(ZoneInfo('Europe/Berlin')).date(): raise ValueError('Neue Wochenpläne müssen nach dem heutigen Tag beginnen')
    if start.weekday()!=0: raise ValueError('Planungsbeginn muss ein Montag sein')
    end=start+timedelta(days=7)
    database=Path(database or planning_database()).resolve()
    weekly=None
    if week_document is not None:
        from .week_context import load_week
        if policy.get('strategy')!='c10_v1' or database==(planning_database()).resolve():
            raise ValueError('Datierter Kontext benötigt eine separate C10-Personalbasis')
        weekly=load_week(database,start,branches,week_document)
    data,schedule=load_data(database)
    data_hash=fingerprint(data,schedule)
    policy,schedule=apply_test_scenario(policy,schedule,test_scenario)
    validate_policy(policy)
    if weekly is not None and 'forecast' in week_document:
        from .week_context import dated_forecast
        if method!='random_forest':
            raise ValueError('Datierte Prognose erfordert Random Forest')
        predicted=dated_forecast(week_document['forecast'],start,end,branches,schedule,now)
    else:
        bundle=joblib.load(model_path or ROOT/'models/demand_production.joblib')
        if data_hash!=bundle['data_fingerprint']: raise ValueError('Prognosemodell ist veraltet; erneut trainieren')
        origin=pd.Timestamp(bundle['forecast_origin'])
        days=(pd.Timestamp(end)-origin).days
        if not 1<=days<=bundle['max_horizon_days'] or start<pd.Timestamp(origin).to_pydatetime(): raise ValueError('Ganze Planwoche muss innerhalb des 31-Tage-Prognosehorizonts liegen')
        if not branches or not set(branches).issubset(schedule): raise ValueError('Ungültige Restaurantauswahl')
        predicted=forecast(bundle['model'],data,schedule,origin,days,method)
        predicted=predicted[(predicted.timestamp>=start)&(predicted.timestamp<end)&predicted.branch_id.isin(branches)]
    demand=derive_staff(predicted,CapacityAssumptions(policy['orders_per_employee_hour'],policy['minimum_staff']))
    # Legacy fallback always uses the original tables, even when handed a test
    # database containing C10 versions. Never select C10 while dropping reserve.
    employees=load_employees(database,as_of=start.date()) if policy.get('strategy')=='c10_v1' else load_employees(database)
    # Andere Filialen liefern nur Personal, wenn explizite Bestätigungen vorhanden sind.
    employees={k:e for k,e in employees.items() if e.home in branches or policy['confirmed_mobility']}
    basis=None
    if policy.get('strategy')=='c10_v1':
        from .personnel_basis import version_context
        if database==(planning_database()).resolve(): raise ValueError('C10 benötigt eine separate Testdatenbank; keine Aktivierung')
        supplied,basis=weekly[:2] if weekly is not None else version_context(database,start,branches)
        if weekly is not None:
            basis['week_context_sha256']=hashlib.sha256(json.dumps(week_document,sort_keys=True).encode()).hexdigest()
            basis['confirmations']=dict(week_document['confirmations'])
            basis['forecast_source']=(week_document['forecast']['source'] if 'forecast' in week_document
                                      else str(model_path or ROOT/'models/demand_production.joblib'))
        if context is not None: raise ValueError('C10-Reservekontext wird aus der geprüften Personalversion geladen')
        context=supplied
    options={} if _build_candidates else {'_build_candidates':False}
    problem=build_problem(demand,schedule,employees,policy,start,end,now,context or PlanningContext(),**options)
    if weekly is not None:
        from .week_context import boundary_conflict
        problem['adjacent_by_person']={}
        for duty in weekly[2]:
            problem['adjacent_by_person'].setdefault(duty.employee,[]).append(duty)
        if any(boundary_conflict(problem,a) for a in context.reserve):
            raise ValueError('Reserve kollidiert mit einem Randdienst')
        problem['assignments']=[a for a in problem['assignments'] if not boundary_conflict(problem,a)]
    if basis:
        from .c10_audit import errors
        invalid=errors(problem,[])
        if invalid: raise ValueError('Ungültige Reserve / Personalbasis: '+str(invalid[:8]))
        problem['personnel_basis']=basis
    problem['demand_frame']=demand
    problem['forecast_method']=method
    problem['data_fingerprint']=data_hash
    return problem


def plan_rows(problem,result):
    rows=[]
    for a in sorted(result['assignments'],key=lambda a:(a.shift.start,a.shift.branch,a.employee)):
        e=problem['employees'][a.employee]
        rows.append(dict(employee_id=a.employee,name=e.attributes['vorname']+' '+e.attributes['nachname'],branch_id=a.shift.branch,role=a.role,
            start=a.shift.start.isoformat(),end=a.shift.end.isoformat(),start_utc=datetime.fromtimestamp(a.shift.start_utc*60,ZoneInfo('UTC')).isoformat(),
            end_utc=datetime.fromtimestamp(a.shift.end_utc*60,ZoneInfo('UTC')).isoformat(),
            breaks='; '.join(f'{s.isoformat()} – {e.isoformat()}' for s,e in a.shift.breaks),net_hours=a.shift.minutes/60,
            wage_cost_eur=round(a.shift.minutes*e.wage_cents/6000,2),shift_key=a.key))
    return rows


def week_rows(problem,result):
    """Klassischer Dienstplan: eine Zeile je vorhandener Person, sieben Tage."""
    grouped={}
    for a in result['assignments']: grouped.setdefault(a.employee,[]).append(a)
    rows=[]
    for e in sorted(problem['employees'].values(),key=lambda e:(e.home,e.id)):
        items=grouped.get(e.id,[])
        row=dict(Filiale=e.home,ID=e.id,Mitarbeiter=e.attributes['vorname']+' '+e.attributes['nachname'])
        for d,label in enumerate(['Mo','Di','Mi','Do','Fr','Sa','So']):
            day=problem['start'].date()+timedelta(days=d)
            duties=[]
            for a in sorted(items,key=lambda a:a.shift.start):
                if a.shift.start.date()!=day:
                    if d==0 and a.shift.start<problem['start']<a.shift.end:
                        s=a.shift
                        duties.append(f"{s.start:%d.%m. %H:%M}–{s.end:%d.%m. %H:%M} {a.role} [{s.branch}]; eingehender Randdienst")
                    continue
                s=a.shift; suffix=' (+1)' if s.end.date()>day else ''
                pause=sum((b-a).total_seconds()/60 for a,b in s.breaks)
                duties.append(f"{s.start:%H:%M}–{s.end:%H:%M}{suffix} {a.role} [{s.branch}]; Pause {pause:g} min")
            row[f'{label} {day:%d.%m.}']='\n'.join(duties) or '—'
        row['Netto-Stunden']=sum(a.shift.minutes for a in items)/60
        if problem.get('scenario_id'):
            from .c10_rules import footprint
            row['Netto-Stunden']=sum(n for a in items for day,n in footprint(a).items()
                                    if problem['start'].date()<=day<problem['end'].date())/60
        rows.append(row)
    return rows


def export_excel(problem,result):
    """Excel-Ausgabe des Programms; Quelldateien werden niemals geöffnet/schreibend verändert."""
    reference_digest = None
    if result.get('reference_plan_used'):
        reference_digest = problem.get('original_provenance', {}).get('reference_sha256')
        if not isinstance(reference_digest, str) or not reference_digest:
            raise ValueError('Referenzplan ohne geprüfte Herkunftsprüfsumme. Bitte den Referenzplan erneut laden und prüfen lassen.')
    workbook=Workbook(); workbook.remove(workbook.active)
    sheets={'Wochenübersicht':week_rows(problem,result),'Dienstplan':plan_rows(problem,result),'Besetzung':result['coverage'],'Stunden':result['employee_hours'],
            'Konflikte':result['conflicts'],'Hinweise':[dict(key='status',value=result['status']),dict(key='legal_release',value=False),
                dict(key='forecast_method',value=problem.get('forecast_method','fixture')),
                dict(key='period',value=f"{problem['start']} / {problem['end']}"),
                *[dict(key=f'policy.{key}',value=json.dumps(value,ensure_ascii=False)) for key,value in problem['policy'].items() if key!='sources'],
                *[dict(key=f'source.{key}',value=value) for key,value in problem['policy']['sources'].items()],
                *[dict(key='release_blocker',value=x) for x in result['release_blockers']]]}
    if problem.get('personnel_basis'):
        sheets['Reserve']=plan_rows(problem,dict(assignments=problem['context'].reserve))
        sheets['Hinweise'] += [dict(key='personnel_basis',value=problem['personnel_basis']),
            dict(key='leave_credit_minutes',value=problem['context'].leave_credits),
            dict(key='reserve_is_not_base_coverage',value=True)]
    if result.get('reference_plan_used'):
        sheets['Hinweise'] += [dict(key='plan_source',value='SCHNELL-DEMO: gespeicherter, unabhängig geprüfter Referenzplan; keine neue Wochenplanung'),
                               dict(key='reference_sha256',value=reference_digest)]
    if result.get('manual_status'):
        sheets['Hinweise'] += [
            dict(key='Planstand', value=result['manual_status']),
            dict(key='Manuelle Änderungen', value=result['manual_changes']),
            dict(key='Arbeitsversion', value=result['manual_plan_id']),
            dict(key='Freigabe im Prototyp', value=result['manual_released_at'] or 'Offen'),
        ]
    for name,rows in sheets.items():
        ws=workbook.create_sheet(name)
        fields=list(dict.fromkeys(k for row in rows for k in row)) or ['Hinweis']
        ws.append(fields)
        for row in rows:
            values=[]
            for field in fields:
                value=row.get(field)
                if isinstance(value,(dict,list)): value=json.dumps(value,ensure_ascii=False)
                if isinstance(value,str) and value.startswith(('=','+','-','@')): value="'"+value
                values.append(value)
            ws.append(values)
        if not rows: ws.append(['Keine Einträge'])
        for cell in ws[1]: cell.font=Font(bold=True,color='FFFFFF'); cell.fill=PatternFill('solid',fgColor='147D75')
        if name=='Wochenübersicht':
            from openpyxl.styles import Alignment
            ws.freeze_panes='D2'; ws.sheet_view.zoomScale=70
            ws.sheet_properties.pageSetUpPr.fitToPage=True
            ws.page_setup.orientation='landscape'; ws.page_setup.paperSize=ws.PAPERSIZE_A3
            ws.page_setup.fitToWidth=1; ws.page_setup.fitToHeight=0
            ws.print_title_rows='1:1'
            for row in ws.iter_rows(min_row=2):
                ws.row_dimensions[row[0].row].height=58
                for cell in row: cell.alignment=Alignment(wrap_text=True,vertical='top')
        ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
        for idx,field in enumerate(fields,1):
            length=max(len(str(ws.cell(r,idx).value or '')) for r in range(1,ws.max_row+1))
            ws.column_dimensions[get_column_letter(idx)].width=(35 if name=='Wochenübersicht' and 4<=idx<=10 else min(70,max(12,length+2)))
        if name=='Besetzung':
            for row in ws.iter_rows(min_row=2):
                values={field:row[i].value for i,field in enumerate(fields)}
                if values.get('shortage',0) or values.get('role_shortage',0) or values.get('minimum_shortage',0):
                    for cell in row: cell.fill=PatternFill('solid',fgColor='FCE2DE')
        if name=='Wochenübersicht':
            # The export must carry its status on the visible roster itself,
            # including when somebody prints only this first sheet.
            ws.insert_rows(1,2)
            ws.merge_cells('A1:K1'); ws.merge_cells('A2:K2')
            legacy_complete=result['status'] in ('OPTIMAL','FEASIBLE','BASELINE_FEASIBLE') and bool(result['coverage']) and all(
                r['assigned']>=max(r['required'],r['minimum']) and all(r.get(f'role_{role}',0)>=n for role,n in s.roles.items())
                for r,s in zip(result['coverage'],problem['slots']))
            complete=result.get('complete',legacy_complete)
            ws['A1']='VOLLSTÄNDIGES SZENARIO – KEINE RECHTLICHE FREIGABE' if complete else 'UNVOLLSTÄNDIGER TEILPLAN – NICHT FREIGABEFÄHIG'
            ws['A1'].font=Font(bold=True,color='FFFFFF',size=12)
            ws['A1'].fill=PatternFill('solid',fgColor='8A3028' if not complete else '855E16')
            if result.get('manual_status'):
                note = ('Mindestbesetzung oder Pflichtrollen offen' if result['manual_hard_gaps'] else
                        'Prognostizierter Bedarf offen' if not complete else 'Bedarf gedeckt')
                ws['A1'] = f'ARBEITSVERSION · {result["manual_status"].upper()} · {note} · Prototyp'
            ws['A2']=f"{problem['start']:%d.%m.%Y} bis {problem['end']-timedelta(days=1):%d.%m.%Y} · Kapazität {problem['policy']['orders_per_employee_hour']:g} (hypothetisch) · {problem['policy']['profile']}"
            if result.get('reference_plan_used'):
                ws['A2']='SCHNELL-DEMO · REFERENZPLAN · '+ws['A2'].value
            ws['A2'].font=Font(italic=True,size=10)
            ws.row_dimensions[1].height=26; ws.row_dimensions[2].height=22; ws.row_dimensions[3].height=20
            for row in range(4,ws.max_row+1): ws.row_dimensions[row].height=58
            ws.freeze_panes='D4'; ws.auto_filter.ref=f'A3:K{ws.max_row}'
            ws.print_title_rows='1:3'
        if name=='Hinweise':
            from openpyxl.styles import Alignment
            for row in ws.iter_rows(min_row=2):
                for cell in row: cell.alignment=Alignment(wrap_text=True,vertical='top')
                length=max(len(str(cell.value or '')) for cell in row)
                ws.row_dimensions[row[0].row].height=max(30,min(300,15*(length//60+2)))
    buffer=BytesIO(); workbook.save(buffer)
    # Verify the actual output is a readable workbook with all required sheets.
    buffer.seek(0); check=load_workbook(buffer,read_only=True)
    if check.sheetnames!=list(sheets): raise RuntimeError('Excel-Export unvollständig')
    check.close(); return buffer.getvalue()


def save_result(problem,result,directory):
    directory=Path(directory); directory.mkdir(parents=True,exist_ok=True)
    rows=plan_rows(problem,result)
    payload={k:v for k,v in result.items() if k!='assignments'}
    payload.update(period_start=problem['start'].isoformat(),period_end=problem['end'].isoformat(),
        forecast_method=problem.get('forecast_method'),data_fingerprint=problem.get('data_fingerprint'),policy=problem['policy'],plan=rows)
    if problem.get('personnel_basis'):
        payload.update(personnel_basis=problem['personnel_basis'],planning_now=problem['now'].isoformat(),
            held_reserve=plan_rows(problem,dict(assignments=problem['context'].reserve)),
            leave_credit_minutes=problem['context'].leave_credits)
    (directory/'result.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
    pd.DataFrame(rows).to_csv(directory/'plan.csv',index=False)
    pd.DataFrame(result['coverage']).to_csv(directory/'coverage.csv',index=False)
    pd.DataFrame(result['employee_hours']).to_csv(directory/'employee_hours.csv',index=False)
    (directory/'plan.xlsx').write_bytes(export_excel(problem,result))


def benchmark(start='2026-11-16'):
    # Preserve the original phase-3 report as a historical snapshot.
    output=ROOT/'reports/phase3_2'; output.mkdir(exist_ok=True)
    rows=[]
    for branches in (['F01','F02','F03','F04'],):
        begin=time.perf_counter()
        problem=prepare(start,branches)
        preparation=time.perf_counter()-begin
        for planner in (solve,baseline):
            result=planner(problem)
            save_result(problem,result,output/result['method'])
            row=dict(method=result['method'],status=result['status'],preparation_seconds=preparation,**result['metrics'])
            rows.append(row); print(json.dumps(row,ensure_ascii=False),flush=True)
    pd.DataFrame(rows).to_csv(output/'benchmark.csv',index=False)
    from .reporting32 import document
    document(problem,output)
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start',default='2026-11-16')
    args=parser.parse_args(); benchmark(args.start)


if __name__=='__main__': main()
