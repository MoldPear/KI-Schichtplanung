"""RF → Kapazität → vier reale Personalmodelle → CP-SAT → unabhängige Prüfung."""
from copy import deepcopy
from datetime import datetime
from io import BytesIO
import json

from openpyxl import load_workbook
import numpy as np
import pandas as pd
import pytest

from restaurant_planning.pipeline import ROOT
from restaurant_planning.capacity import load_capacity_assumptions
from restaurant_planning.forecasting import training
from restaurant_planning.optimization.domain import load_policy
from restaurant_planning.optimization.problem import load_employees
from restaurant_planning.optimization.partial import finish
from restaurant_planning.optimization.reference33 import (
    load_scenario,plan_reference,audit_reference,protected_inputs,run,diagnose_original,
)
from restaurant_planning.optimization.service import export_excel
from restaurant_planning.optimization.service import save_result
from restaurant_planning.optimization.reporting32 import read_assignments


def test_capacity_defaults_read_central_configuration():
    assumptions=load_capacity_assumptions()
    policy=load_policy()
    assert assumptions.orders_per_employee_hour==policy['orders_per_employee_hour']==6
    assert assumptions.minimum_staff==policy['minimum_staff']==2


@pytest.mark.parametrize('rate,minimum',[(6,2),(7,3)])
def test_training_metadata_and_exports_use_same_central_values(tmp_path,monkeypatch,rate,minimum):
    """Train small real forests in isolation; never replace the saved project models."""
    database=(ROOT/'data/processed/planning.sqlite').resolve()
    (tmp_path/'config').mkdir()
    policy=load_policy(); policy.update(orders_per_employee_hour=rate,minimum_staff=minimum)
    (tmp_path/'config/planning.json').write_text(json.dumps(policy),encoding='utf-8')
    monkeypatch.setattr(training,'ROOT',tmp_path)
    monkeypatch.setattr(training,'CONFIGS',[dict(n_estimators=2,max_depth=2,min_samples_leaf=3,max_features=1.0)])
    monkeypatch.setattr(training,'analyze',lambda *args:None)
    monkeypatch.setattr(training,'plot_results',lambda *args:None)
    output=tmp_path/'reports'
    training.run_training(database,output)
    meta=json.loads((output/'metadata.json').read_text(encoding='utf-8'))
    assert meta['capacity_defaults']==dict(orders_per_employee_hour=rate,minimum_staff=minimum,validated=False)
    for name in ['future_forecast_default_capacity.csv','staffing_vs_historical_plan.csv']:
        frame=pd.read_csv(output/name)
        assert frame.orders_per_employee_hour.eq(rate).all() and frame.minimum_staff.eq(minimum).all()
    report=(output/'model_report.md').read_text(encoding='utf-8')
    assert f'Standardannahme {rate} Bestellungen/Mitarbeiterstunde und {minimum} Mitarbeitende' in report


@pytest.fixture(scope='module')
def reference():
    before=protected_inputs()
    problem,result,changes=plan_reference()
    checked=audit_reference(problem,result)
    assert protected_inputs()==before
    return problem,result,changes,checked


def test_end_to_end_four_restaurants_full_week(reference):
    problem,result,_,checked=reference
    assert len(problem['employees'])==173
    assert problem['end']-problem['start']==pd.Timedelta(days=7)
    assert problem['forecast_method']=='random_forest'
    assert result['method']=='cp_sat' and result['status']=='COMPLETE' and result['complete']
    assert result['synthetic'] and not result['legally_released']
    assert not checked['errors'] and checked['complete']
    assert checked['checked_slots']==4*7*8*4
    assert checked['uncovered_staff_quarters']==checked['minimum_deficit_quarters']==checked['role_deficit_quarters']==0
    for branch in ['F01','F02','F03','F04']:
        rows=[r for r in result['coverage'] if r['branch_id']==branch]
        assert len(rows)==7*8*4
        assert len({r['start'][:10] for r in rows})==7
        assert all(r['assigned']>=r['required'] and r['role_KASSE']>=1 and r['role_KUECHE']>=1 for r in rows)
    # A complete warm start alone is insufficient evidence that CP-SAT ran.
    assert len(result['branch_solver_statistics'])==4
    assert all(s['stage_values'] and s['stage_values'][0]==0 for s in result['branch_solver_statistics']), json.dumps(
        [{k:s.get(k) for k in ['branch','solver_status','stage_values','stage_diagnostics','seconds']}
         for s in result['branch_solver_statistics']],ensure_ascii=True)


def test_scenario_preserves_personnel_and_all_personal_rules(reference):
    problem,_,changes,_=reference
    original=load_employees(ROOT/'data/processed/planning.sqlite')
    policy=load_policy()
    for key,value in policy.items():
        if key not in ['profile','release_blockers']:
            assert problem['policy'][key]==value
    assert problem['policy']['release_blockers'][:len(policy['release_blockers'])]==policy['release_blockers']
    assert set(problem['employees'])==set(original)
    for identifier,e in problem['employees'].items():
        source=original[identifier]
        assert e.attributes==source.attributes
        assert {k:v for k,v in e.details.items() if k!='Verfügbarkeit'}=={k:v for k,v in source.details.items() if k!='Verfügbarkeit'}
        additions=[r for r in changes if r['kind']=='additional_availability' and r['entity']==identifier]
        assert e.details.get('Verfügbarkeit',[])==source.details.get('Verfügbarkeit',[])+[r['after'] for r in additions]
        for change in additions:
            assert change['synthetic'] and not e.minor(problem['start'].date())
            weekday=['Mo','Di','Mi','Do','Fr','Sa','So'][datetime.fromisoformat(change['date']).weekday()]
            assert change['after']['wochentag']==weekday
            assert change['before']==[r for r in source.details.get('Verfügbarkeit',[]) if r['wochentag']==weekday]
    assert sum(c['kind']=='opening_hours' for c in changes)==4


