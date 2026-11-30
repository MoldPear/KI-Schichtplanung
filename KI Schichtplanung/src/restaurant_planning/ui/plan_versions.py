"""Human-readable version provenance and exact local save state."""
from .reference_metadata import fingerprint
from .scenario_overview import SCENARIO_LABELS as SCENARIOS


def revision(workspace):
    return fingerprint(dict(history=workspace.history,label=workspace.label,released_at=workspace.released_at,
                            requests=getattr(workspace,'availability_requests',[])))


def origin(result):
    return ('Gespeicherter Wochenplan' if result.get('saved_demo_used') else
            'Schnell-Demo' if result.get('reference_plan_used') else 'Automatische Wochenplanung')


def default_plan_name(owner,week):
    short={'original173':'Original173','c10_173':'C10-173','demo199':'Demo199'}.get(owner,'Schichtplan')
    return f"Schichtplan {short} – {week:%d.%m.%Y}"


def verify_plan_inputs(signature,problem,owner):
    """Reject a saved or active plan after its scenario/data inputs have changed."""
    if not problem.get('scenario_id') or not isinstance(signature,(tuple,list)) or len(signature)<2:
        return
    from .planning import input_revision
    revision_now=input_revision(problem.get('personnel_basis',{}).get('database'))
    if signature[-1]!=revision_now:
        raise ValueError('Die Daten oder Modelle haben sich seit diesem Plan geändert. Bitte den Plan neu laden.')
    from restaurant_planning.optimization.scenarios import scenario_revision
    if signature[-2]!=scenario_revision(owner):
        raise ValueError('Die Szenario-Eingaben haben sich seit diesem Plan geändert. Bitte den Plan neu laden.')


def workspace_preserve_reason(workspace):
    if workspace.changes:
        return 'Manuelle Änderungen'
    if workspace.released:
        return 'Freigabe dokumentiert'
    if getattr(workspace,'availability_requests',[]):
        return 'Verfügbarkeitsanfrage dokumentiert'
    if workspace.result.get('assignments')!=workspace.original.get('assignments'):
        return 'Abweichender Arbeitsstand'
    if workspace.label not in ('Manuelle Arbeitsversion','Gespeicherter Wochenplan'):
        return 'Individuelle Bezeichnung'
    return ''


def matches_current_base(workspace,cached):
    return bool(cached and workspace.signature==cached[0]
                and workspace.original.get('assignments')==cached[2].get('assignments'))


def workspace_version_ids(drafts,saved,cached=None,*,exclude_current=False):
    identifiers=[]
    for identifier in dict.fromkeys([*drafts,*saved]):
        workspace=drafts.get(identifier)
        metadata=saved.get(identifier)
        if metadata and metadata.get('kind')=='saved_plan':
            continue
        if not meaningful(workspace,metadata):
            continue
        if cached is not None:
            week=cached[1]['start'].date()
            if workspace is not None:
                if workspace.owner!=cached[1].get('scenario_id',workspace.owner) or workspace.problem['start'].date()!=week:
                    continue
            elif metadata is not None and metadata.get('week'):
                from datetime import date
                if date.fromisoformat(metadata['week'])!=week:
                    continue
        if exclude_current and workspace is not None and matches_current_base(workspace,cached):
            continue
        identifiers.append(identifier)
    return identifiers


def current_description(problem,result):
    status='geprüfter Referenzplan' if result.get('reference_plan_used') else 'gespeicherter Plan' if result.get('saved_demo_used') else 'aktuell berechnet'
    return f"Aktueller Wochenplan · Woche ab {problem['start']:%d.%m.%Y} · 0 Änderungen · {status}"


def meaningful(workspace,saved=None):
    if workspace is not None:
        return bool(workspace_preserve_reason(workspace))
    if saved is None:
        return False
    reason=saved.get('preserve_reason')
    if reason is not None:
        return bool(reason)
    changes=saved.get('changes')
    return changes is None or changes>0 or saved.get('status') not in ('Entwurf','')


def workspace_description(workspace,saved=None):
    saved=dict(saved or {})
    if getattr(workspace,'saved_revision',None) and (not saved.get('saved_at') or workspace.saved_at>saved['saved_at']):
        saved.update(revision=workspace.saved_revision,saved_at=workspace.saved_at)
    if saved:
        same=saved.get('revision')==revision(workspace)
        status='lokal gespeichert' if same else 'Änderungen nicht gespeichert' if saved.get('revision') else 'Speicherstand ungeprüft'
    else:
        status='nicht gespeichert'
    return f"{workspace.label} · Woche {workspace.problem['start']:%d.%m.%Y} · {workspace.changes} Änderungen · {status}"


def stored_description(owner,item):
    from datetime import datetime
    name=item.get('label') or 'Manuelle Arbeitsversion'
    count=f"{item['changes']} Änderungen" if item.get('changes') is not None else 'Änderungszahl ungeprüft'
    return f"{name} · Woche {datetime.fromisoformat(item['week']):%d.%m.%Y} · {count} · lokal gespeichert"


def save_visible_plan(state,cached,result):
    """Use existing local workspace storage; save exactly the displayed version."""
    from .manual_state import for_plan,save_workspace,personnel_errors
    from .gap_overview import checked_gaps
    problem=cached[1]
    owner=problem.get('scenario_id',state.get('active_scenario','original173'))
    if personnel_errors(problem,result['assignments']):
        raise ValueError('Der Plan verletzt Personalregeln und kann nicht gespeichert werden.')
    checked_gaps(problem,result)
    if result.get('manual_status'):
        workspace=for_plan(state,owner,cached)
        if not workspace or workspace.result['assignments']!=result['assignments']:
            raise ValueError('Die angezeigte Arbeitsversion ist nicht mehr aktuell. Bitte erneut öffnen.')
    else:
        return None
    if save_workspace(workspace) is False:
        return None
    return workspace


def save_named_visible_plan(state,cached,result,name):
    """Save the exact displayed result as a named, persistent plan version."""
    from copy import deepcopy
    from .manual_state import Workspace,for_plan,personnel_errors,save_named_plan
    from .gap_overview import checked_gaps
    problem=cached[1]
    owner=problem.get('scenario_id',state.get('active_scenario','original173'))
    verify_plan_inputs(cached[0],problem,owner)
    if personnel_errors(problem,result['assignments']):
        raise ValueError('Der Plan verletzt Personalregeln und kann nicht gespeichert werden.')
    checked_gaps(problem,result)
    existing=for_plan(state,owner,cached)
    if result.get('manual_status'):
        if not existing or existing.result['assignments']!=result['assignments']:
            raise ValueError('Die angezeigte Arbeitsversion ist nicht mehr aktuell. Bitte erneut öffnen.')
        workspace=deepcopy(existing)
    else:
        workspace=Workspace(owner,cached)
    workspace.result=deepcopy(result)
    return save_named_plan(workspace,name)
