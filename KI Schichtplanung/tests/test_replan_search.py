from ui_navigation import visit
"""Versioned search, truthful proof status and cumulative budget regressions."""
from datetime import datetime
import pytest
from ortools.sat.python import cp_model

from test_replanning import repair_problem,state_for
from restaurant_planning.optimization.replanning import solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan


def test_legacy_search_retains_original_parameters_and_four_stages(repair_problem,monkeypatch):
    original=cp_model.CpSolver; seen=[]
    class Capture(original):
        def Solve(self,model):
            seen.append((self.parameters.cp_model_presolve,self.parameters.linearization_level,
                         self.parameters.search_branching,self.parameters.max_time_in_seconds))
            return super().Solve(model)
    monkeypatch.setattr(cp_model,'CpSolver',Capture)
    result=solve_replan(state_for(repair_problem),strategy='legacy_v1')
    assert seen==[(False,0,cp_model.HINT_SEARCH,3*f) for f in [.45,.25,.2,.1]]
    assert result['search_strategy']=='legacy_v1' and len(result['stage_diagnostics'])==4
    assert not audit_replan(state_for(repair_problem),result)['errors']


def test_stable_search_reuses_only_remaining_budget_and_proves_small_repair(repair_problem):
    state=state_for(repair_problem)
    result=solve_replan(state)
    assert result['search_strategy']=='stable_v2'
    assert result['metrics']['additional_gap_hours']==0 and result['metrics']['changed_assignments']==1
    stages=result['stage_diagnostics']; used=0
    for row in stages:
        assert row['presolve'] and row['linearization_level']==2
        assert row['time_limit_seconds']==pytest.approx(3-used)
        used+=row['solver_wall_seconds']
    assert result['solver_status']=='OPTIMAL' and result['lexicographic_optimality_proven']
    assert result['assignment_changes_optimality_proven'] and result['primary_optimality_proven']


def test_feasible_status_is_not_upgraded_by_complete_coverage_or_later_goals(repair_problem,monkeypatch):
    original=cp_model.CpSolver
    class FeasibleOnly(original):
        def Solve(self,model):
            status=super().Solve(model)
            assert status==cp_model.OPTIMAL
            return cp_model.FEASIBLE
    monkeypatch.setattr(cp_model,'CpSolver',FeasibleOnly)
    result=solve_replan(state_for(repair_problem))
    assert result['complete'] and result['solver_status']=='FEASIBLE'
    assert not result['lexicographic_optimality_proven']
    assert not result['assignment_changes_optimality_proven']
    assert [s['status'] for s in result['stage_diagnostics']]==['FEASIBLE']


def test_late_timeout_preserves_compact_incumbent_without_global_proof(repair_problem,monkeypatch):
    original=cp_model.CpSolver; calls=[]
    class LateTimeout(original):
        def Solve(self,model):
            if calls: self.parameters.max_time_in_seconds=0
            calls.append(True)
            return super().Solve(model)
    monkeypatch.setattr(cp_model,'CpSolver',LateTimeout)
    state=state_for(repair_problem); result=solve_replan(state)
    assert [s['status'] for s in result['stage_diagnostics']]==['OPTIMAL','UNKNOWN']
    assert result['primary_optimality_proven'] and result['assignment_changes_optimality_proven']
    assert not result['lexicographic_optimality_proven'] and result['solver_status']=='FEASIBLE'
    assert result['metrics']['changed_assignments']==1 and not audit_replan(state,result)['errors']


def test_unknown_search_strategy_is_rejected(repair_problem):
    with pytest.raises(ValueError,match='Suchstrategie'):
        solve_replan(state_for(repair_problem),strategy='typo')


def test_equal_restoration_removes_gratuitous_warm_start_changes(repair_problem):
    from restaurant_planning.optimization.replanning import _output
    state=state_for(repair_problem)
    additions=[next(a for a in state['candidate_by_key'].values() if a.employee==identifier and a.role=='KASSE')
               for identifier in ['E2','E3']]
    warm=_output(state,state['original']+additions,'greedy_repair',0,dict(solver_status='NOT_USED'))
    assert warm['metrics']['additional_gap_hours']==0 and warm['metrics']['changed_assignments']==2
    result=solve_replan(state,warm)
    assert result['metrics']['additional_gap_hours']==0 and result['metrics']['changed_assignments']==1
    assert result['assignment_changes_optimality_proven']


def test_ui_switching_search_strategy_invalidates_previous_result(repair_problem,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from restaurant_planning.pipeline import ROOT
    from restaurant_planning.ui import replanning as ui
    monkeypatch.setattr(ui,'load_existing',lambda:repair_problem)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=60).run()
    fixture_problem,fixture_original=repair_problem
    from restaurant_planning.optimization.partial import finish
    fixture_result=finish(fixture_problem,fixture_original,'fixture',0)
    app.session_state['manual_latest_plans']={'original173':(('fixture',ui.input_revision()),fixture_problem,fixture_result,None)}
    app.session_state['scenario_preferences']={'original173':{'week':fixture_problem['start'].date()}}
    visit(app, 'Ausfall-Neuplanung')
    # The default Wednesday incident need not affect this Monday-only fixture;
    # either way it must produce a versioned and independently audited result.
    next(b for b in app.button if b.label=='Ausfall-Neuplanung starten').click().run()
    assert not app.exception and app.session_state['phase4_result'][3]['search_strategy']=='stable_v2'
    next(s for s in app.selectbox if s.label=='Ersatzsuche').set_value('legacy_v1').run()
    assert 'phase4_result' not in app.session_state
    next(b for b in app.button if b.label=='Ausfall-Neuplanung starten').click().run()
    assert not app.exception and app.session_state['phase4_result'][3]['search_strategy']=='legacy_v1'


def test_real_m0001_repair_recovers_one_hour_with_six_changes():
    from restaurant_planning.optimization import replan_service as service
    from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan
    before=service.protected_inputs()
    problem,original=service.load_existing()
    state=prepare_replan(problem,original,
        {'M0001':[(datetime(2026,11,18,12),datetime(2026,11,19,12))]},datetime(2026,11,18,10))
    warm=greedy_replan(state)
    assert warm['metrics']['additional_gap_hours']==4.5
    result=solve_replan(state,warm)
    assert result['metrics']['additional_gap_hours']==3.5
    assert result['metrics']['changed_assignments']==6
    assert result['primary_optimality_proven'] and result['assignment_changes_optimality_proven']
    assert not audit_replan(state,result)['errors'] and not result['legally_released']
    assert service.protected_inputs()==before
