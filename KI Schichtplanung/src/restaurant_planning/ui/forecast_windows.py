"""Display four-hour totals and derived staffing without interpolating orders."""
import altair as alt
import pandas as pd
import streamlit as st

from restaurant_planning.forecasting.data import scheduled_hours
from .theme import chart_style

NAMES = {'F01': 'Restaurant Nord', 'F02': 'Restaurant Ost',
         'F03': 'Restaurant Mitte', 'F04': 'Restaurant Süd'}
STATUS = ['Geöffnet', 'Teilweise geöffnet', 'Geschlossen']
RESTAURANT_COLORS = {'F01': '#12304A', 'F02': '#008C95',
                     'F03': '#6E62A6', 'F04': '#CC7735'}


def window_segments(timestamp, branch, schedule):
    """Exact local opening boundaries; no finer-grained order estimates."""
    start = pd.Timestamp(timestamp)
    end = start + pd.Timedelta(hours=4)
    opening, closing = schedule[branch]
    if opening == closing:
        return [(start, end, True)]
    intervals = []
    # Overnight opening can belong to the previous operating day.
    for day in pd.date_range(start.normalize()-pd.Timedelta(days=1), end.normalize()):
        begin = day + pd.Timedelta(minutes=opening)
        finish = day + pd.Timedelta(minutes=closing)
        if closing < opening:
            finish += pd.Timedelta(days=1)
        if begin < end and start < finish:
            intervals.append((max(start, begin), min(end, finish)))
    segments = []
    cursor = start
    for begin, finish in sorted(intervals):
        if cursor < begin:
            segments.append((cursor, begin, False))
        segments.append((begin, finish, True))
        cursor = finish
    if cursor < end:
        segments.append((cursor, end, False))
    return segments


def clock_range(begin, end):
    finish = '24:00' if end == begin.normalize()+pd.Timedelta(days=1) else end.strftime('%H:%M')
    return f'{begin:%H:%M}–{finish}'


def window_data(frame, schedule, labels=None):
    """Add display metadata while preserving each original four-hour total."""
    labels = labels or NAMES
    rows = []
    for row in frame.to_dict('records'):
        start = pd.Timestamp(row['timestamp'])
        branch = row['branch_id']
        segments = window_segments(start, branch, schedule)
        opened = scheduled_hours(start, branch, schedule)
        if abs(float(row['open_hours'])-opened) > 1e-8:
            raise ValueError('Prognosefenster und Öffnungszeiten widersprechen sich.')
        row.update(window_end=start+pd.Timedelta(hours=4),
                   Fenster=f'{start:%d.%m.%Y} {start.hour:02d}–{start.hour+4:02d}',
                   Restaurant=labels.get(branch, NAMES.get(branch, branch)),
                   Fensterstatus=STATUS[2 if opened == 0 else 0 if opened == 4 else 1],
                   Öffnung=', '.join(clock_range(b,e) for b,e,on in segments if on) or 'geschlossen',
                   Schließzeit=', '.join(clock_range(b,e) for b,e,on in segments if not on) or 'keine')
        rows.append(row)
    return pd.DataFrame(rows)


def restaurant_color(data):
    branches = data[['branch_id','Restaurant']].drop_duplicates().sort_values('branch_id')
    return alt.Color('Restaurant:N',title=None,
        scale=alt.Scale(domain=branches.Restaurant.tolist(),
                        range=[RESTAURANT_COLORS[b] for b in branches.branch_id]),
        legend=alt.Legend(orient='bottom',direction='horizontal',columns=2))


