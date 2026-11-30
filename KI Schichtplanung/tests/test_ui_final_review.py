"""Focused display/lifecycle regressions; no optimizer runs or personnel-file writes."""
from concurrent.futures import Future
from copy import deepcopy
from datetime import timedelta
from queue import Queue
from types import SimpleNamespace

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from test_replanning import repair_problem
from test_optimization import shift
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.domain import Assignment, Slot
from restaurant_planning.optimization.partial import finish
from restaurant_planning.ui import planning_results as views, progress
from ui_navigation import visit


@pytest.fixture
def plan(repair_problem):
    problem, chosen = repair_problem
    problem.update(scenario_id='original173', personnel_basis={'extrapolation': False})
    result = finish(problem, chosen[:1], 'fixture', 0)
    return problem, result


def test_shortage_windows_exact_counts_merge_and_source_unchanged(plan):
    problem, result = plan
    before = deepcopy((problem, result))
    gaps = views.shortage_windows(problem, result)
    assert len(gaps) == 1
    row = gaps.iloc[0]
    assert row['Filiale'] == 'F03' and row['Wochentag'] == 'Montag'
    assert row['Beginn'].hour == 8 and row['Ende'].hour == 12
    assert row['Benötigte Personen'] == 2 and row['Vorhandene Personen'] == 1
    assert row['Fehlende Personen'] == row['Offene Mindestbesetzung'] == 1
    assert row['Fehlende Kassenkräfte'] == 0 and row['Fehlende Küchenkräfte'] == 1
    assert (problem, result) == before


def test_role_only_shortage_and_unknown_role_counts_are_not_zero(plan):
    problem, result = plan
    two_cashiers = [a for a in problem['assignments'] if a.role == 'KASSE'][:2]
    result = finish(problem, two_cashiers, 'fixture', 0)
    gaps = views.shortage_windows(problem, result)
    assert gaps.iloc[0]['Fehlende Personen'] == 0
    assert gaps.iloc[0]['Fehlende Küchenkräfte'] == 1
    for row in result['coverage']:
        del row['role_KUECHE']
    gaps = views.shortage_windows(problem, result)
    assert pd.isna(gaps.iloc[0]['Fehlende Küchenkräfte'])


def test_intervals_split_when_counts_change_and_reject_mismatched_evidence(plan):
    problem, result = plan
    result['coverage'][0]['required'] = 3
    assert len(views.shortage_windows(problem, result)) == 2
    result['coverage'][0]['end'] = (problem['slots'][0].end+timedelta(minutes=1)).isoformat()
    with pytest.raises(ValueError, match='Zeitraster'):
        views.shortage_windows(problem, result)


def test_shortage_crossing_midnight_keeps_exact_end_and_day(plan):
    problem, result = plan
    start = problem['start']+timedelta(hours=23, minutes=45)
    end = start+timedelta(minutes=30)
    problem['slots'] = [Slot('F03', start, end, 2, 2, {'KASSE': 1, 'KUECHE': 1})]
    result['coverage'] = [dict(result['coverage'][0], start=start.isoformat(), end=end.isoformat())]
    gaps = views.shortage_windows(problem, result)
    assert gaps.iloc[0]['Wochentag'] == 'Montag'
    assert gaps.iloc[0]['Ende'].date() == end.date()
    roster = views.roster_view(problem, result, gaps=gaps)
    assert roster.attrs['ui_gap_days']==['Mo 16.11.']
    assert len(roster)==len(problem['employees'])
    assert views.shortage_table(gaps).iloc[0]['Bis']=='00:15 (+1)'


def test_branch_roster_includes_visiting_staff_and_filters_actual_duties(plan):
    problem, result = plan
    s = shift(branch='F01')
    problem['slots'].append(Slot('F01', s.start, s.end, 2, 2, {'KASSE': 1, 'KUECHE': 1}))
    result['assignments'].append(Assignment('E1', s, 'KUECHE'))
    result['coverage'].append(dict(result['coverage'][0], branch_id='F01', end=s.end.isoformat()))
    before = deepcopy((problem, result))
    frame = views.roster_view(problem, result, 'F01')
    assert set(frame['ID']) == {'E1'}
    assert 'F01' in frame.iloc[0]['Mo 16.11.'] and 'F03' not in frame.iloc[0]['Mo 16.11.']
    assert frame.attrs['ui_gap_days'] == ['Mo 16.11.']
    assert frame.iloc[0]['Netto-Stunden']==4
    assert (problem, result) == before


