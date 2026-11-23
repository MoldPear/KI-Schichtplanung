"""Isolated, explicitly hypothetical snapshots; no production writes/imports."""
from __future__ import annotations
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import csv
import hashlib
import json
import sqlite3
from rules import POLICY

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
START = datetime(2026, 11, 16)
DAYS = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So']
OPEN = {'F01': (0, 0), 'F02': (360, 120), 'F03': (420, 1380), 'F04': (420, 60)}
TRAINING = {'M0058':['KASSE','KUECHE'], 'M0081':['KUECHE'],
            'M0082':['KUECHE'], 'M0108':['KUECHE','KASSE'],
            'M0117':['KASSE'], 'M0125':['KUECHE'], 'M0144':['KASSE'],
            'M0146':['KUECHE','KASSE'], 'M0148':['KUECHE'], 'M0150':['KASSE']}
CAPS = {'M0002':40, 'M0035':32, 'M0036':32,
        'M0056':40, 'M0069':40, 'M0077':38, 'M0079':26}
RESERVES = [
    ('M0012',3,360,600), ('M0013',6,1080,1320),
    ('M0058',3,1200,1560), ('M0082',6,360,720),
    ('M0096',2,1080,1380), ('M0108',6,420,870),
    ('M0137',2,900,1260), ('M0137',3,480,720),
    ('M0164',2,720,900), ('M0146',2,720,900)]
SCENARIOS = {'M0001':['M0001'], 'M0136':['M0136'],
             'multiple':['M0136','M0138','M0139']}


def protected():
    paths = []
    for directory in ['data/raw','data/interim','data/processed','models','config','reports','src','tests','scripts']:
        paths += [p for p in (ROOT/directory).rglob('*')
                  if p.is_file() and '__pycache__' not in p.parts]
    paths += [ROOT/'data/processed/planning.sqlite', ROOT/'app.py', ROOT/'pyproject.toml']
    return {p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(set(paths))}


def load():
    uri = (ROOT/'data/processed/planning.sqlite').as_uri()+'?mode=ro&immutable=1'
    with sqlite3.connect(uri, uri=True) as db:
        people = {i:dict(attributes=json.loads(a),details=defaultdict(list))
                  for i,a in db.execute('SELECT mitarbeiter_id,attributes FROM employees')}
        for i,c,a in db.execute('SELECT mitarbeiter_id,category,attributes FROM employee_details'):
            people[i]['details'][c].append(json.loads(a))
    source = ROOT/'reports/staffing_review/capacity_window_scenarios.csv'
    with source.open(encoding='utf-8-sig',newline='') as f:
        forecast = [r for r in csv.DictReader(f) if float(r['orders_per_employee_hour'])==6]
    assert len(people)==173 and len(forecast)==168
    assert {x['origin'] for x in forecast}=={'2026-11-01'}
    assert abs(sum(float(x['predicted_orders']) for x in forecast)-23767.364771395078)<1e-6
    return people,forecast


def minutes(clock):
    h,m=map(int,clock.split(':')); return 60*h+m


def weekly(person,category='Verfügbarkeit'):
    fields = ('verfuegbar_ab','verfuegbar_bis') if category=='Verfügbarkeit' else ('referenzzeit_von','referenzzeit_bis')
    intervals=[]
    for day in range(-1,8):
        for row in person['details'].get(category,[]):
            if row['wochentag']!=DAYS[day%7]: continue
            s=day*1440+minutes(row[fields[0]])
            t=day*1440+minutes(row[fields[1]])+(1440 if row.get('bis_folgetag')=='Ja' else 0)
            # Newly agreed availability must not silently apply before 16 November.
            if row.get('experiment_valid_from')=='2026-11-16': s=max(s,0)
            if t>s: intervals.append((s,t))
    out=[]
    for s,t in sorted(intervals):
        if out and s<=out[-1][1]: out[-1]=(out[-1][0],max(t,out[-1][1]))
        else: out.append((s,t))
    return out


def cap(person):
    a=person['attributes']; result=min(POLICY['weekly'],float(a['flex_obergrenze_stunden'])*60)
    if a['arbeit_auf_abruf']=='Ja':
        calls=person['details'].get('Abrufvereinbarungen',[])
        if len(calls)!=1:return 0
        result=min(result,float(calls[0]['max_abrufstunden_woche'])*60)
    return round(result)


def absence_windows(person):
    return [(round((datetime.fromisoformat(r['von'][:10])-START).total_seconds()/60),
             round((datetime.fromisoformat(r['bis'][:10])+timedelta(days=1)-START).total_seconds()/60))
            for r in person['details'].get('Abwesenheiten',[]) if r['status']=='Genehmigt']


def leave_credit(original):
    """Explicit conservative synthetic credit, always calculated before overrides."""
    credits={}
    for i,p in original.items():
        amount=0; windows=weekly(p); absent=absence_windows(p)
        for day in range(7):
            if not any(a<=day*1440<b for a,b in absent):continue
            spans=[min(b,(day+1)*1440)-max(a,day*1440) for a,b in windows
                   if a<(day+1)*1440 and day*1440<b]
            span=max(spans,default=0)
            # Half-hour ceiling, bounded by source window, not an invented paid claim.
            net=min(480,span-(30 if span>360 else 0))
            amount+=max(0,net)
        credits[i]=min(cap(p),amount)
    return credits


