"""Shared Streamlit table renderer; preserve DataFrames and Styler formatting."""
import streamlit as st
import pandas as pd
from pandas.io.formats.style import Styler


def show_table(data, **kwargs):
    options = {'hide_index': True, 'width': 'stretch'}
    options.update(kwargs)
    return st.dataframe(data, **options)


def display_table(data, **kwargs):
    """Readable labels and German formats on copies; exports retain original data."""
    from .presentation import label, numeric_format
    from .theme import number
    import copy
    def date_text(value):
        if value is None or pd.isna(value):
            return '—'
        try:
            import re
            if isinstance(value,str) and re.match(r'^\d{2}\.\d{2}\.\d{4}(?:\s|$)',value): return value
            moment = pd.Timestamp(value)
            if moment.tzinfo is not None: moment=moment.tz_convert('Europe/Berlin')
            return moment.strftime('%d.%m.%Y' if isinstance(value,str) and len(value)==10 else '%d.%m.%Y %H:%M').strip()
        except (ValueError,TypeError):
            return str(value)
    source = data.data if isinstance(data, Styler) else data
    if not isinstance(source, pd.DataFrame):
        return show_table(data, **kwargs)
    frame = source.copy(deep=True)
    # Preserve positional Styler highlights while leaving the caller's object untouched.
    styled = copy.deepcopy(data) if isinstance(data, Styler) else frame.style
    styled.data = frame
    formats = {}
    for column in frame.columns:
        if pd.api.types.is_bool_dtype(frame[column]):
            formats[column] = lambda value: 'Ja' if value else 'Nein'
        elif pd.api.types.is_numeric_dtype(frame[column]):
            scale, decimals, suffix = numeric_format(column)
            if decimals is None:
                decimals = 0 if frame[column].dropna().mod(1).eq(0).all() else 2
            formats[column] = lambda value, s=scale, d=decimals, u=suffix: number(value * s, d, u)
        elif column in {'branch_id','stammfiliale_id','filiale_id','Filiale'}:
            formats[column] = lambda value: st.session_state.get('_restaurant_labels',{}).get(value,label(value)) if isinstance(value,str) else value
        elif column in {'method','model','split','role','kind','severity','scenario','status'}:
            formats[column] = lambda value: label(value) if isinstance(value, str) else value
        elif column in {'date','timestamp','start','end','start_local','end_local','geburtsdatum',
                         'vertrag_seit','vertrag_befristet_bis','Beginn','Ende','Zeitpunkt','Datum','Vertragsbeginn','Vertragsende'}:
            formats[column] = date_text
    styled = styled.format(formats, na_rep='—')
    # Relabel at the renderer layer so existing style selectors still match original columns.
    config = {column: st.column_config.Column(label(column),
                width=max(130, min(440, len(str(label(column))) * 8 + 36)), help=str(label(column)))
              for column in frame.columns}
    config.update(kwargs.pop('column_config', {}))
    if any(c in frame for c in ('vorname','Name','name','Mitarbeiter')):
        for column in ('mitarbeiter_id','employee_id','ID'):
            if column in frame: config[column]=None
    return show_table(styled, column_config=config, **kwargs)