def test_progress_reuses_same_job_removes_live_status_and_rejects_second(monkeypatch):
    future = Future(); future.set_result(42)
    queue = Queue(); shutdowns = []
    executor = SimpleNamespace(shutdown=lambda **kw: shutdowns.append(kw))
    state = {'_ui_jobs': {repr(('first',)): (future, queue, executor)},
             '_ui_submission': 'planning', '_ui_calculation_origin': {'navigation': 'Schichtplanung'}}
    emptied = []
    holder = SimpleNamespace(empty=lambda: emptied.append(True), info=lambda *a: pytest.fail('stale running status'),
                             progress=lambda *a, **k: None)
    monkeypatch.setattr(progress, 'st', SimpleNamespace(session_state=state, progress=lambda *a, **k: holder,
                                                       empty=lambda: holder))
    def forbidden(*args, **kwargs):
        pytest.fail('A second worker must not start')
    with pytest.raises(RuntimeError, match='andere Berechnung'):
        progress.run_with_progress(forbidden, job_key=('second',))
    assert progress.job_exists(state, ('first',))
    assert progress.run_with_progress(forbidden, job_key=('first',)) == 42
    assert len(emptied) == 2 and shutdowns == [{'wait': False}]
    assert not progress.busy(state) and '_ui_calculation_origin' not in state


def test_submission_and_navigation_guard_keep_origin(monkeypatch):
    state = {'navigation': 'Schichtplanung', 'scenario_selector': 'original173'}
    monkeypatch.setattr(progress, 'st', SimpleNamespace(session_state=state))
    progress.submit('planning')
    state.update(navigation='Dashboard', scenario_selector='demo199')
    progress.submit('repair')
    progress.restore_navigation(state)
    assert state['navigation'] == 'Schichtplanung' and state['scenario_selector'] == 'original173'
    assert progress.requested('planning') and not progress.requested('repair')


def field(app, kind, label):
    return next(w for w in getattr(app, kind) if w.label == label)


def test_actual_button_worker_lifecycle_filter_export_and_previous_plan(plan, monkeypatch):
    from restaurant_planning.optimization import scenarios
    calls = []
    def worker(start, scenario, *, progress, **kwargs):
        calls.append((scenario, kwargs))
        progress({'progress': .5, 'label': 'Kontrollierte Testaufgabe'})
        return *plan, None
    monkeypatch.setattr(scenarios, 'compute_scenario', worker)
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    visit(app, 'Schichtplanung')
    field(app, 'button', 'Wochenplan erstellen').click().run()
    assert not app.exception
    assert len(calls) == 1
    assert not app.sidebar.radio[0].disabled
    assert not field(app, 'button', 'Wochenplan erstellen').disabled
    assert not any('Berechnung läuft' in w.value or 'bleiben Navigation' in w.value for w in app.info)
    assert any('UNVOLLSTÄNDIG' in w.value for w in app.warning)
    assert any('Offene Besetzungen' in w.value for w in app.subheader)
    display = app.session_state['_plan_presentation'][2]
    exported = display['excel']
    field(app, 'selectbox', 'Ergebnisse anzeigen für').select('F03').run()
    assert not app.exception and len(calls) == 1
    assert app.session_state['_plan_presentation'][2]['excel'] == exported
    field(app,'button','Einstellungen').click().run()
    field(app, 'selectbox', 'Bestellungen pro Mitarbeiterstunde').select(7).run()
    field(app,'button','Zurück zur Wochenplanung').click().run()
    assert not app.exception and len(calls) == 1
    assert any('Letzten erfolgreichen' in e.label for e in app.expander)
    assert any('früheren Eingaben' in w.value for w in app.warning)
    def failed(*args, **kwargs):
        raise ValueError('Kontrollierter Testfehler')
    monkeypatch.setattr(scenarios, 'compute_scenario', failed)
    field(app, 'button', 'Wochenplan erstellen').click().run()
    assert not app.exception
    assert any('Kontrollierter Testfehler' in e.value for e in app.error)
    assert not any('Berechnung läuft' in w.value for w in app.info)
    assert not progress.busy(app.session_state)
    assert app.session_state['manual_latest_plans']['original173'][2] is plan[1]
    assert any('Letzten erfolgreichen' in e.label for e in app.expander)


