"""Explicit dated C10 inputs; no inferred bookings or leave credits."""
from datetime import timedelta
from .domain import PlanningContext
from .personnel_basis import from_export, selected_version
from .eligibility import incompatible


def dated_forecast(doc,start,end,branches,schedule,now):
    """Load an explicitly confirmed RF export, validating its entire forecast grid."""
    import pandas as pd
    from math import isfinite
    from zoneinfo import ZoneInfo
    from restaurant_planning.forecasting.data import scheduled_hours
    if not isinstance(doc,dict) or doc.get('method')!='random_forest' or not all(
            isinstance(doc.get(k),str) and doc[k].strip() for k in ('source','confirmed_by','origin')):
        raise ValueError('RF-Prognose mit Herkunft, Prognosedatum und Bestätigung erforderlich')
    from datetime import date
    origin=date.fromisoformat(doc['origin'])
    if origin>min(now.astimezone(ZoneInfo('Europe/Berlin')).date(),start.date()) or (end.date()-origin).days>31:
        raise ValueError('Prognoseursprung liegt in der Zukunft oder außerhalb des geprüften Horizonts')
    if not isinstance(doc.get('rows'),list):
        raise ValueError('Prognosefenster fehlen')
    grid={(branch,t) for branch in branches for t in pd.date_range(start,end,freq='4h',inclusive='left')}
    records=[]
    for row in doc['rows']:
        if not isinstance(row,dict) or not isinstance(row.get('timestamp'),str):
            raise ValueError('Ungültige Prognosezeile')
        t=pd.Timestamp(row['timestamp'])
        branch=row.get('branch_id')
        if not isinstance(branch,str) or (branch,t) not in grid:
            raise ValueError('Doppeltes oder unerwartetes Prognosefenster')
        grid.remove((branch,t))
        n=row.get('predicted_orders')
        hours=scheduled_hours(t,branch,schedule)
        if type(n) not in (int,float) or not isfinite(n) or n<0 or (not hours and n):
            raise ValueError('Ungültige Bestellprognose')
        records.append(dict(timestamp=t,branch_id=branch,predicted_orders=n,open_hours=hours))
    if grid:
        raise ValueError('Unvollständige Wochenprognose')
    return pd.DataFrame(records).sort_values(['timestamp','branch_id'])


def load_week(database, start, branches, doc):
    if not isinstance(doc,dict) or doc.get('week_start')!=start.date().isoformat():
        raise ValueError('Wochenkontext für den gewählten Montag erforderlich')
    for label in ('reserve','leave','boundary'):
        if not isinstance(doc.get('confirmations'),dict) or not isinstance(doc['confirmations'].get(label),str) or not doc['confirmations'][label].strip():
            raise ValueError(f'Datierte Wochenangaben bestätigen: {label}')
    if type(doc.get('boundary_complete')) is not bool:
        raise ValueError('Vollständigkeit der Nachbarwochen angeben')
    version=selected_version(database,start.date())
    if not version or version['name']!='C10' or len(version['people'])!=173:
        raise ValueError('Gültige C10-Version mit 173 Personen erforderlich')
    credits=doc.get('credit_minutes')
    if not isinstance(credits,dict) or set(credits)!=set(version['people']) or any(type(v) is not int or v<0 or v%15 for v in credits.values()):
        raise ValueError('Bestätigte Viertelstunden-Gutschriften für alle 173 IDs erforderlich, einschließlich Nullwerte')
    end=start+timedelta(days=7)
    def parse(field):
        if not isinstance(doc.get(field),list):
            raise ValueError(f'{field}: bestätigte Liste erforderlich')
        try:
            duties=[from_export(r) for r in doc[field]]
            for a in duties:
                if a.employee not in credits or a.shift.branch not in ('F01','F02','F03','F04'):
                    raise ValueError('Unbekannte Person oder Filiale')
                if field=='reserve' and not start<=a.shift.start<a.shift.end<=end:
                    raise ValueError('Reserve außerhalb der Woche')
                if field=='adjacent' and not (start-timedelta(days=7)<=a.shift.start<a.shift.end<=start or end<=a.shift.start<a.shift.end<=end+timedelta(days=7)):
                    raise ValueError('Randdienst außerhalb der Nachbarwochen oder mit ungeklärtem Wochenübertrag')
            if len({a.key for a in duties})!=len(duties):
                raise ValueError('Doppelte Buchung')
        except (KeyError,TypeError,AttributeError,IndexError) as error:
            raise ValueError(f'Ungültige Dienstzeile in {field}') from error
        return duties
    held=parse('reserve')
    adjacent=parse('adjacent')
    if set(branches)!=set(('F01','F02','F03','F04')):
        raise ValueError('Für die C10-Wochenplanung alle vier Restaurants auswählen')
    basis=dict(name='C10',effective_from=version['effective_from'],week_start=doc['week_start'],
               database=str(database),reserve_hours=sum(a.shift.minutes for a in held)/60,
               personnel_count=173,boundary_complete=doc['boundary_complete'],activated=False)
    return PlanningContext(reserve=held,leave_credits=credits),basis,adjacent


def boundary_conflict(problem, assignment):
    return any(incompatible(assignment,b,problem['employees'][assignment.employee],problem['policy'])
               for b in problem.get('adjacent_by_person',{}).get(assignment.employee,()))
