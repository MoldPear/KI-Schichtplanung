"""Save audited outage proposals locally, without promoting them to base plans."""
from contextlib import closing
from datetime import datetime,timezone
from pathlib import Path
import json
import sqlite3
from uuid import uuid4

from restaurant_planning.paths import ROOT
from restaurant_planning.optimization.replan_audit import audit_replan
from restaurant_planning.optimization.replan_service import payload
from .replan_proposal import as_proposal

STORE=ROOT/'data/processed/plan_proposals.sqlite'


def save_proposal(state,result,path=None):
    checked=audit_replan(state,result)
    if checked['errors']: raise ValueError('Der Planvorschlag besteht die Personal- und Besetzungsprüfung nicht und wird nicht gespeichert.')
    result=as_proposal(result)
    data=payload(state,result)
    data['document_type']='unconfirmed_plan_proposal'
    data['organizationally_confirmed']=False
    data['legally_released']=False
    identifier=uuid4().hex
    target=Path(path or STORE); target.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(target)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS plan_proposals (id TEXT PRIMARY KEY, owner TEXT, week TEXT, created TEXT, payload TEXT)')
        db.execute('INSERT INTO plan_proposals VALUES (?,?,?,?,?)',(identifier,state['problem'].get('scenario_id','legacy'),
            state['problem']['start'].date().isoformat(),datetime.now(timezone.utc).isoformat(),json.dumps(data,ensure_ascii=False)))
    return identifier


def saved_proposals(owner,path=None):
    target=Path(path or STORE)
    if not target.is_file(): return []
    with closing(sqlite3.connect(f'{target.resolve().as_uri()}?mode=ro',uri=True)) as db:
        return [dict(id=i,week=w,created=t,payload=json.loads(p)) for i,w,t,p in db.execute(
            'SELECT id,week,created,payload FROM plan_proposals WHERE owner=? ORDER BY created DESC',(owner,))]
