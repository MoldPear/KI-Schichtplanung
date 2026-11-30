from ui_navigation import visit
"""All navigation destinations remain available in both personnel modes."""
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.pipeline import ROOT


@pytest.mark.parametrize('scenario',['original173','c10_173','demo199'])
@pytest.mark.parametrize('section',['Dashboard','Mitarbeitende','Historische Schichtpläne','Bestellzahlen',
                                  'Nachfrageprognose','Schichtplanung','Ausfall-Neuplanung',
                                  'Evaluation','Datenqualität'])
def test_all_views_render_in_both_scenarios(scenario,section):
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    next(w for w in app.selectbox if w.label=='Planungsszenario').select(scenario)
    visit(app, section)
    assert not app.exception, [e.message for e in app.exception]
    assert not app.error, [e.value for e in app.error]
    if section=='Dashboard':
        expected='199 Mitarbeitende' if scenario=='demo199' else '173 Mitarbeitende'
        assert any(expected in item.value for item in app.caption)
    if section=='Mitarbeitende':
        assert len(app.dataframe[0].value)==(199 if scenario=='demo199' else 173)


def test_scenario_and_page_switches_preserve_independent_week_parameters():
    from datetime import date
    def field(app,kind,label):return next(w for w in getattr(app,kind) if w.label==label)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    field(app,'selectbox','Planungsszenario').select('demo199')
    visit(app, 'Schichtplanung')
    field(app,'date_input','Wochenbeginn (Montag)').set_value(date(2026,11,23))
    field(app,'button','Einstellungen').click().run()
    field(app,'checkbox','Testwoche mit simuliertem Planungszeitpunkt wiederholen').check().run()
    field(app,'selectbox','Bestellungen pro Mitarbeiterstunde').select(7)
    field(app,'number_input','Verbindliche Mindestbesetzung (Szenario)').set_value(3).run()
    field(app,'selectbox','Planungsszenario').select('original173').run()
    assert field(app,'selectbox','Bestellungen pro Mitarbeiterstunde').value==6
    visit(app, 'Dashboard')
    field(app,'selectbox','Planungsszenario').select('demo199').run()
    visit(app, 'Schichtplanung')
    assert not app.exception and not app.error
    field(app,'button','Zurück zur Wochenplanung').click().run()
    assert field(app,'date_input','Wochenbeginn (Montag)').value==date(2026,11,23)
    field(app,'button','Einstellungen').click().run()
    assert field(app,'selectbox','Bestellungen pro Mitarbeiterstunde').value==7
    assert field(app,'number_input','Verbindliche Mindestbesetzung (Szenario)').value==3
    assert field(app,'checkbox','Testwoche mit simuliertem Planungszeitpunkt wiederholen').value


@pytest.mark.parametrize('key',['planning_result','phase4_loaded','phase4_result'])
def test_late_result_never_overwrites_another_active_scenario(key):
    from restaurant_planning.ui.state import remember_result
    original=object();demo=object()
    state=dict(active_scenario='original173',**{key:original})
    assert not remember_result(state,'demo199',key,demo)
    assert state[key] is original
    assert state['scenario_workspaces']['demo199'][key] is demo
    state['active_scenario']='demo199'
    assert remember_result(state,'demo199',key,demo)
    assert state[key] is demo


@pytest.mark.parametrize('key',['planning_result','phase4_loaded','phase4_result'])
def test_discarded_results_stay_discarded_after_scenario_roundtrip(monkeypatch,key):
    from types import SimpleNamespace
    from restaurant_planning.ui import dashboard
    old=object()
    state=dict(active_scenario='original173',
               scenario_workspaces={'original173':{key:old}})
    chosen=['demo199']
    sidebar=SimpleNamespace(selectbox=lambda *a,**kw:chosen[0],caption=lambda *a:None)
    monkeypatch.setattr(dashboard,'st',SimpleNamespace(session_state=state,sidebar=sidebar))
    dashboard.select_scenario()
    chosen[0]='original173'
    dashboard.select_scenario()
    assert key not in state
    assert key not in state['scenario_workspaces']['original173']


def test_replanning_refuses_changed_demo_inputs_before_loading(monkeypatch):
    from datetime import datetime
    from contextlib import nullcontext
    from types import SimpleNamespace
    from restaurant_planning.ui import replanning
    from restaurant_planning.ui import proposal_storage
    from restaurant_planning.optimization import scenarios
    revision=('database','model','policy')
    signature=('demo199','week','method',6,2,True,True,('old_demo',),revision)
    state=dict(active_scenario='demo199',
               planning_result=(signature,{'scenario_id':'demo199','start':datetime(2026,11,23)},{'assignments':[object()],'metrics':{'seconds':0}},None),
               phase4_loaded=object(),phase4_result=object())
    messages=[]
    fake=SimpleNamespace(session_state=state,header=lambda *a:None,subheader=lambda *a:None,warning=lambda *a:None,
                         selectbox=lambda label,choices,**kw:choices[0],checkbox=lambda *a,**kw:False,
                         info=lambda *a:None,caption=lambda *a:None,error=messages.append,
                         button=lambda *a,**kw:False,expander=lambda *a,**kw:nullcontext())
    monkeypatch.setattr(replanning,'st',fake)
    monkeypatch.setattr(replanning,'show_error',lambda error,*a,**kw:messages.append(str(error)))
    monkeypatch.setattr(proposal_storage,'saved_proposals',lambda owner:[])
    monkeypatch.setattr(replanning,'input_revision',lambda *a:revision)
    monkeypatch.setattr(scenarios,'scenario_revision',lambda scenario:('changed_demo',))
    replanning.render_replanning('Alle')
    assert messages and 'Szenario-Eingaben' in messages[0]
    assert 'phase4_loaded' not in state and 'phase4_result' not in state
