from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import pandas as pd
from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.diagnostics import matching_size,compress_intervals
from restaurant_planning.optimization.domain import Employee
from restaurant_planning.optimization.eligibility import contains_interval,weekly_intervals


def test_distinct_role_matching_not_qualification_sum():
    assert matching_size({'KASSE':{'A'},'KUECHE':{'A'}},{'KASSE':1,'KUECHE':1})==1
    assert matching_size({'KASSE':{'A','B'},'KUECHE':{'A'}},{'KASSE':1,'KUECHE':1})==2
    assert matching_size({'KASSE':{'A','B','C'},'KUECHE':{'A'}},{'KASSE':2,'KUECHE':1})==3


def test_missing_next_day_does_not_drop_confirmed_overnight():
    e=Employee('fixture',{}, {'Verfügbarkeit':[dict(wochentag='Mo',verfuegbar_ab='19:00',verfuegbar_bis='02:00',bis_folgetag='Ja')]})
    begin,end=datetime(2026,11,17,1),datetime(2026,11,17,2)
    assert contains_interval(weekly_intervals(e,'Verfügbarkeit',begin,end),begin,end)
    assert not contains_interval(weekly_intervals(e,'Verfügbarkeit',begin,end),begin,datetime(2026,11,17,3))


def test_interval_summary_preserves_gaps_and_changed_counts():
    rows=[dict(branch_id='F01',start='2026-11-16T02:00:00',end='2026-11-16T02:15:00',available=0),
          dict(branch_id='F01',start='2026-11-16T02:15:00',end='2026-11-16T02:30:00',available=0),
          dict(branch_id='F01',start='2026-11-16T02:30:00',end='2026-11-16T02:45:00',available=1),
          dict(branch_id='F01',start='2026-11-16T03:00:00',end='2026-11-16T03:15:00',available=1)]
    result=compress_intervals(rows,['available'])
    assert len(result)==3 and result[0]['quarters']==2


def test_employee_counts_use_people_not_rejected_assignments():
    root=ROOT/'reports/phase3/diagnostics'
    employees=pd.read_csv(root/'employee_restrictions.csv')
    summary=pd.read_csv(root/'restaurant_summary.csv')
    assert employees.employee_id.nunique()==173
    assert summary.staff.sum()==173 and summary.employees_with_candidates.sum()==95
    assert summary.excluded_whole_week.sum()==78
    assert employees.minor.sum()==28
    assert ((~employees.minor)&(~employees.qualified_kassier)&(~employees.qualified_kitchen)).sum()==49
    for row in summary.itertuples():
        local=employees[employees.branch_id==row.branch_id]
        assert (local.candidate_count>0).sum()==row.employees_with_candidates
        assert local.active.all()


def test_diagnostic_upper_bound_still_disproves_complete_week():
    root=ROOT/'reports/phase3/diagnostics'
    slots=pd.read_csv(root/'sensitivity_15min.csv')
    assert (~slots.current_hard_possible).sum()==298
    assert (~slots.ideal_template_upper_bound_possible).sum()==298
    assert (~slots.additional_roles_upper_bound_possible).sum()==298
    assert (~slots.youth_approval_upper_bound_possible).sum()==298
    f01=slots[slots.branch_id=='F01']
    assert (f01.global_source_availability_count==0).sum()==7*4*4
    gaps=pd.read_csv(root/'bottlenecks_intervals.csv')
    assert gaps.quarters.sum()==298


def test_sources_and_productive_configuration_remain_unchanged():
    summary=json.loads((ROOT/'reports/phase3/diagnostics/summary.json').read_text(encoding='utf-8'))
    assert summary['raw_unchanged'] and summary['policy_unchanged']
    # This report archives the phase-3 policy. Phase 3.2 changes are authorized.
    assert summary['policy_sha256']==sha256((ROOT/'config/planning_phase3_original.json').read_bytes()).hexdigest()
    # This is an archived phase-3 run, not a promise that its demand source
    # remains the active source forever. Verify both sides of the authorized
    # replacement; personnel and historical schedules must still match exactly.
    refresh=json.loads((ROOT/'reports/demand_refresh/manifest.json').read_text(encoding='utf-8'))
    demand=ROOT/'data/raw/Bestelldaten/Synthetische_Bestellzahlen_4_Restaurants_12_Monate.xlsx'
    assert refresh['previous_source_sha256']!=refresh['new_source_sha256']
    assert sha256(demand.read_bytes()).hexdigest()==refresh['new_source_sha256']
    for path,digest in summary['raw_sha256'].items():
        source=Path(path)
        if source==demand:
            assert digest==refresh['previous_source_sha256']
            source=Path(refresh['archive'])/'previous_raw'/demand.name
        assert sha256(source.read_bytes()).hexdigest()==digest
    assert summary['missing_employee_weekday_rows']==425 and summary['no_availability_rows']==0
