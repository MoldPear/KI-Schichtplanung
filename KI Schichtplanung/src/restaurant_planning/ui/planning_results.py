"""Read-only branch views and shortages reconstructed from recorded coverage rows."""
import pandas as pd
import streamlit as st

from restaurant_planning.optimization.service import week_rows
from .tables import display_table

WEEKDAYS = ['Montag','Dienstag','Mittwoch','Donnerstag','Freitag','Samstag','Sonntag']
ALL = 'Alle Restaurants'
GAP_COLUMNS = ['Filiale','Wochentag','Datum','Beginn','Ende','Benötigte Personen','Vorhandene Personen',
               'Fehlende Personen','Offene Mindestbesetzung','Fehlende Kassenkräfte','Fehlende Küchenkräfte']


def branch_filter(problem, key):
    branches = sorted({slot.branch for slot in problem['slots']})
    options = [ALL, *branches]
    if st.session_state.get(key, ALL) not in options:
        st.session_state[key] = ALL
    labels={b:branch_name(b) for b in options}
    branch = st.selectbox('Ergebnisse anzeigen für', options, key=key,format_func=labels.get,
                          help='Reiner Ansichtsfilter. Die gemeinsame Berechnung und der vollständige Excel-Export bleiben unverändert.')
    st.caption('Kennzahlen und Excel-Export gelten für den gesamten Plan.')
    return None if branch==ALL else branch


def shortage_windows(problem, result, branch=None):
    """Merge adjacent, identical shortfalls; never infer missing role counts as zero."""
    slots = {(s.branch, s.start, s.end): s for s in problem['slots']}
    intervals = []
    for row in result.get('coverage', []):
        if branch and row['branch_id']!=branch:
            continue
        start, end = pd.Timestamp(row['start']).to_pydatetime(), pd.Timestamp(row['end']).to_pydatetime()
        slot = slots.get((row['branch_id'], start, end))
        if slot is None:
            raise ValueError('Besetzungsnachweis und Zeitraster passen nicht zusammen. Engpässe können nicht sicher angezeigt werden.')
        missing = max(0, row['required']-row['assigned'])
        minimum = max(0, row.get('minimum', slot.minimum)-row['assigned'])
        roles = []
        for role in ['KASSE','KUECHE']:
            needed = slot.roles.get(role, 0)
            roles.append(0 if not needed else max(0, needed-row['role_'+role]) if 'role_'+role in row else None)
        if not (missing or minimum or row.get('role_shortage',0) or any(value for value in roles if value is not None)):
            continue
        intervals.append(dict(Filiale=row['branch_id'], Wochentag=WEEKDAYS[start.weekday()], Datum=start.date(),
                              Beginn=start, Ende=end, **dict(zip(GAP_COLUMNS[5:],
                              [row['required'],row['assigned'],missing,minimum,*roles],strict=True))))
    merged = []
    for row in sorted(intervals, key=lambda r:(r['Filiale'],r['Beginn'])):
        previous = merged[-1] if merged else None
        keys = ['Filiale','Datum',*GAP_COLUMNS[5:]]
        if previous and previous['Ende']==row['Beginn'] and all(previous[k]==row[k] for k in keys):
            previous['Ende'] = row['Ende']
        else:
            merged.append(dict(row))
    return pd.DataFrame(merged, columns=GAP_COLUMNS)


def branch_name(identifier):
    labels=st.session_state.get('_restaurant_labels',{})
    name=labels.get(identifier)
    return name if name and list(labels.values()).count(name)==1 else identifier


def shortage_table(gaps):
    view=gaps.sort_values(['Filiale','Beginn']).copy()
    view['Filiale']=view['Filiale'].map(branch_name)
    view['Datum']=view['Beginn'].map(lambda t:t.strftime('%d.%m.%Y'))
    view['Beginn']=gaps.loc[view.index,'Beginn'].map(lambda t:t.strftime('%H:%M'))
    view['Ende']=gaps.loc[view.index].apply(lambda r:r['Ende'].strftime('%H:%M')+
        (' (+1)' if r['Ende'].date()!=r['Datum'] else ''),axis=1)
    return view.drop(columns=['Wochentag']).rename(columns={
        'Beginn':'Von','Ende':'Bis','Benötigte Personen':'Benötigt','Vorhandene Personen':'Verfügbar',
        'Fehlende Personen':'Fehlende Mitarbeitende','Offene Mindestbesetzung':'Lücke Mindestbesetzung'})


