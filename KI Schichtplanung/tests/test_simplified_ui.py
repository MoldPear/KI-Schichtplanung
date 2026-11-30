"""Forecast period selection and manual labels without any weekly solver."""
from datetime import date,timedelta
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.ui.forecast_current import period_forecast
from restaurant_planning.optimization.scenarios import forecast_week
from ui_navigation import visit


def field(app,kind,label):return next(w for w in getattr(app,kind) if w.label==label)


def test_custom_period_uses_existing_rf_without_duplicates():
    start=date(2026,11,3); end=start+timedelta(days=9)
    actual=period_forecast(start,end)
    expected,_,_=forecast_week(start)
    assert len(actual)==10*6*4
    assert not actual.duplicated(['timestamp','branch_id']).any()
    assert actual.iloc[:len(expected)].predicted_orders.tolist()==expected.predicted_orders.tolist()
    assert actual.timestamp.dt.date.min()==start and actual.timestamp.dt.date.max()==end
    with pytest.raises(ValueError):period_forecast(start,start-timedelta(days=1))
    with pytest.raises(ValueError):period_forecast(start,start+timedelta(days=31))


def test_forecast_first_scenario_retained_and_custom_filter():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    field(app,'selectbox','Planungsszenario').select('c10_173').run()
    visit(app,'Nachfrageprognose')
    assert not any(w.label=='Planungsszenario' for w in app.selectbox)
    field(app,'radio','Prognosezeitraum').set_value('Eigener Zeitraum').run()
    field(app,'date_input','Erster Prognosetag').set_value(date(2026,11,3))
    field(app,'date_input','Letzter Prognosetag').set_value(date(2026,11,5))
    field(app,'button','Prognose berechnen').click().run()
    assert not app.exception and not app.error
    assert field(app,'metric','Prognostizierte Bestellungen')
    field(app,'selectbox','Restaurant').select('F02').run()
    assert not app.exception
    visit(app,'Dashboard')
    assert field(app,'selectbox','Planungsszenario').value=='c10_173'


def test_manual_labels_and_duplicate_message(monkeypatch):
    from restaurant_planning.ui import manual
    from test_optimization import employee,shift
    from restaurant_planning.optimization.domain import Assignment
    from types import SimpleNamespace
    from contextlib import nullcontext
    p={'employees':{'E1':employee()}}
    text=manual.duty_label(Assignment('E1',shift(),'KUECHE'),p,{'F03':'Restaurant West'})
    assert 'Restaurant West' in text and 'Test E1' in text and 'Küche' in text
    captured=[]
    monkeypatch.setattr(manual,'st',SimpleNamespace(info=captured.append,expander=lambda *a:nullcontext(),code=lambda *a:None))
    manual.explain_error(ValueError('Personalregeln verletzt: duplicate_assignment'))
    assert 'bereits zugeordnet' in captured[0] and 'duplicate_assignment' not in captured[0]


def test_forecast_horizon_marked_per_day():
    frame=period_forecast(date(2026,12,1),date(2026,12,2))
    assert not frame[frame.timestamp.dt.date==date(2026,12,1)].simulation_extrapolation.any()
    assert frame[frame.timestamp.dt.date==date(2026,12,2)].simulation_extrapolation.all()


def test_manual_reference_has_replacement_candidates_without_changing_plan():
    from restaurant_planning.ui.reference_planning import load_reference
    from copy import deepcopy
    cached=load_reference('original173')
    before=deepcopy(cached[2])
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    app.session_state['manual_latest_plans']={'original173':cached}
    app.session_state['scenario_preferences']={'original173':{'week':cached[1]['start'].date()}}
    visit(app,'Manuelle Anpassung')
    assert not app.exception and not app.error
    w=next(iter(app.session_state['manual_workspaces']['original173'].values()))
    assert len(w.problem['assignments'])>len(w.original['assignments'])
    assert cached[2]==before
    from restaurant_planning.ui.manual_options import open_needs, suitable_assignments
    options,_=suitable_assignments(w,open_needs(w)[0])
    if options:
        assert len(field(app,'selectbox','Person für neuen Dienst').options)==len({a.employee for a in options})
    else:
        assert any(i.value=='Keine geeignete Person verfügbar' for i in app.info)
