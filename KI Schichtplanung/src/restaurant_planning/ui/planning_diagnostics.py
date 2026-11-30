"""Conservative necessary bounds for UI diagnostics; never generate or relax a plan."""
from datetime import datetime,timedelta
import streamlit as st
from restaurant_planning.optimization.eligibility import week_cap
from .theme import number


def blocking_input_issues(problem):
    policy=problem['policy']
    if not policy.get('enforce_contract_minimum') or policy.get('strategy')!='c10_v1': return []
    issues=[]
    for identifier,e in problem['employees'].items():
        lower=float(e.attributes.get('flex_untergrenze_stunden',0))*60
        credit=problem['context'].leave_credits.get(identifier,0)
        available=0; blocked=[]
        for offset in range(7):
            day=problem['start'].date()+timedelta(days=offset)
            minor=e.minor(day)
            absent=any(r['status']=='Genehmigt' and r['von'][:10]<=day.isoformat()<=r['bis'][:10]
                       for r in e.details.get('Abwesenheiten',[]))
            weekend=day.weekday()>=5 and e.attributes.get('wochenendverfuegbar_grundsaetzlich')!='Ja'
            youth=minor and (not policy['include_minors'] or identifier not in policy['confirmed_youth_eligibility'])
            if absent or weekend or youth:
                blocked.append(day.strftime('%d.%m.'))
            else:
                available+=policy['minor_daily_minutes' if minor else 'adult_daily_minutes']
        # Deliberately optimistic: ignore partial availability, qualifications, rest,
        # reserve occupation and shift geometry. Real achievable hours cannot exceed this bound.
        upper=min(week_cap(e,policy,problem['start'].date()),available+credit)
        if lower>upper:
            issues.append(dict(Personal=identifier,Name=e.attributes['vorname']+' '+e.attributes['nachname'],
                **{'Verbindliche Untergrenze (h)':lower/60,'Höchstens anrechenbar (h)':upper/60,
                   'Zeitgutschrift (h)':credit/60,'Gesperrte Tage':', '.join(blocked)}))
    return issues


def issue_text(issues):
    return 'Verbindliche Wochenuntergrenzen sind mit den vorhandenen Abwesenheiten, Wochenendfreigaben und Stundenlimits nicht erreichbar: '+ '; '.join(
        f"{r['Name']} ({r['Personal']}): mindestens {number(r['Verbindliche Untergrenze (h)'],2,' h')}, selbst optimistisch höchstens {number(r['Höchstens anrechenbar (h)'],2,' h')} inklusive Gutschrift" for r in issues)


def show_failure(problem,result):
    issues=blocking_input_issues(problem)
    st.error('Kein regelkonformer Schichtplan verfügbar. Es wurde kein gültiges Planungsergebnis erzeugt.')
    if issues:
        st.warning(issue_text(issues))
        st.caption('Dieser Widerspruch ist unabhängig vom Suchzeitlimit nachweisbar. Die obere Schranke ignoriert weitere Einschränkungen und ist daher großzügiger als ein tatsächlich einplanbarer Dienstplan. Keine Regel wird gelockert.')
    else:
        st.info('Die Suche hat keinen unabhängig gültigen Plan geliefert. Dies beweist keine generelle Unlösbarkeit. Ohne vollständige Laufdiagnose lässt sich ein Zeitlimit nicht von einem erfolglosen eingeschränkten Suchlauf unterscheiden.')
    diagnostics=result.get('start_diagnostics',[])
    with st.expander('Technischer Nachweis des fehlgeschlagenen Laufs'):
        st.json({'status':result.get('status'),'restricted_candidate_search':result.get('restricted_candidate_search'),
                 'start_diagnostics':diagnostics,'input_issues':issues})
        st.caption('Ein INFEASIBLE in einem eingeschränkten Kandidatenpool gilt nur für dieses Teilmodell. UNKNOWN ist kein Unlösbarkeitsbeweis und belegt ohne weitere Angaben auch nicht eindeutig ein Zeitlimit.')