def snapshot(original, caps=False, breadth='targeted'):
    people=deepcopy(original); changes=[]
    def add(i,day,start,end):
        row=dict(mitarbeiter_id=i,wochentag=DAYS[day],
                 verfuegbar_ab=f'{start//60:02}:{start%60:02}',
                 verfuegbar_bis=f'{(end%1440)//60:02}:{end%60:02}',
                 bis_folgetag='Ja' if end>=1440 else 'Nein',praeferenz='Möglich',
                 experiment_valid_from='2026-11-16')
        if row in people[i]['details']['Verfügbarkeit']:return
        people[i]['details']['Verfügbarkeit'].append(row)
        changes.append(dict(employee_id=i,sheet='Verfügbarkeit',action='add_window',new=row))
    for i,roles in TRAINING.items():
        for role in roles:
            old=next((r for r in people[i]['details']['Qualifikationen'] if r['qualifikation_code']==role),None)
            before=deepcopy(old)
            if old is None:
                old=dict(mitarbeiter_id=i,qualifikation_code=role,
                         qualifikation='Kasse & Bezahlen' if role=='KASSE' else 'Küche / Zubereitung')
                people[i]['details']['Qualifikationen'].append(old)
            old.update(niveau=2,niveau_beschreibung='Eigenständig',status='Aktiv',
                       experiment_hypothetical_training=True,experiment_valid_from='2026-11-16')
            changes.append(dict(employee_id=i,sheet='Qualifikationen',field=role,old=before,new=deepcopy(old)))
    # Qualified F01 night teams, no invented night or weekend willingness.
    for i,ds in {'M0003':[0,2,3],'M0009':[0,2],'M0013':[3],
                 'M0016':[5,6],'M0021':[4],'M0004':[6],'M0005':[1],
                 'M0017':[1],'M0035':[4],'M0006':[5]}.items():
        for day in ds:add(i,day,1140,1800)
    for i in ['M0004','M0016']:add(i,0,0,360)
    extra=[('M0034',5,930,1380),('M0025',5,1170,1680),('M0033',4,480,930),
           ('M0058',3,1200,1560),('M0054',4,1050,1560),('M0071',6,420,930),
           ('M0066',3,1140,1560),('M0066',4,1140,1560),('M0057',6,930,1380),
           ('M0067',6,930,1380),('M0063',1,420,930),('M0082',6,360,720),
           ('M0108',2,1080,1380),('M0105',5,420,930),('M0094',4,930,1380),
           ('M0106',3,450,960),('M0104',1,480,930),('M0117',1,420,930),
           ('M0117',3,420,930),('M0150',6,930,1380),('M0157',5,420,930),
           ('M0151',6,1140,1440),('M0162',2,420,870),('M0123',0,840,1380)]
    for i,day,s,t in extra:add(i,day,s,t)
    for i,day,s,t in RESERVES:add(i,day,s,t)
    if breadth=='extended':
        # Explicit optimistic sensitivity: a second eight-hour shift family, not 24/7.
        # Retain willingness, no youth or call-contract expansion. Target >2h gaps only.
        for i,p in people.items():
            a=p['attributes']
            if a['geburtsdatum'][:10]>'2008-11-16' or a['arbeit_auf_abruf']=='Ja':continue
            for day in range(7):
                if day>=5 and a['wochenendverfuegbar_grundsaetzlich']!='Ja':continue
                rows=[r for r in original[i]['details']['Verfügbarkeit'] if r['wochentag']==DAYS[day]]
                if not rows:
                    if day<4:continue # No indiscriminate seven-day availability.
                    s=420 if int(i[1:])%2==0 else 870
                else:
                    s=870 if minutes(rows[0]['verfuegbar_ab'])<720 else 420
                add(i,day,s,min(1380,s+510))
    if caps:
        for i,value in CAPS.items():
            a=people[i]['attributes'];old=a['flex_obergrenze_stunden'];a['flex_obergrenze_stunden']=value
            changes.append(dict(employee_id=i,sheet='Mitarbeitende',field='flex_obergrenze_stunden',old=old,new=value))
    assert set(people)==set(original) and len(people)==173
    for i,p in people.items():
        for field in ['geburtsdatum','stammfiliale_id','bereitschaft_nachtschicht',
                      'wochenendverfuegbar_grundsaetzlich','vertragsstunden_woche']:
            assert p['attributes'][field]==original[i]['attributes'][field]
        for cat in ['Abwesenheiten','Schulzeiten','Abrufvereinbarungen','Abruf-Referenzfenster']:
            assert p['details'].get(cat,[])==original[i]['details'].get(cat,[])
    return people,changes


def write_json(path,data):
    path=Path(path)
    if path.exists():raise FileExistsError(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2,default=str)