def day_axis(data, column):
    start = pd.Timestamp(data[column].min()).normalize()
    end = pd.Timestamp(data[column].max()).normalize()
    # Main ticks are local midnights, never four-hour or hourly labels.
    days = pd.date_range(start,end,freq='D')
    stride = max(1,(len(days)+9)//10)
    return alt.Axis(values=days[::stride].tolist(),format='%d.%m.',
                    labelAngle=0,labelOverlap='greedy',title=None)


def order_chart(frame, schedule, labels=None, *, value='predicted_orders', series=None):
    data = window_data(frame, schedule, labels).sort_values(['branch_id','timestamp'])
    encoding = dict(
        x=alt.X('timestamp:T',title=None,axis=day_axis(data,'timestamp')),
        y=alt.Y(f'{value}:Q', title='Bestellungen im Vierstundenfenster', scale=alt.Scale(zero=True)),
        color=restaurant_color(data),
        order=alt.Order('timestamp:T'),
        tooltip=[alt.Tooltip('timestamp:T',title='Fensterbeginn',format='%d.%m.%Y %H:%M'),
                 alt.Tooltip('window_end:T',title='Fensterende',format='%d.%m.%Y %H:%M'),
                 alt.Tooltip('Restaurant:N'), alt.Tooltip('Öffnung:N'), alt.Tooltip('Schließzeit:N'),
                 alt.Tooltip('open_hours:Q',title='Offene Stunden'),
                 alt.Tooltip(f'{value}:Q',title='Bestellungen im Fenster',format=',.2f')])
    if series:
        encoding['strokeDash'] = alt.StrokeDash(f'{series}:N',title='Datenreihe')
        encoding['tooltip'].append(alt.Tooltip(f'{series}:N'))
    return alt.Chart(data).mark_line(interpolate='linear',strokeWidth=2.5,
        point=alt.OverlayMarkDef(filled=True,size=20)).encode(**encoding).properties(height=320)


def staffing_data(frame, schedule, labels=None):
    windows = window_data(frame, schedule, labels)
    rows = []
    for row in windows.to_dict('records'):
        for begin, end, opened in window_segments(row['timestamp'],row['branch_id'],schedule):
            rows.append(dict(branch_id=row['branch_id'],Restaurant=row['Restaurant'],Beginn=begin,Ende=end,
                Status='Geöffnet' if opened else 'Geschlossen',
                Personen=int(row['required_staff']) if opened else 0))
    return pd.DataFrame(rows)


def staffing_points(frame, schedule, labels=None):
    """Step starts plus terminal endpoints; only existing staffing and boundaries.

    A closing boundary starts a zero interval, an opening boundary starts the
    computed need. The last point extends the final step exactly to its end.
    Missing source windows start a separate path instead of inventing demand.
    """
    intervals = staffing_data(frame,schedule,labels)
    rows=[]
    for branch,group in intervals.groupby('branch_id',sort=True):
        previous=None
        run=0
        for row in group.sort_values('Beginn').to_dict('records'):
            if previous is not None and previous['Ende'] != row['Beginn']:
                rows.append(dict(previous,Beginn=previous['Ende'],Endpunkt=True))
                run+=1
            row.update(Verlauf=f'{branch}:{run}',Endpunkt=False)
            rows.append(row)
            previous=row
        if previous is not None:
            rows.append(dict(previous,Beginn=previous['Ende'],Endpunkt=True))
    return pd.DataFrame(rows)


def staffing_chart(frame, schedule, labels=None):
    data = staffing_points(frame, schedule, labels)
    return alt.Chart(data).mark_line(interpolate='step-after',strokeWidth=2.5).encode(
        x=alt.X('Beginn:T',title=None,axis=day_axis(data,'Beginn')),
        y=alt.Y('Personen:Q',title='Benötigte Mitarbeitende',scale=alt.Scale(zero=True),
                axis=alt.Axis(tickMinStep=1,format=',.0f')),
        color=restaurant_color(data),detail='Verlauf:N',order=alt.Order('Beginn:T'),
        tooltip=[alt.Tooltip('Beginn:T',format='%d.%m.%Y %H:%M'),
                 alt.Tooltip('Ende:T',format='%d.%m.%Y %H:%M'),
                 alt.Tooltip('Restaurant:N'),alt.Tooltip('Status:N'),
                 alt.Tooltip('Personen:Q',title='Benötigte Mitarbeitende')]).properties(height=320)


def show_orders(frame, schedule, labels=None, **options):
    if frame.empty:
        st.info('Für diese Auswahl liegen keine Prognosedaten vor.')
        return
    # Historical comparisons can contain more than 5,000 original windows.
    with alt.data_transformers.enable('default',max_rows=None):
        st.altair_chart(chart_style(order_chart(frame,schedule,labels,**options)),width='stretch')
    st.caption('Die Linien verbinden prognostizierte Vierstundenwerte (Gesamtmengen), keine kontinuierlichen Bestelleingänge. '
               'Teilweise geöffnete Fenster behalten ihre Prognose; genaue Fenster und offene Stunden stehen im Tooltip.')


def show_staffing(frame, schedule, labels=None):
    if frame.empty:
        return
    st.altair_chart(chart_style(staffing_chart(frame,schedule,labels)),width='stretch')
    st.caption('Berechnete Besetzung: konstant im geöffneten Anteil des jeweiligen Vierstundenfensters. '
               'Die Stufen wechseln an den tatsächlichen Intervall- und Öffnungsgrenzen; während der Schließzeit gilt null. '
               'Dies sind Personalbedarfswerte, keine feineren Bestellprognosen.')


def show_schedule(schedule):
    parts=[]
    for branch,(opening,closing) in schedule.items():
        text='24/7' if opening==closing else f'{opening//60:02d}:{opening%60:02d}–{closing//60:02d}:{closing%60:02d} Uhr'
        parts.append(f'{NAMES.get(branch,branch)}: {text}')
    st.caption('Öffnungszeiten: '+' · '.join(parts)+'. Nachtöffnungen gelten über Mitternacht; Schließgrenzen sind exklusiv.')
