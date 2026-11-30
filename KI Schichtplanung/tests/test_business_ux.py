"""Navigation and planning workflow against existing records, without computation."""
from copy import deepcopy
from datetime import timedelta
import sqlite3

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from test_manual_planning import workspace, field
from test_replanning import repair_problem
from restaurant_planning.paths import ROOT, planning_database
from restaurant_planning.ui.people_view import personnel_records, filtered_people, qualified_roles
from restaurant_planning.ui.reference_planning import load_reference
from ui_navigation import visit


def query(sql,params=()):
    with sqlite3.connect(f'{planning_database().as_uri()}?mode=ro',uri=True) as db:
        return pd.read_sql_query(sql,db,params=params)


@pytest.mark.parametrize('scenario',['original173','c10_173','demo199'])
def test_personnel_filters_contracts_and_details_are_read_only(scenario):
    people=personnel_records(query,scenario); before=deepcopy(people)
    assert len(people)==(199 if scenario=='demo199' else 173)
    one=next(iter(people.values())); attr=one['attributes']
    role=next(iter(qualified_roles(one)))
    subset=filtered_people(people,attr['stammfiliale_id'],attr['nachname'],role,attr['beschaeftigungsmodell'])
    assert subset
    for record in subset.values():
        assert record['attributes']['stammfiliale_id']==attr['stammfiliale_id']
        assert record['attributes']['beschaeftigungsmodell']==attr['beschaeftigungsmodell']
        assert role in qualified_roles(record)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    field(app,'selectbox','Planungsszenario').select(scenario).run()
    visit(app,'Mitarbeitende')
    assert not app.exception and not app.error
    assert field(app,'selectbox','Qualifikation') and field(app,'selectbox','Vertragsart')
    table=next(d.value for d in app.dataframe if 'Vertragsangabe' in d.value)
    assert {'Vertragsbeginn','Vertragsende','Wochenobergrenze (h)'}.issubset(set(table.Vertragsangabe))
    field(app,'text_input','Mitarbeitende suchen').set_value('Name der nicht existiert').run()
    assert not app.exception and any('Keine Mitarbeitenden' in e.value for e in app.info)
    assert people==before


def test_dashboard_week_status_branch_navigation_and_scenario_isolation():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    assert app.sidebar.radio[0].options==['Dashboard','Daten & Personal','Nachfrageprognose','Schichtplanung','Plan anpassen & Ausfälle']
    assert len([b for b in app.button if b.label=='Filialansicht öffnen'])==4
    visit(app,'Schichtplanung')
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    assert not app.exception and not app.error
    cached=app.session_state['planning_result']
    visit(app,'Dashboard')
    assert field(app,'date_input','Planwoche').value==cached[1]['start'].date()
    assert field(app,'metric','Offene Personalstunden').value
    field(app,'date_input','Planwoche').set_value(cached[1]['start'].date()+timedelta(days=7)).run()
    assert not any(m.label=='Personalabdeckung' for m in app.metric)
    assert any('Kein passender Wochenplan' in m.value for m in app.markdown)
    field(app,'date_input','Planwoche').set_value(cached[1]['start'].date()).run()
    next(b for b in app.button if b.key=='open_F03').click().run()
    assert not app.exception and not app.error
    assert app.session_state['restaurant_filter']=='F03'
    assert field(app,'selectbox','Ergebnisse anzeigen für').value=='F03'
    visit(app,'Dashboard')
    field(app,'selectbox','Planungsszenario').select('demo199').run()
    assert not any(m.label=='Personalabdeckung' for m in app.metric)
    assert any('199 Mitarbeitende' in c.value for c in app.caption)


def test_settings_are_secondary_and_preserve_week_and_supported_inputs():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    visit(app,'Schichtplanung')
    week=field(app,'date_input','Wochenbeginn (Montag)').value
    assert field(app,'button','Wochenplan erstellen').proto.type=='primary'
    assert not any(s.label=='Bedarfsmethode' for s in app.selectbox)
    field(app,'button','Einstellungen').click().run()
    field(app,'selectbox','Bestellungen pro Mitarbeiterstunde').select(7).run()
    assert not app.json
    field(app,'button','Zurück zur Wochenplanung').click().run()
    assert field(app,'date_input','Wochenbeginn (Montag)').value==week
    assert any('7 Bestellungen' in c.value for c in app.caption)
    assert not any(c.label=='Technische Entwicklungstests öffnen' for c in app.checkbox)


