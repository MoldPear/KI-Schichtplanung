"""Read-only roster and gap filters on saved and regular result structures."""
from copy import deepcopy
import pytest
from streamlit.testing.v1 import AppTest
from restaurant_planning.ui.reference_planning import load_reference
from restaurant_planning.ui.planning_results import WEEKDAYS


@pytest.mark.parametrize('scenario',['original173','c10_173'])
@pytest.mark.parametrize('reference',[True,False])
def test_real_employee_roster_and_day_filters_preserve_exports(scenario,reference):
    cached=load_reference(scenario)
    cached[2]['reference_plan_used']=reference
    before=deepcopy(cached[2])
    app=AppTest.from_string('''
import streamlit as st
from restaurant_planning.ui.planning import render_result
render_result(st.session_state['fixture'])
''',default_timeout=60)
    app.session_state['fixture']=cached
    app.session_state['_restaurant_labels']={'F01':'Restaurant Nord','F02':'Restaurant Süd','F03':'Restaurant West','F04':'Restaurant Ost'}
    app.run()
    assert not app.exception and not app.error
    table=next(w.value for w in app.dataframe if 'Mitarbeiter' in w.value.columns)
    assert len(table)==len(cached[1]['employees'])
    assert set(table.ID)==set(cached[1]['employees'])
    assert not table.Mitarbeiter.str.contains('Offene Besetzung').any()
    assert any('⚠' in str(c) for c in table.columns)
    exported=app.session_state['_plan_presentation'][2]['excel']
    field=lambda label:next(w for w in app.selectbox if w.label==label)
    field('Ergebnisse anzeigen für').select('F01').run()
    field('Tag der Engpässe').select(cached[1]['start'].date()).run()
    assert not app.exception and not app.error
    gaps=next(w.value for w in app.dataframe if 'Gleichzeitig fehlende Mitarbeitende' in w.value.columns)
    assert set(gaps.Restaurant)=={'Restaurant Nord'}
    from datetime import datetime
    assert all(datetime.strptime(d,'%d.%m.%Y').weekday()==0 for d in gaps.Datum)
    assert gaps.Beginn.str.match(r'^\d{2}:\d{2}$').all()
    assert gaps.Ende.str.match(r'^\d{2}:\d{2}( \(\+1\))?$').all()
    assert app.session_state['_plan_presentation'][2]['excel']==exported
    assert cached[2]==before
