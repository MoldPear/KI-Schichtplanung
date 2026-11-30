"""Display existing duties without changing assignments or planning metrics."""
import pandas as pd
import streamlit as st
from html import escape
from restaurant_planning.optimization.service import plan_rows
from .tables import display_table as show_table


def assignment_rows(problem, assignments):
    from .replan_proposal import duty_rows
    return duty_rows(problem,assignments,st.session_state.get('_restaurant_labels',{}))


def show_roster(frame):
    from .theme import number
    readable = frame.drop(columns=['ID'],errors='ignore').copy(deep=True)
    branches=getattr(st,'session_state',{}).get('_restaurant_labels',{})
    if 'Filiale' in readable:
        readable['Filiale']=readable['Filiale'].map(lambda b:branches.get(b,b))
    for column in readable.columns:
        if str(column).startswith(('Mo ','Di ','Mi ','Do ','Fr ','Sa ','So ')):
            readable[column]=readable[column].str.replace('KUECHE','Küche',regex=False).str.replace('KASSE','Kasse',regex=False).str.replace('SERVICE','Service',regex=False)
            for identifier,name in branches.items():
                readable[column]=readable[column].str.replace('['+identifier+']','['+name+']',regex=False)
    for column in readable.select_dtypes(include='number'):
        readable[column] = readable[column].map(lambda value: number(value,2,' h') if column=='Netto-Stunden' else number(value))
    gap_days=frame.attrs.get('ui_gap_days',[])
    if gap_days:
        st.caption('⚠ = Personalengpass an diesem Tag. Einzelheiten unter „Abdeckung & Engpässe“.')
    headings = ''.join('<th>'+escape(str(column))+(' <span style="color:#CC7735" title="Personalengpass – Details unter Abdeckung &amp; Engpässe">⚠</span>' if column in gap_days else '')+'</th>' for column in readable.columns)
    rows = ''.join('<tr>'+
                   ''.join('<td>'+escape(str(value)).replace('\n','<br>')+'</td>' for value in row)+'</tr>'
                   for index,row in enumerate(readable.itertuples(index=False,name=None)))
    st.html('<div class="roster-scroll" role="region" aria-label="Wochenplan" tabindex="0">'
            '<table><thead><tr>'+headings+'</tr></thead><tbody>'+rows+'</tbody></table></div>')
    with st.expander('Wochenplan als sortierbare Tabelle'):
        sortable=frame.copy(deep=True)
        for column in frame.columns:
            if str(column).startswith(('Mo ','Di ','Mi ','Do ','Fr ','Sa ','So ')):
                sortable[column]=readable[column]
        show_table(sortable.rename(columns={c:c+' ⚠' for c in gap_days}), height=420)


def changes_table(state, result):
    original = {a.key: a for a in state['original']}
    current = {a.key: a for a in result['assignments']}
    groups = [('Krankheitsbetroffen', [original[k] for k in state['affected_keys']]),
              ('Entfernt', [a for k, a in original.items() if k not in current]),
              ('Neu zugewiesen', [a for k, a in current.items() if k not in original])]
    frames = []
    for label, assignments in groups:
        frame = assignment_rows(state['problem'], assignments)
        if not frame.empty:
            frame.insert(0, 'Änderung', label)
            frames.append(frame)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
