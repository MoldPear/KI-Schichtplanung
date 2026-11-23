"""Geprüfte Nachfrage und vorab bekannte Öffnungszeitenannahmen."""
import hashlib
import json
import sqlite3
import numpy as np
import pandas as pd
from restaurant_planning.models.time import clock


def load_data(database):
    with sqlite3.connect(f'{database.as_uri()}?mode=ro',uri=True) as db:
        data=pd.read_sql_query('SELECT branch_id,start_local,end_local,orders,open_hours,data_origin FROM demand ORDER BY start_local,branch_id',db)
        refs=pd.read_sql_query("SELECT attributes FROM reference_data WHERE category='FILIALEN_ANNAHMEN'",db)
    data['timestamp']=pd.to_datetime(data.start_local)
    data['available_at']=pd.to_datetime(data.end_local)
    validate_data(data)
    schedule={}
    for text in refs.attributes:
        row=json.loads(text)
        schedule[row['filiale_id']]=(clock(row['oeffnet_annahme']),clock(row['schliesst_annahme'].split()[0]))
    if set(schedule)!=set(data.branch_id): raise ValueError('Öffnungszeitenannahmen fehlen')
    return data,schedule


def validate_data(data):
    if data.empty: raise ValueError('Keine Nachfrage vorhanden')
    required=['branch_id','timestamp','available_at','orders','open_hours','data_origin']
    if data[required].isna().any().any(): raise ValueError('Fehlende Nachfragewerte')
    if data.duplicated(['branch_id','timestamp']).any(): raise ValueError('Doppelte Nachfragefenster')
    for column in ['orders','open_hours']:
        if not np.isfinite(data[column].to_numpy(dtype=float)).all(): raise ValueError('Nicht endliche Werte')
    if ((data.orders<0)|(data.orders%1!=0)|(data.open_hours<0)|(data.open_hours>4)).any(): raise ValueError('Unplausible Zahlen')
    if ((data.open_hours==0)&(data.orders>0)).any(): raise ValueError('Bestellungen bei geschlossener Filiale')
    if ((data.available_at-data.timestamp)!=pd.Timedelta(hours=4)).any(): raise ValueError('Ungültige Fensterdauer')
    if ((data.timestamp.dt.hour%4!=0)|(data.timestamp.dt.minute!=0)|(data.timestamp.dt.second!=0)).any(): raise ValueError('Ungültiges Zeitraster')
    if set(data.data_origin)!={'synthetic'}: raise ValueError('Diese Modellversion erwartet ausschließlich gekennzeichnete synthetische Daten')
    expected=pd.date_range(data.timestamp.min().normalize(),data.timestamp.max().normalize()+pd.Timedelta(hours=20),freq='4h')
    for _, group in data.groupby('branch_id'):
        if set(group.timestamp)!=set(expected): raise ValueError('Lücken im Nachfragezeitraum')


def scheduled_hours(timestamp,branch,schedule):
    """Modellannahmen aus FILIALEN_ANNAHMEN; keine zukünftigen Ist-Werte."""
    start,end=schedule[branch]
    if start==end: return 4.0
    hour=timestamp.hour*60
    if end>start: return max(0,min(hour+240,end)-max(hour,start))/60
    return (max(0,min(hour+240,1440)-max(hour,start))+max(0,min(hour+240,end)-hour))/60


def fingerprint(data,schedule):
    content=data[['branch_id','timestamp','available_at','orders','open_hours','data_origin']].sort_values(['timestamp','branch_id']).to_csv(index=False)
    return hashlib.sha256((content+json.dumps(schedule,sort_keys=True)).encode()).hexdigest()
