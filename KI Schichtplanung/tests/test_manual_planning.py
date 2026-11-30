from ui_navigation import visit
"""Regression coverage for the missing manual UI, its state and sickness hand-off."""
from copy import deepcopy
from datetime import timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook
from streamlit.testing.v1 import AppTest

from test_replanning import repair_problem
from test_optimization import shift
from restaurant_planning.optimization.domain import Assignment, Slot
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.replanning import prepare_replan, solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan
from restaurant_planning.optimization.service import export_excel
from restaurant_planning.ui import manual_state


@pytest.fixture
def workspace(repair_problem):
    problem, chosen = repair_problem
    original = finish(problem, chosen[:1], 'fixture', 0)
    return manual_state.Workspace('original173', ('signature', problem, original, None))


def addition(w, person='E1', role='KUECHE'):
    return next(a for a in w.problem['assignments'] if a.employee == person and a.role == role)


def test_add_replace_remove_preview_and_log_leave_original_unchanged(workspace):
    w = workspace
    before = deepcopy((w.problem, w.original))
    candidate = addition(w)
    _, preview = w.preview(new=candidate)
    assert preview['complete'] and not w.changes
    with pytest.raises(ValueError, match='bestätigen'):
        w.apply(new=candidate)
    w.apply(new=candidate, confirmed=True, reason='Offene Küche besetzen')
    assert w.result['complete'] and w.history[0]['after'] == candidate
    assert w.history[0]['before'] is None and w.history[0]['timestamp']
    assert w.history[0]['reason'] == 'Offene Küche besetzen'
    w.release()
    replacement = addition(w, 'E2')
    w.apply(candidate.key, replacement, confirmed=True)
    assert not w.released and w.history[-1]['before'] == candidate
    w.apply(replacement.key, confirmed=True)
    assert not w.result['complete'] and w.export_result()['manual_hard_gaps']
    assert (w.problem, w.original) == before


def test_invalid_overlap_unknown_candidate_and_locked_duty_are_rejected(workspace):
    w = workspace
    for new in [addition(w, 'E0'), addition(w, 'E0', 'KASSE'),
                Assignment('E1', shift(hour=9), 'KUECHE')]:
        with pytest.raises(ValueError):
            w.apply(new=new, confirmed=True)
    old = w.result['assignments'][0]
    w.problem['context'].locked = [old]
    with pytest.raises(ValueError, match='Randdienste'):
        w.apply(old.key, confirmed=True)
    assert not w.changes


def test_release_blocks_hard_gaps_and_requires_demand_confirmation(workspace):
    w = workspace
    with pytest.raises(ValueError, match='Pflichtrollen'):
        w.release(accept_demand_gap=True)
    w.apply(new=addition(w), confirmed=True)
    w.problem['slots'] = [Slot(s.branch, s.start, s.end, 2, 3, s.roles) for s in w.problem['slots']]
    with pytest.raises(ValueError, match='Prognosebedarf'):
        w.release()
    w.release(accept_demand_gap=True)
    assert w.released and not w.result['complete']
    assert not w.export_result()['legally_released']
    # A fresh whole-plan audit is mandatory even if an earlier draft was valid.
    w.problem['employees']['E1'].attributes['status'] = 'Inaktiv'
    with pytest.raises(ValueError, match='Personalregeln'):
        w.release(accept_demand_gap=True)


def test_save_reload_scenario_isolation_and_excel(workspace, tmp_path):
    w = workspace
    w.apply(new=addition(w), confirmed=True, reason='Test')
    w.release()
    target = tmp_path / 'manual.sqlite'
    manual_state.save_workspace(w, target)
    assert manual_state.selectable_workspaces({}, 'demo199', target) == ({}, {})
    with pytest.raises(ValueError, match='nicht gefunden'):
        manual_state.open_workspace({}, 'demo199', w.id, target)
    loaded = manual_state.open_workspace({}, w.owner, w.id, target)
    assert loaded.original == w.original and loaded.problem == w.problem
    assert loaded.result == w.result and loaded.history == w.history and loaded.released
    workbook = load_workbook(BytesIO(export_excel(loaded.problem, loaded.export_result())))
    notes = dict(workbook['Hinweise'].values)
    assert notes['Arbeitsversion'] == w.id
    assert notes['Manuelle Änderungen'] == 1
    assert notes['Freigabe im Prototyp'] == w.released_at


