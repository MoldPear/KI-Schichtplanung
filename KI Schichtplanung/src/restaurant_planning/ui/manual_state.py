"""Scenario-owned manual drafts; source plans and personnel remain unchanged.

Snapshots live in a separate local SQLite file, never in the personnel database.
Only this application's own local snapshots are read (pickle is not an import format).
"""
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import pickle
import sqlite3
from uuid import uuid4

from restaurant_planning.pipeline import ROOT
from restaurant_planning.optimization.partial import summarize, validate_assignments

STORE = ROOT / 'data/processed/manual_workspaces.sqlite'


def evaluated(problem, chosen):
    result = summarize(problem, chosen, 'manual', 0)
    if problem.get('scenario_id'):
        from restaurant_planning.optimization.scenarios import week_metrics
        week_metrics(problem, result)
    return result


def personnel_errors(problem, chosen):
    errors = validate_assignments(problem, chosen)
    if problem['policy'].get('strategy') == 'c10_v1':
        from restaurant_planning.optimization.c10_audit import errors as c10_errors
        errors += c10_errors(problem, chosen, check_contract=True)
    return sorted(set(errors))


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def _named_plan_key(workspace):
    from .plan_versions import origin
    from .reference_metadata import fingerprint
    return fingerprint(dict(owner=workspace.owner,week=workspace.problem['start'].isoformat(),
        signature=workspace.signature,origin=origin(workspace.original),
        assignments=sorted(a.key for a in workspace.result['assignments']),
        change_log=[event.get('timestamp') for event in workspace.history]))


class Workspace:
    def __init__(self, owner, cached):
        self.id = uuid4().hex
        self.owner = owner
        self.signature, self.problem, self.original, _ = cached
        self.result = deepcopy(self.original)
        self.label = 'Manuelle Arbeitsversion'
        self.history = []
        self.availability_requests = []
        self.released_at = None

    @property
    def changes(self):
        return len(self.history)

    @property
    def released(self):
        return self.released_at is not None

    @property
    def status(self):
        return ('Technisch freigegeben im Prototyp · Zustimmung nicht dokumentiert' if self.released else
                'Änderungsvorschlag · Zustimmung nicht dokumentiert' if self.changes else 'Entwurf')

    def preview(self, old_key=None, new=None):
        chosen = list(self.result['assignments'])
        old = next((a for a in chosen if a.key == old_key), None)
        if old_key is not None and old is None:
            raise ValueError('Der ausgewählte Dienst ist nicht mehr vorhanden.')
        if old is None and new is None:
            raise ValueError('Keine Änderung ausgewählt.')
        if old == new:
            raise ValueError('Der Dienst wurde nicht geändert.')
        fixed = {a.key for a in self.problem['context'].locked}
        if old is not None and old.key in fixed:
            raise ValueError('Bestätigte Randdienste können hier nicht geändert werden.')
        if old is not None:
            chosen.remove(old)
        if new is not None:
            candidates = {a.key: a for a in self.problem['assignments']}
            if candidates.get(new.key) != new:
                raise ValueError('Der Dienst gehört nicht zum geprüften Kandidatenraum.')
            chosen.append(new)
        errors = personnel_errors(self.problem, chosen)
        if errors:
            raise ValueError('Personalregeln verletzt: ' + '; '.join(errors[:12]))
        result = evaluated(self.problem, chosen)
        return old, result

    def apply(self, old_key=None, new=None, *, reason='', confirmed=False):
        old, result = self.preview(old_key, new)
        if not confirmed:
            raise ValueError('Bitte die angezeigten Auswirkungen bestätigen.')
        self.result = result
        self.released_at = None
        self.history.append(dict(timestamp=timestamp(), before=old, after=new, reason=reason))

    def release(self, *, accept_demand_gap=False):
        errors = personnel_errors(self.problem, self.result['assignments'])
        if errors:
            raise ValueError('Personalregeln verletzt: ' + '; '.join(errors[:12]))
        result = evaluated(self.problem, list(self.result['assignments']))
        if any(r['minimum_shortage'] or r['role_shortage'] for r in result['coverage']):
            raise ValueError('Offene Mindestbesetzungen oder Pflichtrollen sperren die Freigabe.')
        if not result['complete'] and not accept_demand_gap:
            raise ValueError('Offenen Prognosebedarf ausdrücklich bestätigen.')
        self.result = result
        self.released_at = timestamp()

    def export_result(self):
        return dict(self.result, manual_status=self.status, manual_changes=self.changes,
                    manual_plan_id=self.id, manual_released_at=self.released_at,
                    organizational_status='unconfirmed_proposal',organizationally_confirmed=False,
                    manual_hard_gaps=any(r.get('minimum_shortage', 0) or r.get('role_shortage', 0)
                                         for r in self.result['coverage']),
                    legally_released=False)

    def replan_problem(self, *, use_manual=True):
        # Include the complete original candidate universe, not just edited duties.
        return deepcopy(self.problem)