def test_reference_accounting_and_excel_export(reference,tmp_path):
    problem,result,_,checked=reference
    assert checked['staff_hours']==sum(a.shift.minutes for a in result['assignments'])/60
    assert checked['wage_cost_eur']==pytest.approx(result['metrics']['wage_cost_eur'],abs=.01)
    assert len(checked['employee_accounting'])==173 and checked['staff_hours']>0 and checked['wage_cost_eur']>0
    workbook=load_workbook(BytesIO(export_excel(problem,result)),read_only=True)
    assert workbook['Wochenübersicht'].max_row==176
    assert 'KEINE RECHTLICHE FREIGABE' in workbook['Wochenübersicht']['A1'].value
    assert 'synthetic' in workbook['Wochenübersicht']['A2'].value
    workbook.close()
    save_result(problem,result,tmp_path/'reference')
    saved=json.loads((tmp_path/'reference/result.json').read_text(encoding='utf-8'))
    saved['assignments']=read_assignments(saved)
    checked_saved=audit_reference(problem,saved)
    assert checked_saved['complete'] and not checked_saved['errors']
    assert saved['synthetic'] and saved['scenario_id']==load_scenario()['scenario_id']


@pytest.mark.parametrize('fault',['empty_complete','cost','coverage_metrics','availability','qualification','absence'])
def test_independent_reference_audit_rejects_tampering(reference,fault):
    original,result,_,_=reference
    problem=dict(original,employees=deepcopy(original['employees']))
    result=dict(result)
    if fault=='empty_complete': result['assignments']=[]
    if fault=='cost': result['metrics']=dict(result['metrics'],wage_cost_eur=0)
    if fault=='coverage_metrics': result['metrics']=dict(result['metrics'],required_staff_hours=0)
    if fault in ['availability','qualification','absence']:
        a=result['assignments'][0]; e=problem['employees'][a.employee]
        if fault=='availability': e.details['Verfügbarkeit']=[]
        if fault=='qualification': e.details['Qualifikationen']=[]
        if fault=='absence': e.details['Abwesenheiten']=[dict(von=a.shift.start.date().isoformat(),bis=a.shift.end.date().isoformat(),status='Genehmigt')]
    assert audit_reference(problem,result)['errors']


def test_empty_plan_is_never_complete(reference):
    problem,_,_,_=reference
    result=finish(problem,[],'cp_sat',0)
    assert result['status']=='PARTIAL_NOT_RELEASABLE' and not result['complete']
    checked=audit_reference(problem,result)
    assert not checked['complete'] and not checked['errors']


def test_reference_requires_explicit_synthetic_label(tmp_path):
    scenario=load_scenario(); scenario['synthetic']=False
    path=tmp_path/'scenario.json'; path.write_text(json.dumps(scenario),encoding='utf-8')
    with pytest.raises(ValueError,match='synthetisch'): load_scenario(path)


def test_reference_output_cannot_overwrite_old_results():
    with pytest.raises(ValueError,match='phase3_3'): run(ROOT/'reports/phase3_2')


def test_original_diagnostics_separate_missing_availability_from_qualifications(future_week,reference_staffing):
    before=protected_inputs()
    frame,summary=diagnose_original()
    assert protected_inputs()==before
    # Shortage depends on the forecast and the actual saved assignments. Check
    # the arithmetic and each branch instead of the superseded 564h snapshot.
    capacity=load_capacity_assumptions()
    expected=reference_staffing(future_week,capacity.orders_per_employee_hour,capacity.minimum_staff)
    frame['window']=pd.to_datetime(frame.start).dt.floor('4h')
    joined=frame.merge(expected[['timestamp','branch_id','expected_staff']],
        left_on=['window','branch_id'],right_on=['timestamp','branch_id'],how='left',validate='many_to_one')
    assert joined.expected_staff.notna().all()
    np.testing.assert_array_equal(joined.required,joined.expected_staff)
    np.testing.assert_array_equal(frame.shortage,(frame.required-frame.assigned).clip(lower=0))
    hours=(pd.to_datetime(frame.end)-pd.to_datetime(frame.start)).dt.total_seconds()/3600
    np.testing.assert_array_equal(hours,np.full(len(frame),.25))
    saved=json.loads((ROOT/'reports/phase3_2/cp_sat/result.json').read_text(encoding='utf-8'))
    assert (frame.shortage*hours).sum()==saved['metrics']['uncovered_staff_hours']
    totals=(frame.shortage*hours).groupby(frame.branch_id).sum().to_dict()
    assert {r['branch_id']:r['uncovered_staff_hours'] for r in summary}==totals
    assert {r['branch_id'] for r in summary}=={'F01','F02','F03','F04'}
    night=frame[(frame.branch_id=='F01')&frame.start.str.contains('T03:')]
    assert len(night)==7*4 and night.source_available.eq(0).all()
    assert night.missing_availability.all() and not night.missing_qualification.any()
    assert night.missing_mandatory_roles.all() and night.outside_synthetic_daytime_opening.all()
    assert {'personal_rule_reduction','shift_model_reduction','combined_week_limits_or_search'}<=set(frame.columns)
