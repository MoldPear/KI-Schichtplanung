"""Focused regression tests for the M0001 role-offset bug."""
from pathlib import Path
import sys

import pytest

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from c10_replanning import (additional_role_gaps, additional_role_gap_total,
                            role_gap_objective_value, stage_bounds, role_gap_report)


def test_m0001_kitchen_gap_cannot_be_netted_against_closed_cash_gap():
    roles=('KASSE','KUECHE')
    before={'KASSE':1,'KUECHE':0}  # prior role gaps
    after={'KASSE':0,'KUECHE':1}   # Kasse closes, kitchen opens
    assert additional_role_gaps(before,after,roles)=={'KASSE':0,'KUECHE':1}
    assert additional_role_gap_total(before,after,roles)==1


def test_against_role_changes_use_same_value_in_objective_stage_bound_and_report():
    rows=[dict(branch='F01',start='2026-11-19T06:00',roles=('KASSE','KUECHE'),
               before={'KASSE':1,'KUECHE':0},after={'KASSE':0,'KUECHE':1},assignment_changes=1),
          dict(branch='F01',start='2026-11-19T06:15',roles=('KASSE','KUECHE'),
               before={'KASSE':1,'KUECHE':0},after={'KASSE':0,'KUECHE':1},assignment_changes=1)]
    objective=role_gap_objective_value(rows)
    bound=stage_bounds(rows)['additional_role_gap']
    reported=sum(r['additional_total'] for r in role_gap_report(rows))
    assert objective==bound==reported==2


def test_role_improvement_never_offsets_other_role_worsening():
    assert additional_role_gap_total({'KASSE':0,'KUECHE':2},
                                     {'KASSE':2,'KUECHE':0},
                                     ('KASSE','KUECHE'))==2
    assert additional_role_gap_total({'KASSE':1,'KUECHE':1},
                                     {'KASSE':1,'KUECHE':1},
                                     ('KASSE','KUECHE'))==0
