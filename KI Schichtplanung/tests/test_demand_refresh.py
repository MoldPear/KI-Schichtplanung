"""Demand replacement preflight: reject broken sources before promotion."""
from copy import deepcopy
import importlib.util

import pytest

from restaurant_planning.pipeline import ROOT
from restaurant_planning.importers.excel import read_workbook

spec = importlib.util.spec_from_file_location('refresh_demand', ROOT/'scripts/refresh_demand.py')
refresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh)
SOURCE = ROOT/'data/raw/Bestelldaten/Synthetische_Bestellzahlen_4_Restaurants_12_Monate.xlsx'


@pytest.fixture(scope='module')
def sheets():
    return read_workbook(SOURCE)


def test_new_demand_controls_and_optional_event_fields(sheets, monkeypatch):
    monkeypatch.setattr(refresh, 'read_workbook', lambda _: sheets)
    result = refresh.validate_workbook(SOURCE)
    assert result['rows'] == 8760 and result['monthly_summary_matches'] == 48
    assert result['monthly_totals']['2025-11'] == 76506
    assert result['monthly_totals']['2026-10'] == 103021
    assert result['required_missing'] == {} and result['optional_blank']['ereignis_annahme'] > 0


@pytest.mark.parametrize('fault', ['missing', 'duplicate', 'opening', 'monthly', 'missing_month'])
def test_reject_inconsistent_workbook_before_import(sheets, monkeypatch, fault):
    changed = deepcopy(sheets)
    if fault == 'missing':
        changed['BESTELLUNGEN_STUNDE'][1][1][5] = None
    if fault == 'duplicate':
        changed['BESTELLUNGEN_STUNDE'].append(deepcopy(changed['BESTELLUNGEN_STUNDE'][1]))
    if fault == 'opening':
        changed['BESTELLUNGEN_STUNDE'][1][1][4] = 3
    if fault == 'monthly':
        changed['MONATSUEBERSICHT'][1][1][2] += 1
    if fault == 'missing_month':
        changed['MONATSUEBERSICHT'].pop()
    monkeypatch.setattr(refresh, 'read_workbook', lambda _: changed)
    with pytest.raises(ValueError):
        refresh.validate_workbook(SOURCE)
