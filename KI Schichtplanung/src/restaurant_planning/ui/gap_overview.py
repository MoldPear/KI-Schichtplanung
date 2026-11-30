"""One authoritative row selection for weekly shortages and their details."""
import pandas as pd
import streamlit as st
from math import isclose
from restaurant_planning.optimization.c10_audit import verify_rows
from restaurant_planning.optimization.domain import utc_minute
from .planning_results import branch_name, shortage_windows
from .theme import number
from .ui_links import edit_gap


def checked_gaps(problem,result,branch=None):
    if verify_rows(problem,result['assignments'],result['coverage']):
        raise ValueError('Besetzungsnachweis und tatsächliche Dienste stimmen nicht überein. Bitte den Plan erneut laden und prüfen.')
    hours=0
    for row in result['coverage']:
        duration=(utc_minute(pd.Timestamp(row['end']).to_pydatetime())-utc_minute(pd.Timestamp(row['start']).to_pydatetime()))/60
        if 'slot_hours' in row and not isclose(row['slot_hours'],duration,abs_tol=1e-9):
            raise ValueError('Die Zeitdauer im Besetzungsnachweis ist widersprüchlich.')
        hours+=row['shortage']*duration
    recorded=result.get('metrics',{}).get('uncovered_staff_hours')
    if recorded is not None and not isclose(hours,recorded,abs_tol=1e-7):
        raise ValueError('Die offenen Personalstunden stimmen nicht mit dem Besetzungsnachweis überein.')
    return shortage_windows(problem,result,branch).sort_values(['Beginn','Filiale']).reset_index(drop=True)


def identity(row):
    return (row.Filiale,row.Beginn.isoformat(),row.Ende.isoformat())


def overview_rows(gaps,names):
    rows=[]
    for row in gaps.itertuples():
        duration=(utc_minute(row.Ende.to_pydatetime())-utc_minute(row.Beginn.to_pydatetime()))/60
        rows.append({'Restaurant':names.get(row.Filiale,row.Filiale),'Datum':row.Beginn.strftime('%d.%m.%Y'),
            'Beginn':row.Beginn.strftime('%H:%M'),'Ende':row.Ende.strftime('%H:%M')+(' (+1)' if row.Ende.date()!=row.Beginn.date() else ''),
            'Dauer (Stunden)':duration,'Gleichzeitig fehlende Mitarbeitende':gaps.loc[row.Index,'Fehlende Personen'],
            'Fehlende Personalstunden':duration*gaps.loc[row.Index,'Fehlende Personen'],
            'Kasse fehlt':gaps.loc[row.Index,'Fehlende Kassenkräfte'],
            'Küche fehlt':gaps.loc[row.Index,'Fehlende Küchenkräfte'],
            'Mindestbesetzung fehlt':gaps.loc[row.Index,'Offene Mindestbesetzung']})
    return pd.DataFrame(rows)


def selection_key(state,key,problem,result,identities,branch):
    old=state.get(key+'_context')
    if not old or old[0] is not problem or old[1] is not result or old[2:]!=(identities,branch):
        state[key+'_generation']=state.get(key+'_generation',0)+1
        state[key+'_context']=(problem,result,identities,branch)
    return key+'_rows_'+str(state[key+'_generation'])


def selected_identity(identities,selected_rows):
    # Row numbers are used only against the exact table generation that emitted them.
    index=selected_rows[0] if selected_rows else 0
    if not isinstance(index,int) or not 0<=index<len(identities): index=0
    return identities[index] if identities else None


def render(problem,result,gaps,key,branch=None):
    st.subheader('Offene Besetzungen in der Woche')
    verified=checked_gaps(problem,result,branch)
    if verified.empty:
        st.caption('Keine offenen Personalbedarfe oder Pflichtrollen in dieser Ansicht.'); return
    days=sorted(set(verified.Datum))
    if st.session_state.get(key+'_day') not in [None,*days]: st.session_state[key+'_day']=None
    day=st.selectbox('Tag der Engpässe',[None,*days],format_func=lambda d:d.strftime('%d.%m.%Y') if d else 'Alle Tage',key=key+'_day')
    if day is not None: verified=verified[verified.Datum==day].reset_index(drop=True)
    names={b:branch_name(b) for b in verified.Filiale.unique()}
    identities=tuple(identity(r) for r in verified.itertuples())
    table_key=selection_key(st.session_state,key,problem,result,identities,branch)
    view=overview_rows(verified,names)
    def highlight(row):
        return ['background-color: #FBECE8; color: #8C3429' if c in ('Kasse fehlt','Küche fehlt','Mindestbesetzung fehlt') and pd.notna(row[c]) and row[c]>0
                else 'background-color: #FFF3E3; color: #8B521F' if c=='Gleichzeitig fehlende Mitarbeitende' and row[c]>0
                else '' for c in row.index]
    formats={c:(lambda v:number(v,2)) for c in ['Dauer (Stunden)','Fehlende Personalstunden']}
    styled=view.style.apply(highlight,axis=1).format(formats,na_rep='Nicht ausgewiesen')
    event=st.dataframe(styled,hide_index=True,width='stretch',height=min(390,75+35*len(view)),
        on_select='rerun',selection_mode='single-row',key=table_key,
        column_config={'Restaurant':st.column_config.TextColumn(width=180),
            'Datum':st.column_config.TextColumn(width=110),'Beginn':st.column_config.TextColumn(width=95),
            'Ende':st.column_config.TextColumn(width=105)})
    st.caption('Eine Zeile öffnet den Engpass. Fehlende Personalstunden = Dauer × fehlende Personen. Auch bei besetzter Kasse und Küche können für die erwartete Nachfrage weitere Mitarbeitende fehlen.')
    rows=event.selection.rows if event is not None else []
    selected=selected_identity(identities,rows)
    st.session_state[key+'_selected']=selected
    row=verified.iloc[identities.index(selected)]
    st.subheader('Engpass im Detail')
    st.write(f"{names[row.Filiale]} · {row.Beginn:%d.%m.%Y} · {row.Beginn:%H:%M}–{row.Ende:%H:%M}"+(' (+1)' if row.Ende.date()!=row.Beginn.date() else ''))
    detail=view.iloc[identities.index(selected)]
    st.write(f"Dauer: {number(detail['Dauer (Stunden)'],2)} Stunden · Maximal gleichzeitig fehlen: {int(row['Fehlende Personen'])} Mitarbeitende · Fehlende Personalstunden: {number(detail['Fehlende Personalstunden'],2)}")
    roles=[]
    for field,title in [('Fehlende Kassenkräfte','Kasse'),('Fehlende Küchenkräfte','Küche'),('Offene Mindestbesetzung','Mindestbesetzung')]:
        if pd.notna(row[field]) and row[field]>0: roles.append(f"{title}: {int(row[field])}")
    if roles: st.warning('Fehlende Pflichtbesetzung · '+' · '.join(roles))
    st.button('Diesen Engpass bearbeiten',key=key+'_edit',on_click=edit_gap,
              args=(problem,result,row.Filiale,row.Beginn.to_pydatetime()),type='secondary')
