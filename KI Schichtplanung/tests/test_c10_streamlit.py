"""Exercise the application entry point, including both real C10 computations."""
import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from streamlit.testing.v1 import AppTest

from restaurant_planning.pipeline import ROOT


def widget(elements, label):
    return next(element for element in elements if element.label == label)


def run(app):
    app.run(timeout=900)
    assert not app.exception, [error.message for error in app.exception]


@pytest.fixture
def preview(monkeypatch):
    monkeypatch.delenv('RESTAURANT_C10_PREVIEW_DATABASE', raising=False)
    monkeypatch.delenv('RESTAURANT_C10_WEEKS', raising=False)
    app = AppTest.from_file(str(ROOT / 'app.py'))
    run(app)
    widget(app.radio, 'Ansicht').set_value('Automatische Schichtplanung')
    run(app)
    widget(app.selectbox, 'Planungsmodus').select('Erweiterte Planung / bisherige Funktionen')
    run(app)
    strategy = widget(app.selectbox, 'Planungsstrategie')
    assert strategy.value == 'Bisherige Strategie'
    strategy.select('C10 – isolierte Vorschau')
    run(app)
    assert widget(app.text_input, 'C10-Testdatenbank').value == ''
    widget(app.button, 'Geprüfte Referenzdatenbank auswählen').click()
    run(app)
    widget(app.checkbox, 'Testwoche mit simuliertem Planungszeitpunkt wiederholen').check()
    run(app)
    widget(app.date_input, 'Wochenbeginn (Montag)').set_value(date(2026, 11, 23))
    run(app)
    return app


def test_missing_and_invalid_week_inputs(preview, tmp_path):
    app = preview
    assert any('Wochenkontext laden' in msg.value for msg in app.info)
    assert not app.button
    upload = app.file_uploader[0]
    upload.upload('invalid.json', b'{')
    run(app)
    assert 'Wochenkontext (JSON)' in app.error[0].value
    app.file_uploader[0].set_value(None)
    run(app)
    app.file_uploader[0].upload('wrong.json', b'{"week_start":"2026-11-16"}')
    run(app)
    assert 'gewählten Montag' in app.error[0].value
    app.file_uploader[0].clear()
    run(app)
    app.file_uploader[0].upload('incomplete.json', b'{"week_start":"2026-11-23"}')
    run(app)
    widget(app.button, 'Neuen Plan berechnen').click()
    run(app)
    assert 'Wochenangaben bestätigen' in app.error[0].value
    assert 'planning_result' not in app.session_state
    widget(app.text_input, 'C10-Testdatenbank').set_value(str(tmp_path / 'missing.sqlite'))
    run(app)
    assert 'C10-Testdatenbank nicht gefunden' in app.error[0].value


def check_metrics(app, problem, result):
    rows = result['coverage']
    covered = sum(min(r['required'], r['assigned']) * r['slot_hours'] for r in rows)
    required = sum(r['required'] * r['slot_hours'] for r in rows)
    minimum = sum(max(0, r['minimum'] - r['assigned']) * r['slot_hours'] for r in rows)
    cent_minutes = [a.shift.minutes * problem['employees'][a.employee].wage_cents for a in result['assignments']]
    # The preview uses the legacy sum. The repair rounds the exact total once.
    cost = (Decimal(sum(cent_minutes)) / 6000 if result['method'] == 'cp_sat_repair'
            else sum(amount / 6000 for amount in cent_minutes))
    expected = {'Personalabdeckung': f'{covered / required:.2%}',
                'Plankosten (EUR)': f'{cost:.2f}', 'Personallücke (h)': f'{required-covered:.2f}',
                'Gedeckte Personalstunden': f'{covered:.2f}', 'Mindestbesetzungslücke (h)': f'{minimum:.2f}'}
    for role, label in [('KASSE', 'Kassenlücke (h)'), ('KUECHE', 'Küchenlücke (h)')]:
        gap = sum(max(0, slot.roles[role] - r[f'role_{role}']) * r['slot_hours']
                  for slot, r in zip(problem['slots'], rows, strict=True))
        expected[label] = f'{gap:.2f}'
    for label, value in expected.items():
        assert widget(app.metric, label).value == value
    return expected


def test_fresh_c10_plan_and_m0098_repair(preview):
    app = preview
    widget(app.checkbox, 'Bestätigten Referenzkontext für 23.–29.11.2026 laden').check()
    run(app)
    widget(app.button, 'Neuen Plan berechnen').click()
    run(app)
    _, problem, result, _ = app.session_state['planning_result']
    assert result['method'] == 'c10_fresh_cp_sat'
    assert problem['start'].date() == date(2026, 11, 23)
    assert len(problem['employees']) == 173
    base = check_metrics(app, problem, result)
    assert any('NICHT FREIGABEFÄHIG' in msg.value for msg in app.error)
    widget(app.radio, 'Ansicht').set_value('Ausfall-Neuplanung')
    run(app)
    widget(app.selectbox, 'Ausgangsplan').select('Aktueller Plan aus der Schichtplanung')
    run(app)
    widget(app.button, 'Ausgangsplan laden').click()
    run(app)
    duties = sorted((a.shift for a in result['assignments'] if a.employee == 'M0098'),
                    key=lambda s: (s.start.weekday() != 2, s.start))
    shift = duties[0]
    notice = shift.start - timedelta(hours=2)
    widget(app.selectbox, 'Ausgefallene Person').select('M0098')
    for key, value in [('notice', notice), ('begin', shift.start), ('end', shift.end)]:
        app.date_input(key=f'p4_{key}_day').set_value(value.date())
        app.time_input(key=f'p4_{key}_time').set_value(value.time())
    run(app)
    widget(app.button, 'Ausfall simulieren und Ersatz suchen').click()
    run(app)
    _, state, _, repair = app.session_state['phase4_result']
    assert state['affected_keys'] and set(state['absences']) == {'M0098'}
    assert repair['search_scope'] == 'bounded_two_duties'
    assert not repair['audit']['errors']
    after = check_metrics(app, problem, repair)
    repaired_keys = {a.key for a in repair['assignments']}
    reserve = problem['context'].reserve
    active = sum(a.shift.minutes for a in reserve if a.key in repaired_keys) / 60
    remaining = sum(a.shift.minutes for a in reserve if a.key not in repaired_keys) / 60
    assert widget(app.metric, 'Aktivierte Reservestunden').value == f'{active:.2f}'
    assert widget(app.metric, 'Verbleibende Reservestunden').value == f'{remaining:.2f}'
    print(json.dumps(dict(base=base, after=after, activated=active, remaining=remaining,
                          shift=str(shift.start), end=str(shift.end), affected=len(state['affected_keys']))))
