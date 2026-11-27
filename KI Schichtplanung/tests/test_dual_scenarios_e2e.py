"""Real Streamlit entry point → forecast → solver → sickness → independent audit.

No solver mocks and no saved roster inputs. These tests take several minutes.
"""
import hashlib
import json
from datetime import date, timedelta

import pytest
from streamlit.testing.v1 import AppTest

from restaurant_planning.pipeline import ROOT
from restaurant_planning.paths import planning_database
from restaurant_planning.optimization.scenarios import DATABASE, DEMO, SCENARIOS
from restaurant_planning.optimization.c10_audit import errors, verify_rows
from restaurant_planning.optimization.service import export_excel
from restaurant_planning.optimization.replan_audit import audit_replan


def widget(elements, label):
    return next(w for w in elements if w.label == label)


def run(app):
    app.run(timeout=3600)
    assert not app.exception, [e.message for e in app.exception]


def hashes():
    paths = [p for folder in ('data','models') for p in (ROOT/folder).rglob('*') if p.is_file()]
    paths += [ROOT/'config/planning.json', DATABASE]
    return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def check_metrics(app, problem, result):
    rows=result['coverage']
    covered=sum(min(r['required'],r['assigned'])*r['slot_hours'] for r in rows)
    need=sum(r['required']*r['slot_hours'] for r in rows)
    assert result['metrics']['coverage_ratio']==pytest.approx(covered/need)
    from restaurant_planning.optimization.replan_audit import footprint
    minutes=[(a,sum(n for d,n in footprint(a).items() if problem['start'].date()<=d<problem['end'].date())) for a in result['assignments']]
    from decimal import Decimal
    cost=sum(Decimal(n)*problem['employees'][a.employee].wage_cents/6000 for a,n in minutes)
    assert result['metrics']['wage_cost_eur']==float(cost.quantize(Decimal('.01')))
    from restaurant_planning.ui.theme import number
    assert widget(app.metric,'Personalabdeckung').value==number(covered/need*100,2,' %')
    assert widget(app.metric,'Gedeckte Personalstunden').value==f'{covered:.2f}'
    assert widget(app.metric,'Plankosten (EUR)').value==f"{result['metrics']['wage_cost_eur']:.2f}"
    assert widget(app.metric,'Personallücke (h)').value==f'{need-covered:.2f}'
    minimum=sum(r['minimum_shortage']*r['slot_hours'] for r in rows)
    assert widget(app.metric,'Mindestbesetzungslücke (h)').value==f'{minimum:.2f}'
    for role,label in [('KASSE','Kassenlücke (h)'),('KUECHE','Küchenlücke (h)')]:
        gap=sum(max(0,s.roles.get(role,0)-r['role_'+role])*r['slot_hours'] for s,r in zip(problem['slots'],rows,strict=True))
        assert widget(app.metric,label).value==f'{gap:.2f}'