def test_named_plan_save_rename_deduplicates_and_reopens(workspace,tmp_path):
    w=workspace
    target=tmp_path/'manual.sqlite'
    first=manual_state.save_named_plan(w,'Schichtplan Demo – 23.11.2026',target)
    second=manual_state.save_named_plan(w,'Eigener Präsentationsplan',target)
    catalog=manual_state.saved_plan_catalog(w.owner,target)
    assert first.id!=second.id and len(catalog)==2
    third=manual_state.save_named_plan(w,"Third plan",target)
    repeat=manual_state.save_named_plan(w,"Third plan",target)
    assert third.id==repeat.id and len(manual_state.saved_plan_catalog(w.owner,target))==3
    assert catalog[0]['label']=='Eigener Präsentationsplan'
    reopened=manual_state.open_workspace({},w.owner,second.id,target)
    assert reopened.problem==w.problem and reopened.result==w.result
    assert reopened.original==w.original and reopened.label=='Eigener Präsentationsplan'
    assert reopened.result['assignments']==w.original['assignments']


def test_named_plan_selector_reopens_persistent_version(workspace,tmp_path,monkeypatch):
    target=tmp_path/'manual.sqlite'
    monkeypatch.setattr(manual_state,'STORE',target)
    saved=manual_state.save_named_plan(workspace,'Demo für Auswahl',target)
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.saved_plan_views import choose_plan
choice,plan,catalog=choose_plan('original173',None,'saved_plan_selection')
st.write(choice, plan.label if plan else '')
''')
    app.run()
    assert not app.exception
    field=next(widget for widget in app.selectbox if widget.label=='Meine gespeicherten Schichtpläne')
    field.select(saved.id).run()
    assert not app.exception and saved.id in str(app)
    assert field.value==saved.id


def test_latest_plan_and_lookup_do_not_mix_scenarios_or_new_computations(workspace):
    w = workspace
    cached = ('signature', w.problem, w.original, None)
    state = dict(active_scenario=w.owner, planning_result=cached)
    assert manual_state.latest_plan(state, 'demo199') is None
    assert manual_state.for_plan(state, w.owner, cached) is None
    draft = manual_state.create_workspace(state, w.owner, cached)
    assert manual_state.create_workspace(state, w.owner, cached) is draft
    assert manual_state.for_plan(state, 'demo199', cached) is None
    newer = ('signature', deepcopy(w.problem), deepcopy(w.original), None)
    assert manual_state.for_plan(state, w.owner, newer) is None


def test_sickness_repair_from_reloaded_manual_plan(workspace, tmp_path):
    w = workspace
    w.apply(new=addition(w), confirmed=True)
    target = tmp_path / 'manual.sqlite'
    manual_state.save_workspace(w, target)
    loaded = manual_state.open_workspace({}, w.owner, w.id, target)
    before = deepcopy((loaded.result, loaded.original, loaded.problem))
    p = loaded.replan_problem()
    duty = addition(loaded)
    state = prepare_replan(p, loaded.result['assignments'],
                          {duty.employee: [(duty.shift.start, duty.shift.end)]},
                          duty.shift.start - timedelta(hours=2))
    result = solve_replan(state)
    assert state['affected_keys'] and result['complete']
    assert not audit_replan(state, result)['errors']
    assert (loaded.result, loaded.original, loaded.problem) == before
    assert loaded.replan_problem(use_manual=False)['assignments'] == p['assignments']


def field(app, kind, label):
    return next(w for w in getattr(app, kind) if w.label == label)


def test_manual_ui_edits_saves_releases_and_passes_plan_to_sickness(workspace, tmp_path, monkeypatch):
    from restaurant_planning.pipeline import ROOT
    monkeypatch.setattr(manual_state, 'STORE', tmp_path / 'ui.sqlite')
    w = workspace
    cached = ('signature', w.problem, w.original, None)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=60).run()
    app.session_state['manual_latest_plans'] = {w.owner: cached}
    app.session_state['scenario_preferences'] = {w.owner: {'week': w.problem['start'].date()}}
    visit(app, 'Manuelle Anpassung')
    assert not app.exception and not app.error
    field(app, 'selectbox', 'Person für neuen Dienst').select('E1').run()
    field(app, 'selectbox', 'Neuer Dienst (Zeit, Rolle und Pause)').select(addition(w)).run()
    field(app, 'checkbox', 'Angezeigte Auswirkungen bestätigen').check().run()
    field(app, 'text_input', 'Begründung (optional)').set_value('UI-Test')
    field(app, 'button', 'Änderung übernehmen').click().run()
    assert not app.exception and not app.error
    draft = next(iter(app.session_state['manual_workspaces'][w.owner].values()))
    assert draft.changes == 1 and draft.result['complete']
    field(app, 'button', 'Arbeitsversion speichern').click().run()
    field(app, 'button', 'Freigabe im Prototyp').click().run()
    assert not app.exception and not app.error and draft.released
    visit(app, 'Ausfall-Neuplanung')
    assert not app.exception and not app.error
    assert app.session_state['phase4_loaded'][2] == draft.result['assignments']


def test_manual_metrics_count_only_selected_week(workspace):
    w = workspace
    w.problem['scenario_id'] = 'original173'
    incoming = Assignment('E2', shift(w.problem['start'] - timedelta(days=1), hour=23, length=3), 'KASSE')
    # This bookkeeping unit test evaluates the existing summarizer, without changing rules.
    result = manual_state.evaluated(w.problem, [incoming])
    assert result['metrics']['staff_hours'] == 2
    assert result['metrics']['wage_cost_eur'] == 30


def test_c10_release_checks_contracts_of_people_without_duties(workspace):
    from restaurant_planning.optimization.c10_rules import profile
    w = workspace
    w.problem['policy'] = profile(w.problem['policy'])
    w.problem['policy']['enforce_contract_minimum'] = True
    w.problem['employees']['E3'].attributes['flex_untergrenze_stunden'] = 4
    w.problem['context'].leave_credits['E3'] = 240
    w.apply(new=addition(w), confirmed=True)
    w.release()
    assert w.released
    del w.problem['context'].leave_credits['E3']
    with pytest.raises(ValueError, match='contract_minimum'):
        w.release()


def test_real_c10_problem_can_be_saved_and_reopened(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from restaurant_planning.optimization.scenarios import prepare_scenario, scenario_revision
    p = prepare_scenario(datetime(2026, 11, 23), 'c10_173',
                         now=datetime(2026, 11, 18, 12, tzinfo=ZoneInfo('Europe/Berlin')))
    original = finish(p, [], 'persistence_fixture', 0)
    cached = (scenario_revision('c10_173'), p, original, None)
    w = manual_state.Workspace('c10_173', cached)
    w.label='C10-173 gespeicherter Teststand'
    target = tmp_path / 'real_c10.sqlite'
    assert manual_state.save_workspace(w, target) is None
    loaded = manual_state.open_workspace({}, w.owner, w.id, target)
    assert loaded.signature == w.signature
    assert loaded.problem['scenario_id'] == 'c10_173'
    assert len(loaded.problem['employees']) == 173
    assert loaded.problem['assignments'] == p['assignments']
    assert loaded.problem['context'] == p['context']
    assert loaded.problem['adjacent_by_person'] == p['adjacent_by_person']
