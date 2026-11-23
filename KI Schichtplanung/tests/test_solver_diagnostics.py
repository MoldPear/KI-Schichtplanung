"""Raw CP-SAT termination status must survive valid fallback selection."""
from ortools.sat.python import cp_model
import importlib.util
import pytest
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization import partial
from test_optimization import problem


def test_solver_stage_diagnostics_preserve_status_and_limits(problem):
    warm=partial.greedy(problem)['assignments']
    chosen,stats=partial.solve_branch(problem,warm)
    assert chosen and stats['stage_diagnostics']
    for row in stats['stage_diagnostics']:
        assert row['status'] in ('OPTIMAL','FEASIBLE','UNKNOWN')
        assert row['workers']==1 and row['seed']==problem['policy']['seed']
        assert row['time_limit_seconds']==problem['policy']['solver_seconds']*[.55,.15,.30][row['stage']]
        assert row['elapsed_seconds']>=0 and row['process_cpu_seconds']>=0
        assert row['solver_wall_seconds']>=0 and row['deterministic_time']>=0


def test_unknown_status_is_not_hidden_by_a_complete_warm_start(problem,monkeypatch):
    warm=partial.greedy(problem)['assignments']
    original=cp_model.CpSolver

    class TimedOutSolver:
        def __init__(self):
            self.inner=original()
            self.parameters=self.inner.parameters

        def __getattr__(self,name):
            return getattr(self.inner,name)

        def Solve(self,model):
            # Simulate search termination before a first incumbent, not an
            # unavailable person or a changed business constraint.
            self.parameters.max_time_in_seconds=0
            return self.inner.Solve(model)

    monkeypatch.setattr(cp_model,'CpSolver',TimedOutSolver)
    chosen,stats=partial.solve_branch(problem,warm)
    assert chosen==warm and not partial.validate_assignments(problem,chosen)
    assert stats['solver_status']=='WARM_START_ONLY'
    assert stats['stage_values']==[] and not stats['coverage_optimality_proven']
    assert stats['stage_diagnostics'][0]['status']=='UNKNOWN'
    assert stats['stage_diagnostics'][0]['objective'] is None
    assert stats['stage_diagnostics'][0]['time_limit_seconds']==problem['policy']['solver_seconds']*.55


def test_diagnostic_sleep_guard_restores_previous_state_on_failure():
    spec=importlib.util.spec_from_file_location('diagnose_solver',ROOT/'scripts/diagnose_solver.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    calls=[]

    def request(flags):
        calls.append(flags)
        return module.ES_CONTINUOUS

    with pytest.raises(RuntimeError,match='controlled interruption'):
        with module.keep_awake(request) as state:
            assert state['requested'] and not state['power_plan_changed']
            assert not state['display_sleep_blocked']
            raise RuntimeError('controlled interruption')
    assert calls==[module.ES_CONTINUOUS|module.ES_SYSTEM_REQUIRED,module.ES_CONTINUOUS]