@pytest.mark.parametrize('scenario_id',['demo199','original173','c10_173'])
def test_plan_sickness_and_scenario_isolation(scenario_id):
    before=hashes()
    app=AppTest.from_file(str(ROOT/'app.py'))
    run(app)
    widget(app.selectbox,'Planungsszenario').select(scenario_id)
    widget(app.radio,'Ansicht').set_value('Nachfrageprognose')
    run(app)
    widget(app.date_input,'Prognosewoche (Montag)').set_value(date(2026,11,23))
    widget(app.button,'Wochenprognose berechnen').click()
    run(app)
    assert not app.error
    widget(app.radio,'Ansicht').set_value('Automatische Schichtplanung')
    run(app)
    if scenario_id != 'c10_173':
        widget(app.checkbox,'Testwoche mit simuliertem Planungszeitpunkt wiederholen').check()
    run(app)
    if scenario_id != 'c10_173':
        widget(app.date_input,'Wochenbeginn (Montag)').set_value(date(2026,11,23))
    run(app)
    widget(app.button,'Neuen Plan berechnen').click()
    run(app)
    assert 'planning_result' in app.session_state, [e.value for e in app.error]
    cached=app.session_state['planning_result']
    _,problem,result,_=cached
    # Preserve only this run's freshly computed duties for failure diagnosis.
    # This file is never an input to the application or a subsequent E2E run.
    import pickle
    diagnostic=ROOT/'.pytest_cache'/f'{scenario_id}_fresh_diagnostic.pkl'
    diagnostic.parent.mkdir(parents=True, exist_ok=True)
    with diagnostic.open('wb') as output:
        pickle.dump((dict(problem,assignments=result.get('assignments',[])),result),output)
    assert len(problem['employees'])==(199 if scenario_id=='demo199' else 173)
    assert problem['scenario_id']==result['scenario_id']==scenario_id
    assert result['reference_plan_used'] is False
    assert problem['original_provenance']['source']=='fresh_c10_scenario'
    assert result['assignments']
    assert not errors(problem,result['assignments'],check_contract=True)
    assert not verify_rows(problem,result['assignments'],result['coverage'])
    check_metrics(app,problem,result)
    assert export_excel(problem,result)[:2]==b'PK'
    if scenario_id=='demo199':
        assert sum(k.startswith('SYN_') for k in problem['employees'])==26
    elif scenario_id == 'original173':
        assert result['metrics']['coverage_ratio']<1
        assert not any(k.startswith('SYN_') for k in problem['employees'])
        from restaurant_planning.optimization.problem import load_employees
        assert problem['employees']==load_employees(planning_database())
        assert not problem['context'].reserve and not problem['context'].leave_credits
    else:
        assert problem['personnel_basis']['name'] == 'C10'
        assert problem['context'].reserve and problem['context'].leave_credits
        assert not any(k.startswith('SYN_') for k in problem['employees'])
    other='original173' if scenario_id=='demo199' else 'demo199'
    widget(app.selectbox,'Planungsszenario').select(other)
    run(app)
    assert 'planning_result' not in app.session_state
    widget(app.radio,'Ansicht').set_value('Ausfall-Neuplanung')
    run(app)
    assert 'Aktueller Plan aus der Schichtplanung' not in [o for w in app.selectbox if w.label=='Ausgangsplan' for o in w.options]
    widget(app.selectbox,'Planungsszenario').select(scenario_id)
    run(app)
    assert app.session_state['planning_result'][1]['scenario_id']==scenario_id
    widget(app.selectbox,'Ausgangsplan').select('Aktueller Plan aus der Schichtplanung')
    run(app)
    widget(app.button,'Ausgangsplan laden').click()
    run(app)
    # A genuinely assigned, future working shift; no no-op sickness simulation.
    future=[a for a in result['assignments'] if a.shift.start>=problem['start']+timedelta(days=1)]
    duty=next((a for a in future if a.employee=='M0098'),future[0])
    notice=duty.shift.start-timedelta(hours=2)
    widget(app.selectbox,'Ausgefallene Person').select(duty.employee)
    for key,value in [('notice',notice),('begin',duty.shift.start),('end',duty.shift.end)]:
        app.date_input(key=f'p4_{key}_day').set_value(value.date())
        app.time_input(key=f'p4_{key}_time').set_value(value.time())
    run(app)
    widget(app.button,'Ausfall simulieren und Ersatz suchen').click()
    run(app)
    assert 'phase4_result' in app.session_state, [e.value for e in app.error]
    _,state,_,repair=app.session_state['phase4_result']
    assert state['affected_keys']
    assert not audit_replan(state,repair)['errors']
    assert not repair['audit']['errors']
    check_metrics(app,problem,repair)
    for field,label in [('activated_reserve_hours','Aktivierte Reservestunden'),
                        ('remaining_reserve_hours','Verbleibende Reservestunden')]:
        assert widget(app.metric,label).value==f"{repair['metrics'][field]:.2f}"
    # A second roundtrip must retain the repair as well as its own base roster.
    widget(app.selectbox,'Planungsszenario').select(other)
    run(app)
    assert 'phase4_result' not in app.session_state
    widget(app.selectbox,'Planungsszenario').select(scenario_id)
    run(app)
    assert app.session_state['phase4_result'][3]['metrics']==repair['metrics']
    check_metrics(app,problem,repair)
    assert hashes()==before
    report=dict(scenario=scenario_id,people=len(problem['employees']),plan=result['metrics'],
                complete=result['complete'],repair=repair['metrics'],repair_complete=repair['complete'],
                affected_duties=len(state['affected_keys']),original_data_unchanged=True,
                reference_plan_used=result['reference_plan_used'],
                gaps=[row for row in result['coverage'] if row['shortage'] or row['minimum_shortage'] or row['role_shortage']])
    target=ROOT/'reports/dual_scenarios'
    target.mkdir(exist_ok=True)
    (target/f'{scenario_id}_e2e.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf8')
    # Even a partial plan must exercise sickness and write its actual gaps first.
    if scenario_id=='demo199':
        assert result['complete'], result['metrics']
        assert result['metrics']['coverage_ratio']==1