def test_running_job_disables_navigation_and_all_planning_inputs(plan, monkeypatch):
    from restaurant_planning.ui import planning
    from restaurant_planning.optimization import scenarios
    captured = []
    original = planning.run_with_progress
    def inspect(function, *args, **kwargs):
        import streamlit as st
        # Read the already emitted widgets while still in the calculation script.
        assert progress.busy(st.session_state)
        captured.append(st.session_state['navigation'])
        return original(function, *args, **kwargs)
    monkeypatch.setattr(planning, 'run_with_progress', inspect)
    monkeypatch.setattr(scenarios, 'compute_scenario', lambda *a, **k: (*plan, None))
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    visit(app, 'Schichtplanung')
    # Retain an unfinished job without blocking the test to inspect the busy view.
    def paused(*args, **kwargs):
        import streamlit as st
        st.session_state['_ui_jobs'] = {'paused': (None, None, None)}
        st.stop()
    monkeypatch.setattr(planning, 'run_with_progress', paused)
    field(app, 'button', 'Wochenplan erstellen').click().run()
    assert not app.exception
    assert app.sidebar.radio[0].disabled
    assert all(w.disabled for kind in ['selectbox','radio','date_input','number_input','checkbox','multiselect','button']
               for w in getattr(app, kind))
    assert any('sicherer Seitenwechsel' in w.value for w in app.info)
    app.session_state['_ui_jobs'] = {}
    monkeypatch.setattr(planning, 'run_with_progress', inspect)
    app.run()
    assert not app.exception and captured == ['Schichtplanung']


@pytest.mark.parametrize('reference', [False, True])
def test_plan_source_and_reference_excel_provenance(plan, reference):
    problem, result = plan
    result.update(reference_plan_used=reference, load_performance={'total_seconds': 0})
    problem['original_provenance'] = {'reference_sha256': 'fixture-digest'}
    source = '''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
'''
    app = AppTest.from_string(source)
    app.session_state['fixture'] = ('fixture', problem, result, None)
    app.run()
    assert not app.exception
    text = '\n'.join(w.value for w in [*app.info, *app.caption])
    assert 'Neu berechneter Wochenplan' not in text
    if reference:
        assert 'Geprüfter Referenzplan · keine neue Schichtoptimierung' in text
        from io import BytesIO
        from openpyxl import load_workbook
        book = load_workbook(BytesIO(app.session_state['_plan_presentation'][2]['excel']))
        assert ('reference_sha256', 'fixture-digest') in list(book['Hinweise'].values)
    # Technical JSON is present but always in a collapsed expert area.
    for expander in app.expander:
        if 'Expertenbereich' in expander.label:
            assert not expander.proto.expanded


def test_no_raw_json_in_normal_planning_view():
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    visit(app, 'Schichtplanung')
    field(app,'button','Einstellungen').click().run()
    field(app,'checkbox','Testwoche mit simuliertem Planungszeitpunkt wiederholen').check().run()
    assert not app.exception and not app.json
    assert not any(c.label=='Technische Entwicklungstests öffnen' for c in app.checkbox)
    field(app,'button','Zurück zur Wochenplanung').click().run()
    field(app,'radio','Ausführung').set_value('Schnell-Demo').run()
    field(app,'button','Schnell-Demo laden').click().run()
    experts = [e for e in app.expander if 'Expertenbereich' in e.label]
    assert not experts


