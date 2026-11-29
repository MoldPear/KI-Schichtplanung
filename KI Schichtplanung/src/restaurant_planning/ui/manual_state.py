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


class Workspace:
    def __init__(self, owner, cached):
        self.id = uuid4().hex
        self.owner = owner
        self.signature, self.problem, self.original, _ = cached
        self.result = deepcopy(self.original)
        self.label = 'Manuelle Arbeitsversion'
        self.history = []
        self.released_at = None

    @property
    def changes(self):
        return len(self.history)

    @property
    def released(self):
        return self.released_at is not None

    @property
    def status(self):
        return 'Freigegeben im Prototyp' if self.released else 'Entwurf'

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
    target = Path(path or STORE)
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(target)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS manual_workspaces '
                   '(id TEXT PRIMARY KEY, owner TEXT, week TEXT, label TEXT, status TEXT, snapshot BLOB)')
        db.execute('INSERT OR REPLACE INTO manual_workspaces VALUES (?, ?, ?, ?, ?, ?)',
                   (workspace.id, workspace.owner, workspace.problem['start'].isoformat(),
                    workspace.label, workspace.status, pickle.dumps(workspace)))


def selectable_workspaces(state, owner, path=None):
    drafts = state.get('manual_workspaces', {}).get(owner, {})
    saved = {}
    target = Path(path or STORE)
    if target.is_file():
        with closing(sqlite3.connect(f'{target.resolve().as_uri()}?mode=ro', uri=True)) as db:
            for identifier, week, label, status in db.execute(
                    'SELECT id, week, label, status FROM manual_workspaces WHERE owner=? ORDER BY rowid', (owner,)):
                saved[identifier] = dict(week=week, label=label, status=status)
    return drafts, saved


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
