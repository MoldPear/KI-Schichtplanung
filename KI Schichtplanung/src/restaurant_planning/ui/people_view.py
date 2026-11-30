"""Compact read-only personnel view of the existing scenario records."""
import json
import pandas as pd
import streamlit as st

from restaurant_planning.optimization.scenarios import scenario_people
from .tables import display_table
from .theme import number
from .presentation import label


def personnel_records(query, scenario):
    if scenario != 'original173':
        return scenario_people(scenario)
    people={r.mitarbeiter_id:dict(attributes=json.loads(r.attributes),details={})
            for r in query('SELECT mitarbeiter_id,attributes FROM employees').itertuples()}
    for r in query('SELECT mitarbeiter_id,category,attributes FROM employee_details').itertuples():
        people[r.mitarbeiter_id]['details'].setdefault(r.category,[]).append(json.loads(r.attributes))
    return people


def qualified_roles(record):
    return {r['qualifikation_code']:r.get('qualifikation',r['qualifikation_code'])
            for r in record['details'].get('Qualifikationen',[]) if r.get('status')=='Aktiv'}


def filtered_people(people, branch='Alle', search='', role='Alle', contract='Alle'):
    return {key:p for key,p in people.items()
            if (branch=='Alle' or p['attributes'].get('stammfiliale_id')==branch)
            and (not search or search.casefold() in (' '.join(str(p['attributes'].get(k,''))
                 for k in ('vorname','nachname','mitarbeiter_id'))+' '+key).casefold())
            and (role=='Alle' or role in qualified_roles(p))
            and (contract=='Alle' or p['attributes'].get('beschaeftigungsmodell')==contract)}


def render(query, selected, scenario):
    people=personnel_records(query,scenario)
    labels=st.session_state.get('_restaurant_labels',{})
    st.subheader('Mitarbeitende und Verträge')
    a,b,c=st.columns([2,1,1])
    search=a.text_input('Mitarbeitende suchen',placeholder='Vor- oder Nachname')
    roles={key:name for p in people.values() for key,name in qualified_roles(p).items()}
    role=b.selectbox('Qualifikation',['Alle',*sorted(roles)],format_func=lambda k:roles.get(k,k))
    contracts=sorted({p['attributes']['beschaeftigungsmodell'] for p in people.values()
                      if p['attributes'].get('beschaeftigungsmodell')})
    contract=c.selectbox('Vertragsart',['Alle',*contracts])
    visible=filtered_people(people,selected,search,role,contract)
    st.caption(f'{len(visible)} von {len(people)} Mitarbeitenden · Restaurantfilter links')
    rows=[]
    for key,p in visible.items():
        a=p['attributes']
        rows.append(dict(Name=f"{a.get('vorname','')} {a.get('nachname','')}",
            Restaurant=labels.get(a.get('stammfiliale_id'),a.get('stammfiliale_id','—')),
            Vertragsart=a.get('beschaeftigungsmodell'), Status=a.get('status'),
            **{'Wochenstunden':a.get('vertragsstunden_woche'), 'Vertragsbeginn':a.get('vertrag_seit'),
               'Vertragsende':a.get('vertrag_befristet_bis')}))
    display_table(pd.DataFrame(rows),height=min(390,75+35*len(rows)))
    if not visible:
        st.info('Keine Mitarbeitenden für diese Auswahl.'); return
    names={key:f"{p['attributes'].get('vorname','')} {p['attributes'].get('nachname','')} · "+
           labels.get(p['attributes'].get('stammfiliale_id'),p['attributes'].get('stammfiliale_id',''))
           for key,p in visible.items()}
    person=st.selectbox('Mitarbeiterdetails',list(visible),format_func=names.get,key='person_detail_'+scenario)
    record=visible[person]; a=record['attributes']; details=record['details']
    st.subheader(f"{a.get('vorname','')} {a.get('nachname','')}")
    contract_tab,skills_tab,availability_tab,other_tab=st.tabs(['Vertrag','Qualifikationen','Verfügbarkeit & Abwesenheiten','Weitere Stammdaten'])
    with contract_tab:
        data={'Vertragsart':a.get('beschaeftigungsmodell'),'Position':a.get('position'),
              'Status':a.get('status'),'Vertragsbeginn':a.get('vertrag_seit'),
              'Vertragsende':a.get('vertrag_befristet_bis'),
              'Vereinbarte Wochenstunden':a.get('vertragsstunden_woche'),
              'Wochenuntergrenze (h)':a.get('flex_untergrenze_stunden'),
              'Wochenobergrenze (h)':a.get('flex_obergrenze_stunden'),
              'Stundenlohn (€)':a.get('bruttostundenlohn_eur')}
        def value(key,v):
            if v is None or v=='': return 'Nicht dokumentiert'
            if key in ('Vertragsbeginn','Vertragsende'): return pd.Timestamp(v).strftime('%d.%m.%Y')
            return number(v,2) if isinstance(v,(int,float)) else v
        display_table(pd.DataFrame([{'Vertragsangabe':k,'Wert':value(k,v)} for k,v in data.items()]))
    def detail_table(category, columns=None):
        frame=pd.DataFrame(details.get(category,[])).drop(columns=['mitarbeiter_id'],errors='ignore')
        if columns: frame=frame[[c for c in columns if c in frame]]
        if frame.empty: st.caption('Keine Angaben dokumentiert.')
        else: display_table(frame)
    with skills_tab:
        detail_table('Qualifikationen',['qualifikation','niveau','niveau_beschreibung','status'])
        st.caption('Qualifikationen zeigen dokumentierte Kenntnisse. Die Eignung für einen Dienst wird zusätzlich anhand aller Personalregeln geprüft.')
    with availability_tab:
        st.markdown('**Wiederkehrende Verfügbarkeit**')
        detail_table('Verfügbarkeit',['wochentag','verfuegbar_ab','verfuegbar_bis','bis_folgetag'])
        st.markdown('**Dokumentierte Abwesenheiten**')
        detail_table('Abwesenheiten')
        if details.get('Schulzeiten'):
            st.markdown('**Schulzeiten**'); detail_table('Schulzeiten')
    with other_tab:
        repeated={'mitarbeiter_id','vorname','nachname','stammfiliale_id','beschaeftigungsmodell','position','status',
                  'vertrag_seit','vertrag_befristet_bis','vertragsstunden_woche','flex_untergrenze_stunden',
                  'flex_obergrenze_stunden','bruttostundenlohn_eur','abrufvereinbarung_id'}
        display_table(pd.DataFrame([{'Angabe':label(k),'Wert':str(v) if v is not None else 'Nicht dokumentiert'}
                                   for k,v in a.items() if k not in repeated and not k.startswith(('experiment_','source_'))]))
        for category in details:
            if category not in ('Qualifikationen','Verfügbarkeit','Abwesenheiten','Schulzeiten'):
                st.markdown('**'+category+'**'); detail_table(category)