def test_repair_callback_exports_and_failure_retain_last_result(repair_problem, monkeypatch):
    from restaurant_planning.ui import replanning
    from restaurant_planning.optimization.replanning import prepare_replan, _output
    problem, original = repair_problem
    calls = []
    monkeypatch.setattr(replanning, 'load_existing', lambda: (problem, original))
    def worker(p, old, absences, now, protected, boundary, complete, strategy, *, progress):
        calls.append(True)
        state = prepare_replan(p, old, absences, now, protected, boundary, complete)
        # Audit the existing assignments; do not run any optimizer/search.
        result = _output(state, old, 'cp_sat_repair', 0,
                         {'search_strategy': strategy, 'solver_status': 'TEST_AUDITED', 'stage_diagnostics': []})
        return state, result, result
    monkeypatch.setattr(replanning, 'compute_repair', worker)
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    fixture_problem,fixture_original=(problem, original)
    from restaurant_planning.optimization.partial import finish
    fixture_result=finish(fixture_problem,fixture_original,'fixture',0)
    app.session_state['manual_latest_plans']={'original173':(('fixture',replanning.input_revision()),fixture_problem,fixture_result,None)}
    app.session_state['scenario_preferences']={'original173':{'week':fixture_problem['start'].date()}}
    visit(app, 'Ausfall-Neuplanung')
    field(app, 'date_input', 'Meldedatum').set_value(problem['start'].date())
    field(app, 'time_input', 'Meldezeit').set_value(problem['start'].replace(hour=7).time())
    field(app, 'date_input', 'Ausfall ab Datum').set_value(problem['start'].date())
    field(app, 'time_input', 'Ausfall ab Uhrzeit').set_value(problem['start'].replace(hour=9).time())
    field(app, 'date_input', 'Ausfall bis Datum').set_value(problem['start'].date())
    field(app, 'time_input', 'Ausfall bis Uhrzeit').set_value(problem['start'].replace(hour=11).time()).run()
    field(app, 'button', 'Ausfall-Neuplanung starten').click().run()
    assert not app.exception and not app.error and len(calls) == 1
    assert len(app.get('download_button')) == 0
    assert field(app,'button','Ausfall-Neuplanung starten').disabled
    assert not app.sidebar.radio[0].disabled
    previous = app.session_state['phase4_result']
    assert previous[1]['affected_keys'] and not previous[3]['complete']
    assert any('Teilweise gedeckt' in w.value for w in app.markdown)
    field(app, 'time_input', 'Ausfall bis Uhrzeit').set_value(problem['start'].replace(hour=13).time()).run()
    assert not app.exception and len(calls) == 1
    assert 'phase4_result' not in app.session_state
    assert any('Die Auswahl wurde' in v.value for v in app.caption)
    assert not field(app, 'button', 'Ausfall-Neuplanung starten').disabled
    assert app.session_state['_last_successful_repairs']['original173'] is previous
    assert len(app.get('download_button')) == 0
    def failed(*args, **kwargs):
        raise ValueError('Kontrollierter Reparaturfehler')
    monkeypatch.setattr(replanning, 'compute_repair', failed)
    field(app, 'button', 'Ausfall-Neuplanung starten').click().run()
    assert not app.exception
    assert any('Kontrollierter Reparaturfehler' in e.value for e in app.error)
    assert app.session_state['_last_successful_repairs']['original173'] is previous
    assert not any('Berechnung läuft' in e.value for e in app.info)
    assert len(app.get('download_button')) == 0


