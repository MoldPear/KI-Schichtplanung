"""Aktuelle RF-Prognose → gespeicherter Originalplan → beide echten Ausfälle."""
from copy import deepcopy
import json

import pytest

from restaurant_planning.optimization import replan_service as service
from restaurant_planning.optimization.replanning import prepare_replan,greedy_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan,coverage
from restaurant_planning.optimization.reporting32 import read_assignments


@pytest.fixture(scope='module')
def original_saved_plan():
    before=service.protected_inputs()
    problem,original=service.load_existing()
    assert problem['forecast_method']=='random_forest'
    yield problem,original
    assert service.protected_inputs()==before


@pytest.mark.parametrize('scenario_index',[0,1],ids=['single_absence','multiple_absences'])
def test_real_pipeline_repairs_without_hiding_original_gaps(original_saved_plan,scenario_index,tmp_path,monkeypatch):
    p,old=original_saved_plan; old_snapshot=deepcopy(old)
    scenario=service.default_scenarios(p,old)[scenario_index]; label=scenario.pop('label')
    state=prepare_replan(p,old,**scenario)
    warm=greedy_replan(state); result=solve_replan(state,warm)
    original_rows=coverage(p,old)
    original_gap=sum(r['shortage']*r['slot_hours'] for r in original_rows)
    for outcome in [warm,result]:
        assert outcome['metrics']['original_uncovered_hours']==original_gap
        assert outcome['metrics']['outage_added_gap_hours']>0
        assert outcome['metrics']['additional_gap_hours']<=outcome['metrics']['outage_added_gap_hours']
        assert outcome['metrics']['uncovered_staff_hours']<=outcome['metrics']['outage_uncovered_hours']
        assert outcome['metrics']['uncovered_staff_hours']==pytest.approx(
            original_gap+outcome['metrics']['additional_gap_hours']-outcome['metrics']['original_gap_improvement_hours'])
        assert not audit_replan(state,outcome)['errors'] and not outcome['legally_released']
        assert all(a in outcome['assignments'] for a in state['fixed_by_key'].values())
    def priorities(outcome):
        rows=outcome['coverage']
        return (sum(r['additional_shortage']+r['additional_minimum_shortage']+r['additional_role_shortage'] for r in rows),
                outcome['metrics']['changed_assignments'],sum(r['shortage']+r['minimum_shortage']+r['role_shortage'] for r in rows))
    assert priorities(result)<=priorities(warm)
    assert result['stage_diagnostics'] and all(d['seed']==p['policy']['seed'] and d['workers']==1 for d in result['stage_diagnostics'])
    assert old==old_snapshot
    monkeypatch.setattr(service,'ROOT',tmp_path)
    directory=tmp_path/'reports/phase4'/label
    service.write_scenario(state,[warm,result],directory)
    saved=json.loads((directory/'cp_sat_repair/result.json').read_text(encoding='utf-8'))
    saved['assignments']=read_assignments(saved)
    assert not audit_replan(state,saved)['errors']