def latest_plan(state, owner):
    cached = state.get('manual_latest_plans', {}).get(owner)
    if cached is None and state.get('active_scenario', owner) == owner:
        cached = state.get('planning_result')
    return cached


def for_plan(state, owner, cached):
    for workspace in state.get('manual_workspaces', {}).get(owner, {}).values():
        if workspace.problem is cached[1] and workspace.original is cached[2]:
            return workspace
    return None


def create_workspace(state, owner, cached):
    workspace = for_plan(state, owner, cached)
    if workspace is None:
        workspace = Workspace(owner, cached)
        state.setdefault('manual_workspaces', {}).setdefault(owner, {})[workspace.id] = workspace
    return workspace


def save_workspace(workspace, path=None):
    from .plan_versions import revision,origin,workspace_preserve_reason
    version=revision(workspace); saved_at=timestamp()
    target = Path(path or STORE)
    existing=False
    if target.is_file():
        try:
            with closing(sqlite3.connect(target)) as db:
                existing=db.execute('SELECT 1 FROM manual_workspaces WHERE id=? AND owner=?',
                                    (workspace.id,workspace.owner)).fetchone() is not None
        except sqlite3.OperationalError:
            existing=False
    if not workspace_preserve_reason(workspace) and not existing:
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS manual_workspaces '
                   '(id TEXT PRIMARY KEY, owner TEXT, week TEXT, label TEXT, status TEXT, snapshot BLOB)')
        columns={row[1] for row in db.execute('PRAGMA table_info(manual_workspaces)')}
        for name,kind in [('saved_at','TEXT'),('revision','TEXT'),('changes','INTEGER'),('origin','TEXT'),
                          ('preserve_reason','TEXT'),('kind','TEXT'),('plan_key','TEXT')]:
            if name not in columns: db.execute(f'ALTER TABLE manual_workspaces ADD COLUMN {name} {kind}')
        prior=db.execute('SELECT kind,plan_key FROM manual_workspaces WHERE id=? AND owner=?',
                         (workspace.id,workspace.owner)).fetchone()
        kind=prior[0] if prior and prior[0] else 'workspace'
        plan_key=prior[1] if prior else None
        source=origin(workspace.original)
        if kind=='saved_plan' and workspace.changes: source='manuelle Bearbeitung'
        db.execute('INSERT OR REPLACE INTO manual_workspaces (id,owner,week,label,status,snapshot,saved_at,revision,changes,origin,preserve_reason,kind,plan_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                   (workspace.id, workspace.owner, workspace.problem['start'].isoformat(),
                    workspace.label, workspace.status, pickle.dumps(workspace),saved_at,version,workspace.changes,
                    source,workspace_preserve_reason(workspace),kind,plan_key))
    workspace.saved_revision=version
    workspace.saved_at=saved_at


def selectable_workspaces(state, owner, path=None):
    from .plan_versions import workspace_preserve_reason
    drafts = state.get('manual_workspaces', {}).get(owner, {})
    saved = {}
    target = Path(path or STORE)
    if target.is_file():
        with closing(sqlite3.connect(f'{target.resolve().as_uri()}?mode=ro', uri=True)) as db:
            columns={row[1] for row in db.execute('PRAGMA table_info(manual_workspaces)')}
            fields=['saved_at','revision','changes','origin','preserve_reason','kind','plan_key']
            extra=','.join(name if name in columns else 'NULL' for name in fields)
            change_expr='changes' if 'changes' in columns else 'NULL'
            reason_expr='preserve_reason' if 'preserve_reason' in columns else 'NULL'
            snapshot_expr=f'CASE WHEN {change_expr} IS NULL OR {change_expr}=0 OR {reason_expr} IS NULL THEN snapshot END'
            for identifier, week, label, status, *metadata, snapshot in db.execute(
                    f'SELECT id, week, label, status,{extra},{snapshot_expr} FROM manual_workspaces WHERE owner=? ORDER BY rowid', (owner,)):
                record=dict(week=week, label=label, status=status,**dict(zip(fields,metadata,strict=True)))
                reason=record['preserve_reason']
                if reason is None and snapshot is not None:
                    try:
                        stored=pickle.loads(snapshot)
                        reason=(workspace_preserve_reason(stored) if isinstance(stored,Workspace)
                                and stored.owner==owner and stored.id==identifier else 'Änderungsstand nicht geprüft')
                    except (pickle.UnpicklingError,EOFError,AttributeError,TypeError,ValueError):
                        reason='Änderungsstand nicht geprüft'
                record['preserve_reason']=reason
                saved[identifier]=record
    return drafts, saved


