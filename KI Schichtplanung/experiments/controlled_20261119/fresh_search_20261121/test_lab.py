"""Small adversarial checks for isolated search changes; no production writes."""
from pathlib import Path
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import sys
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import lab
from restaurant_planning.optimization.domain import Employee,Shift,Slot,Assignment,PlanningContext,load_policy


def toy():
    start=datetime(2026,11,16)
    e=Employee('E0',dict(stammfiliale_id='F03',vorname='Test',nachname='E0',status='Aktiv',
        geburtsdatum='1990-01-01',vertrag_seit='2025-01-01',vertrag_befristet_bis=None,
        vertragsstunden_woche=6,flex_untergrenze_stunden=0,flex_obergrenze_stunden=6,
        bruttostundenlohn_eur=15,filialwechsel_grundsaetzlich='Nein',bereitschaft_nachtschicht='Ja',
        wochenendverfuegbar_grundsaetzlich='Ja',praferenz='',arbeit_auf_abruf='Nein'),
        {'Qualifikationen':[dict(qualifikation_code='KASSE',status='Aktiv',niveau=2)],
         'Verfügbarkeit':[dict(wochentag=d,verfuegbar_ab='00:00',verfuegbar_bis='00:00',bis_folgetag='Ja') for d in ['Mo','Di','Mi','Do','Fr','Sa','So']]})
    duties=[Assignment('E0',Shift(str(n),'F03',start+timedelta(hours=8),start+timedelta(hours=8+n)), 'KASSE') for n in [3,6]]
    slots=[Slot('F03',start+timedelta(hours=8,minutes=m),start+timedelta(hours=8,minutes=m+15),1,1,{'KASSE':1}) for m in range(0,360,15)]
    return dict(employees={'E0':e},assignments=duties,slots=slots,policy=lab.profile(load_policy()),
        context=PlanningContext(),start=start,end=start+timedelta(days=7),
        now=datetime(2026,11,11,12,tzinfo=ZoneInfo('Europe/Berlin')),schedule={'F03':(0,0)},rejected={})


def test_absolute_gain_prevents_short_duty_rest_lock_trap():
    p=toy(); layout=lab.Layout(p)
    absolute,_=lab.global_greedy(p,layout,1,'global')
    density,_=lab.global_greedy(p,layout,1,'density')
    assert sum(a.shift.minutes for a in absolute)==360
    assert sum(a.shift.minutes for a in density)==180
    assert not lab.errors(p,absolute) and not lab.errors(p,density)


def test_heuristic_keeps_reserve_and_leave_within_contract_cap():
    p=toy(); p['context'].leave_credits={'E0':60}
    a=p['assignments'][0]
    p['context'].reserve=[Assignment('E0',Shift('reserve','F03',p['start']+timedelta(days=2,hours=8),p['start']+timedelta(days=2,hours=11)),'KASSE')]
    chosen,_=lab.global_greedy(p,lab.Layout(p),1)
    assert not chosen  # 3h minimum + 3h booked + 1h leave would exceed 6h.
    assert lab.coverage(p,chosen)[0]['assigned']==0
    assert not lab.errors(p,chosen)


def test_geometry_search_keeps_same_feasible_hours_and_role_options():
    p=toy(); layout=lab.Layout(p); warm,_=lab.global_greedy(p,layout,1)
    chosen,info=lab.cp_geometry(p,layout,warm,{'E0'},1,1,'hint')
    assert info['complete_hint'] and info['status'] in {'OPTIMAL','FEASIBLE'}
    assert layout.quality(chosen)<=layout.quality(warm)
    assert not lab.errors(p,chosen)
    assert all(a.key in {b.key for b in p['assignments']} for a in chosen)


def test_reference_plan_guard_rejects_historical_and_confirmed_inputs():
    for path in ['old/cp_hybrid.json','old/confirmed_plan.json','old/fresh_plan.json']:
        with pytest.raises(RuntimeError,match='forbidden'): lab.no_reference('open',(path,'r',0))
    lab.no_reference('open',('fresh_inputs.pkl','r',0))