def show_shortages(gaps, key='shortage_view'):
    st.subheader('Engpassanalyse · offene Besetzungen')
    if gaps.empty:
        st.success('In der gewählten Ansicht sind Bedarf, Mindestbesetzung sowie Kasse und Küche vollständig gedeckt.')
        return
    st.caption('Kasse und Küche zeigen fehlende qualifizierte Personen. „—“ bedeutet: nicht einzeln ausgewiesen.')
    branches=sorted(gaps['Filiale'].unique())
    branch_labels={b:branch_name(b) for b in branches}
    branch_labels[ALL]=ALL
    selected=st.selectbox('Filiale der Engpässe',[ALL,*branches],format_func=branch_labels.get,key=key+'_branch')
    day=st.selectbox('Wochentag der Engpässe',['Alle Wochentage',*WEEKDAYS],key=key+'_day')
    view=gaps
    if selected!=ALL: view=view[view['Filiale']==selected]
    if day!='Alle Wochentage': view=view[view['Wochentag']==day]
    from .tables import show_table
    if view.empty:
        st.info('Keine Engpässe für diese Filterauswahl.')
    else:
        show_table(shortage_table(view),height=min(440,75+35*len(view)))


def roster_view(problem, result, branch=None, gaps=None):
    chosen = [a for a in result.get('assignments',[]) if branch is None or a.shift.branch==branch]
    frame = pd.DataFrame(week_rows(problem, dict(result, assignments=chosen)))
    if branch and not frame.empty:
        ids = {a.employee for a in chosen}
        frame = frame[(frame['Filiale']==branch) | frame['ID'].isin(ids)].copy()
    gaps = shortage_windows(problem,result,branch) if gaps is None else gaps
    frame.attrs['ui_gap_days']=[f"{['Mo','Di','Mi','Do','Fr','Sa','So'][d.weekday()]} {d:%d.%m.}"
                               for d in sorted(set(gaps['Datum']))]
    return frame


def filtered_rows(frame, branch):
    if branch is None or frame.empty:
        return frame.copy()
    return frame[frame['branch_id']==branch].copy()


def source_notice(result):
    if result.get('manual_status'):
        st.info('Manuelle Arbeitsversion')
    elif result.get('saved_demo_used'):
        st.info('Gespeicherter Wochenplan des erweiterten Personalbestands · erneut unabhängig geprüft · keine neue Wochenoptimierung')
    elif result.get('reference_plan_used'):
        st.info('Geprüfter Referenzplan · keine neue Schichtoptimierung')
        if not result.get('complete'):
            st.warning('Teilplan – nicht betrieblich freigegeben. Tatsächliche Personal-, Mindestbesetzungs-, Kassen- und Küchenlücken sind unten ausgewiesen.')
    else:
        st.info('Automatisch erstellter Wochenplan')


def show_previous_plan():
    """Keep the last successful result accessible after invalid inputs or failed retries."""
    owner = st.session_state.get('active_scenario','original173')
    previous = st.session_state.get('manual_latest_plans',{}).get(owner)
    active = st.session_state.get('planning_result')
    if not previous or (active is not None and active[1] is previous[1] and active[2] is previous[2]):
        return
    with st.expander('Letzten erfolgreichen Plan dieser Sitzung anzeigen und exportieren'):
        _, problem, result, _ = previous
        st.warning(f"Vorheriges Ergebnis · Planwoche ab {problem['start']:%d.%m.%Y}. "
                   'Dieser Plan gehört zu früheren Eingaben und ist kein Ergebnis der aktuell geänderten Parameter.')
        source_notice(result)
        gaps = shortage_windows(problem,result)
        show_shortages(gaps)
        from .roster import show_roster
        show_roster(roster_view(problem,result,gaps=gaps))
        from .plan_display import presentation
        display = presentation(st.session_state,problem,result)
        st.download_button('Vorherigen vollständigen Plan als Excel herunterladen',display['excel'],
                           f'vorheriger_plan_{problem["start"]:%Y-%m-%d}.xlsx',
                           'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


def show_previous_repair():
    """Keep the latest completed outage result exportable after changed inputs/errors."""
    owner = st.session_state.get('active_scenario', 'original173')
    previous = st.session_state.get('_last_successful_repairs', {}).get(owner)
    active = st.session_state.get('phase4_result')
    if previous is None or (active is not None and active[3] is previous[3]):
        return
    _, state, _, result = previous
    with st.expander('Letzte erfolgreiche Ausfall-Neuplanung anzeigen und exportieren'):
        st.warning('Vorherige Ausfall-Neuplanung dieser Sitzung. Sie gehört zu früheren Eingaben '
                   'und ist kein Ergebnis der aktuell geänderten Ausfallparameter.')
        from restaurant_planning.optimization.replan_service import payload
        from .replan_proposal import as_proposal,render as render_proposal
        import json
        result=as_proposal(result)
        render_proposal(state,result,st.session_state.get('_restaurant_labels',{}))
        with st.expander('Technischer Besetzungsnachweis'):
            display_table(pd.DataFrame(result['coverage']))
        st.download_button('Vorherige Neuplanung als JSON herunterladen',
                           json.dumps(payload(state, result), ensure_ascii=False, indent=2),
                           'vorherige_neuplanung.json', 'application/json')
        st.download_button('Vorherigen Lückenvergleich als CSV herunterladen',
                           pd.DataFrame(result['coverage']).to_csv(index=False).encode('utf-8-sig'),
                           'vorherige_luecken.csv', 'text/csv')