def test_gap_opens_matching_draft_and_valid_change_updates_coverage(workspace,monkeypatch,tmp_path):
    from restaurant_planning.optimization import scenarios
    from restaurant_planning.ui import planning_controls,manual_state
    w=workspace; p=w.problem; result=w.original
    p.update(scenario_id='original173',personnel_basis={'extrapolation':False})
    monkeypatch.setattr(scenarios,'compute_scenario',lambda *a,**kw:(p,result,None))
    monkeypatch.setattr(planning_controls,'preflight',lambda *a,**kw:p)
    monkeypatch.setattr(manual_state,'STORE',tmp_path/'drafts.sqlite')
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    visit(app,'Schichtplanung')
    field(app,'date_input','Wochenbeginn (Montag)').set_value(p['start'].date()).run()
    field(app,'button','Wochenplan erstellen').click().run()
    assert not app.exception and not app.error
    assert any(h.value=='Engpass im Detail' for h in app.subheader)
    assert any('Küche fehlt' in d.value and (d.value['Küche fehlt']>0).any() for d in app.dataframe)
    field(app,'button','Diesen Engpass bearbeiten').click().run()
    assert not app.exception and not app.error
    assert field(app,'selectbox','Restaurant der offenen Besetzungen').value=='F03'
    assert field(app,'selectbox','Tag der offenen Besetzungen').value==p['start'].date()
    assert set(field(app,'selectbox','Person für neuen Dienst').options)=={'Test E1','Test E2','Test E3'}
    field(app,'checkbox','Angezeigte Auswirkungen bestätigen').check().run()
    field(app,'button','Änderung übernehmen').click().run()
    assert not app.exception and not app.error
    assert any('Änderung als Vorschlag übernommen' in s.value and '100,00' in s.value for s in app.success)
    assert any(s.value=='Keine offenen Besetzungen.' for s in app.success)
    assert not any(s.label=='Person für neuen Dienst' for s in app.selectbox)
    assert all(not e.proto.expanded for e in app.expander if e.label in ['Weitere Optionen','Änderungsverlauf (1)'])
    visit(app,'Dashboard')
    assert field(app,'metric','Offene Personalstunden').value=='0,00 h'
    assert any('Manuelle Arbeitsversion' in m.value for m in app.markdown)


def test_evaluation_costs_runtime_and_no_unverified_demo():
    app=AppTest.from_string('from restaurant_planning.ui.evaluation_summary import render\nrender()',default_timeout=60).run()
    assert not app.exception and not app.error
    costs=next(t.value for t in app.dataframe if 'Ursprüngliche Berechnung (s)' in t.value and 'Plankosten (€)' in t.value)
    assert costs.Szenario.tolist()==['Originalbestand \u2013 173 Mitarbeitende','Angepasster Personalbestand \u2013 173 Mitarbeitende']
    assert all(v!='—' for v in costs['Ursprüngliche Berechnung (s)'])
    assert any('Optimalität' in c.value for c in app.caption)


def test_missing_contract_information_is_not_invented(monkeypatch):
    from restaurant_planning.ui import people_view
    person={'attributes':{'vorname':'Test','nachname':'Person','stammfiliale_id':'F01'},'details':{}}
    monkeypatch.setattr(people_view,'personnel_records',lambda *a:{'E1':person})
    app=AppTest.from_string("from restaurant_planning.ui.people_view import render\nrender(None,'Alle','original173')").run()
    assert not app.exception
    table=next(t.value for t in app.dataframe if 'Vertragsangabe' in t.value)
    assert table.set_index('Vertragsangabe').loc['Vertragsende','Wert']=='Nicht dokumentiert'