def test_reference_loader_matches_export_checksum_and_remembers_plan(plan, tmp_path, monkeypatch):
    import gzip
    import hashlib
    import json
    from restaurant_planning.ui import reference_planning as references, planning
    from restaurant_planning.optimization.service import plan_rows, export_excel
    problem, result = plan
    problem['data_fingerprint'] = 'fixture-fingerprint'
    saved = dict(scenario_id='original173', period_start=problem['start'].isoformat(),
                 data_fingerprint=problem['data_fingerprint'], policy=problem['policy'],
                 metrics=result['metrics'], plan=plan_rows(problem, result))
    from restaurant_planning.ui.reference_metadata import scenario_metadata
    saved.update(metadata=scenario_metadata(problem),coverage=result['coverage'])
    directory = tmp_path/'data/demo/reference_plans'
    directory.mkdir(parents=True)
    path = directory/'original173.json.gz'
    with gzip.open(path, 'wt', encoding='utf8') as stream:
        json.dump(saved, stream)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (directory/'manifest.json').write_text(json.dumps({'sha256': {path.name: digest},
        'scenarios': {'original173': {'metadata':saved['metadata']}}}))
    monkeypatch.setattr(references, 'ROOT', tmp_path)
    monkeypatch.setattr(references, 'prepare_scenario', lambda *a, **k: problem)
    monkeypatch.setattr(references, 'errors', lambda *a, **k: [])
    monkeypatch.setattr(references, 'scenario_revision', lambda *a: ('fixture',))
    monkeypatch.setattr(planning, 'input_revision', lambda *a: ('fixture',))
    cached = references.load_reference('original173')
    assert cached[2]['reference_plan_used']
    assert cached[1]['original_provenance']['reference_sha256'] == digest
    assert export_excel(cached[1], cached[2])
    monkeypatch.setattr(references, 'load_verified_reference', lambda *a: cached)
    app = AppTest.from_string('''
from restaurant_planning.ui.reference_planning import render_reference_planning
render_reference_planning('original173')
''').run()
    field(app, 'button', 'Referenzplan laden').click().run()
    assert not app.exception
    assert app.session_state['manual_latest_plans']['original173'] is cached


@pytest.mark.parametrize('scenario', ['original173', 'c10_173', 'demo199'])
def test_missing_fast_demo_never_silently_starts_optimization(scenario, tmp_path, monkeypatch):
    from restaurant_planning.ui import reference_planning
    from restaurant_planning.optimization import scenarios
    monkeypatch.setattr(reference_planning, 'ROOT', tmp_path)
    if scenario == 'demo199':
        from restaurant_planning.ui import saved_demo
        monkeypatch.setattr(saved_demo, 'SAVED_DEMO', tmp_path/'missing.pkl')
    def forbidden(*args, **kwargs):
        pytest.fail('Schnell-Demo must not start an optimizer')
    monkeypatch.setattr(scenarios, 'compute_scenario', forbidden)
    app = AppTest.from_file(str(ROOT/'app.py'), default_timeout=60).run()
    field(app, 'selectbox', 'Planungsszenario').select(scenario)
    visit(app, 'Schichtplanung')
    field(app, 'radio', 'Ausführung').set_value('Schnell-Demo').run()
    assert not app.exception
    if scenario == 'demo199':
        assert any('fehlt' in e.value for e in app.error)
    else:
        assert not any(b.label=='Schnell-Demo laden' for b in app.button)
    assert not progress.busy(app.session_state)


def test_all_four_branches_can_be_filtered_without_modifying_global_export(plan):
    problem, result = plan
    for branch in ['F01', 'F02', 'F04']:
        problem['slots'].extend(Slot(branch, s.start, s.end, s.demand, s.minimum, s.roles)
                                for s in list(problem['slots']) if s.branch == 'F03')
    result = finish(problem, result['assignments'], 'fixture', 0)
    app = AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
''', default_timeout=30)
    app.session_state['fixture'] = ('fixture', problem, result, None)
    app.run()
    assert not app.exception
    assert field(app, 'selectbox', 'Ergebnisse anzeigen für').options == [views.ALL, 'F01','F02','F03','F04']
    exported = app.session_state['_plan_presentation'][2]['excel']
    for branch in ['F01','F02','F03','F04']:
        field(app, 'selectbox', 'Ergebnisse anzeigen für').select(branch).run()
        assert not app.exception
        gaps = next(w.value for w in app.dataframe if 'Gleichzeitig fehlende Mitarbeitende' in w.value.columns)
        assert set(gaps['Restaurant']) == {branch}
        assert app.session_state['_plan_presentation'][2]['excel'] == exported