def saved_plan_catalog(owner,path=None):
    """List explicitly saved plans from the existing local snapshot store."""
    target=Path(path or STORE)
    if not target.is_file(): return []
    with closing(sqlite3.connect(f'{target.resolve().as_uri()}?mode=ro',uri=True)) as db:
        columns={row[1] for row in db.execute('PRAGMA table_info(manual_workspaces)')}
        if 'kind' not in columns: return []
        return [dict(id=i,week=week,label=label,status=status,saved_at=saved_at,
                     changes=changes,origin=origin,preserve_reason=reason)
                for i,week,label,status,saved_at,changes,origin,reason in db.execute(
                    "SELECT id,week,label,status,saved_at,changes,origin,preserve_reason "
                    "FROM manual_workspaces WHERE owner=? AND kind='saved_plan' ORDER BY saved_at DESC,rowid DESC",
                    (owner,))]


def save_named_plan(workspace,name,path=None, *, update_id=None):
    """Persist an explicit plan version, updating an identical version on repeat saves."""
    from .plan_versions import revision,origin,workspace_preserve_reason
    name=' '.join(str(name or '').split())
    if not name or len(name)>100:
        raise ValueError('Bitte einen Namen mit höchstens 100 Zeichen eingeben.')
    from .reference_metadata import fingerprint
    plan_key=fingerprint((_named_plan_key(workspace),name))
    target=Path(path or STORE); target.parent.mkdir(parents=True,exist_ok=True)
    saved_at=timestamp()
    with closing(sqlite3.connect(target)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS manual_workspaces '
                   '(id TEXT PRIMARY KEY, owner TEXT, week TEXT, label TEXT, status TEXT, snapshot BLOB)')
        columns={row[1] for row in db.execute('PRAGMA table_info(manual_workspaces)')}
        for column,kind in [('saved_at','TEXT'),('revision','TEXT'),('changes','INTEGER'),('origin','TEXT'),
                            ('preserve_reason','TEXT'),('kind','TEXT'),('plan_key','TEXT')]:
            if column not in columns: db.execute(f'ALTER TABLE manual_workspaces ADD COLUMN {column} {kind}')
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_manual_saved_plan_key "
                   "ON manual_workspaces(plan_key) WHERE kind='saved_plan' AND plan_key IS NOT NULL")
        existing=db.execute("SELECT id,snapshot FROM manual_workspaces WHERE kind='saved_plan' AND plan_key=?",
                            (plan_key,)).fetchone()
        if update_id:
            update=db.execute("SELECT id,snapshot FROM manual_workspaces WHERE kind='saved_plan' AND id=? AND owner=?",
                              (update_id,workspace.owner)).fetchone()
            if update and _named_plan_key(pickle.loads(update[1]))==_named_plan_key(workspace):
                existing=update
        if existing:
            plan=pickle.loads(existing[1])
            if not isinstance(plan,Workspace) or plan.owner!=workspace.owner or plan.id!=existing[0]:
                raise ValueError('Der gespeicherte Plan konnte nicht sicher aktualisiert werden.')
            plan.problem=deepcopy(workspace.problem); plan.original=deepcopy(workspace.original)
            plan.result=deepcopy(workspace.result); plan.history=deepcopy(workspace.history)
            plan.availability_requests=deepcopy(getattr(workspace,'availability_requests',[]))
            plan.released_at=workspace.released_at; plan.label=name
        else:
            plan=deepcopy(workspace); plan.id=uuid4().hex; plan.label=name
        version=revision(plan); reason=workspace_preserve_reason(plan) or 'Ausdrücklich gespeicherter Plan'
        source=origin(plan.original) if not plan.changes else 'manuelle Bearbeitung'
        db.execute('INSERT OR REPLACE INTO manual_workspaces '
                   '(id,owner,week,label,status,snapshot,saved_at,revision,changes,origin,preserve_reason,kind,plan_key) '
                   'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (plan.id,plan.owner,plan.problem['start'].isoformat(),plan.label,plan.status,
                    pickle.dumps(plan),saved_at,version,plan.changes,source,reason,'saved_plan',plan_key))
    plan.saved_revision=version; plan.saved_at=saved_at
    return plan


def open_workspace(state, owner, identifier, path=None):
    drafts = state.setdefault('manual_workspaces', {}).setdefault(owner, {})
    if identifier not in drafts:
        target = Path(path or STORE).resolve()
        with closing(sqlite3.connect(f'{target.as_uri()}?mode=ro', uri=True)) as db:
            row = db.execute('SELECT snapshot FROM manual_workspaces WHERE id=? AND owner=?',
                             (identifier, owner)).fetchone()
        if row is None:
            raise ValueError('Arbeitsversion im gewählten Szenario nicht gefunden.')
        workspace = pickle.loads(row[0])
        if not isinstance(workspace, Workspace) or workspace.owner != owner or workspace.id != identifier:
            raise ValueError('Ungültige lokale Arbeitsversion.')
        drafts[identifier] = workspace
    return drafts[identifier]
