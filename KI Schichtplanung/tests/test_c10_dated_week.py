from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
import pytest
from restaurant_planning.optimization import week_context
from restaurant_planning.optimization.c10_week_search import plan_week
from restaurant_planning.optimization.c10_rules import profile
from restaurant_planning.optimization.replanning import prepare_replan,solve_replan
from restaurant_planning.optimization.replan_audit import audit_replan
from test_optimization import problem, START


def document():
    return dict(week_start='2026-11-16',reserve=[],adjacent=[],boundary_complete=False,
                credit_minutes={str(n):0 for n in range(173)},
                confirmations=dict.fromkeys(('reserve','leave','boundary'),'Testfreigabe'))


@pytest.mark.parametrize('change',[{'week_start':'2026-11-23'},{'confirmations':{}},
                                  {'credit_minutes':{}},{'reserve':None},{'boundary_complete':None}])
def test_missing_weekly_confirmation_fails_before_planning(monkeypatch,change):
    doc=document()
    monkeypatch.setattr(week_context,'selected_version',lambda *_:dict(name='C10',effective_from='2026-11-16',people=doc['credit_minutes'].copy()))
    with pytest.raises(ValueError):
        week_context.load_week('unused',START,['F01','F02','F03','F04'],dict(doc,**change))


def test_independent_forecast_requires_exact_grid():
    monday=datetime(2027,2,1)
    now=datetime(2027,1,29,12,tzinfo=ZoneInfo('Europe/Berlin'))
    rows=[dict(branch_id='F01',timestamp=(monday+timedelta(hours=i*4)).isoformat(),
               predicted_orders=20) for i in range(42)]
    doc=dict(source='approved RF export',confirmed_by='test',method='random_forest',
             origin='2027-01-28',rows=rows)
    def load(d):
        return week_context.dated_forecast(d,monday,monday+timedelta(days=7),['F01'],{'F01':(0,0)},now)
    assert len(load(doc))==42
    for modified in (dict(doc,origin='2027-01-30'),dict(doc,rows=rows[:-1]),
                     dict(doc,rows=rows+[rows[0]]),dict(doc,rows=[dict(rows[0],predicted_orders=-1)]+rows[1:])):
        with pytest.raises(ValueError):
            load(modified)


def test_fresh_plan_can_be_repaired(problem):
    problem['policy']=profile(problem['policy'])
    problem['policy']['repair_seconds']=1
    problem['schedule']={'F03':(0,0)}
    result,_=plan_week(problem,rebuild_seconds=.05,cp_seconds=1)
    old=result['assignments']
    duty=old[-1]
    state=prepare_replan(problem,old,{duty.employee:[(duty.shift.start,duty.shift.end)]},
                         duty.shift.start-timedelta(hours=1))
    repaired=solve_replan(state)
    assert not audit_replan(state,repaired)['errors']
