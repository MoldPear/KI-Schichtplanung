"""Main planning view and future input checks without any weekly solver."""
from datetime import date,datetime
from zoneinfo import ZoneInfo
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.paths import ROOT
from restaurant_planning.ui.planning_controls import preflight,week_issue
from ui_navigation import visit


def field(app,kind,label):return next(w for w in getattr(app,kind) if w.label==label)


@pytest.mark.parametrize('scenario',['original173','demo199'])
def test_february_inputs_use_existing_extrapolation_and_personnel_checks(scenario):
    p=preflight(date(2027,2,8),scenario,strict=scenario=='demo199',now=datetime(2026,11,29,12,tzinfo=ZoneInfo('Europe/Berlin')))
    assert p['start'].date()==date(2027,2,8)
    assert p['personnel_basis']['extrapolation']
    assert len(p['employees'])==(199 if scenario=='demo199' else 173)
    assert p['slots'] and not p['assignments']  # only preflight, no candidate search or solver
    assert not p['personnel_basis']['boundary_complete']
    if scenario=='original173':
        assert not p['context'].reserve and not p['context'].leave_credits
    else:
        assert p['context'].locked and p['context'].reserve


def test_c10_future_context_is_refused_before_preparation():
    message=week_issue('c10_173',date(2027,2,8))
    assert 'Randdiensten' in message and 'datierte Personaleingaben' in message
    with pytest.raises(ValueError,match='datierte'):
        preflight(date(2027,2,8),'c10_173')


def test_main_view_has_no_redundant_or_locked_controls():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=90).run()
    visit(app,'Schichtplanung')
    assert not app.exception and not app.error
    assert not any(w.label in ['Planungsmodus','Planungsstrategie','Bedarfsmethode','Planungsrestaurant'] for w in app.selectbox)
    assert not app.multiselect and not app.json
    field(app,'date_input','Wochenbeginn (Montag)').set_value(date(2027,2,8)).run()
    assert any('Zukunftssimulation' in w.value for w in app.warning)
    assert not field(app,'button','Wochenplan erstellen').disabled
    field(app,'button','Einstellungen').click().run()
    field(app,'selectbox','Bestellungen pro Mitarbeiterstunde').select(7).run()
    field(app,'button','Zurück zur Wochenplanung').click().run()
    assert any('7 Bestellungen' in w.value for w in app.caption)
    assert field(app,'date_input','Wochenbeginn (Montag)').value==date(2027,2,8)
    field(app,'selectbox','Planungsszenario').select('c10_173').run()
    assert not app.date_input and not app.json
    assert any('23.–29.11.2026' in w.value for w in app.markdown)
