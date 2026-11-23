"""Separate-process validation of the exported plan, not solver variables."""
from build_full_test import *

def table(rows):
 if not rows:return '<p>Keine Einträge</p>'
 fields=list(rows[0]);return '<table><thead><tr>'+''.join('<th>'+html.escape(str(f))+'</th>' for f in fields)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(str(row.get(f,''))).replace('\n','<br>')+'</td>' for f in fields)+'</tr>' for row in rows)+'</tbody></table>'
def main():
 with (OUT/'final.pkl').open('rb') as f:p,old,expanded,additions,result=pickle.load(f)
 saved=json.loads((OUT/'full_plan.json').read_text(encoding='utf8'))
 exported=read_assignments({'plan':saved['plan']})
 # Re-read current source employees independently. Detect any mutation of the 173 records.
 from restaurant_planning.optimization.problem import load_employees
 original=load_employees(DB,as_of=p['start'].date())
 assert len(original)==173
 assert all(p['employees'][k]==v for k,v in original.items())
 issues=errors(p,exported,check_contract=True)
 # Explicitly include unscheduled employees: the legacy audit only iterates
 # grouped duties when a nonempty plan is passed, so cannot certify all minima.
 from restaurant_planning.optimization.c10_rules import footprint
 used=Counter(p['context'].leave_credits)
 for a in {a.key:a for a in exported+p['context'].locked+p['context'].reserve}.values():
  used[a.employee]+=sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date())
 contract_gaps=[dict(employee=k,minimum_hours=float(e.attributes.get('flex_untergrenze_stunden',0)),credited_hours=used[k]/60,missing_hours=(float(e.attributes.get('flex_untergrenze_stunden',0))*60-used[k])/60)
  for k,e in p['employees'].items() if used[k]<round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)]
 write('binding_contract_gaps.json',contract_gaps)
 strictreports=json.loads((OUT/'strict_contract_checks.json').read_text(encoding='utf8'))
 strictresult=json.loads((OUT/'strict_contract_result.json').read_text(encoding='utf8'))
 strictresult['errors']=sorted({issue for row in strictreports for issue in row['audit_errors']})
 strictresult['remaining_individual_minimum_violations']=len(strictresult['errors'])
 strictresult['audit_correction']='Explicit per-employee aggregation includes unscheduled people. Legacy grouped audit alone omits them in a nonempty global roster.'
 write('strict_contract_result.json',strictresult)
 contradictions=[]
 for k,e in original.items():
  lower=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
  if e.minor(p['start'].date()) and (not p['policy']['include_minors'] or k not in p['policy']['confirmed_youth_eligibility']) and used[k]<lower:
   contradictions.append(dict(employee=k,minimum_minutes=lower,credited_minutes=used[k],reason='youth_unconfirmed / include_minors=false; all new shifts excluded independent of geometry'))
 proof=cp_model.CpModel()
 for r in contradictions:
  work=proof.NewIntVar(0,0,'work_'+r['employee']);proof.Add(work+r['credited_minutes']>=r['minimum_minutes'])
 solver=cp_model.CpSolver();status=solver.Solve(proof)
 write('strict_contradiction_proof.json',dict(status=solver.StatusName(status),seconds=solver.WallTime(),contradictions=contradictions,
  scope='Strict enforcement of stored flex lower bounds together with unchanged C10 youth exclusions. Not a legal interpretation of guaranteed pay or leave credits. No added employee can satisfy another employee minimum.'))
 mismatch=verify_rows(p,exported,saved['coverage'])
 cov=coverage(p,exported)
 gaps=dict(person_hours=sum(r['shortage']*.25 for r in cov),minimum_hours=sum(r['minimum_shortage']*.25 for r in cov),
  cash_hours=sum(max(0,s.roles['KASSE']-r['role_KASSE'])*.25 for s,r in zip(p['slots'],cov)),
  kitchen_hours=sum(max(0,s.roles['KUECHE']-r['role_KUECHE'])*.25 for s,r in zip(p['slots'],cov)))
 assert not issues and not mismatch and all(n==0 for n in gaps.values())
 assert len(cov)==2184 and sum(s.demand*.25 for s in p['slots'])==4214
 assert len({a.key for a in exported})==len(exported)
 # Independent elementary sweep over exported paid work intervals for every quarter.
 for s in p['slots']:
  active=[a for a in exported if a.shift.branch==s.branch and any(lo<=s.start and hi>=s.end for lo,hi in a.shift.work)]
  assert len(active)>=max(s.demand,s.minimum)
  assert all(sum(a.role==r for a in active)>=n for r,n in s.roles.items())
 sourcefiles=[DB,ROOT/'config/planning.json',HERE/'context_23.json',HERE/'result_23.json']
 hashes={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in sourcefiles}
 report=dict(validation='PASS_OPERATIONAL_COVERAGE_ONLY',full_user_success=not contract_gaps,strict_contract_minimum_violations=len(contract_gaps),strict_contract_shortfall_hours=sum(r['missing_hours'] for r in contract_gaps),validation_target='JSON export reimported in separate process',employees_original_unchanged=173,
  new_employees=len(p['employees'])-173,required_quarters=len(cov),required_hours=4214,
  gaps=gaps,personnel_errors=issues,coverage_mismatches=mismatch,independent_quarter_sweep='PASS',
  original_boundary_complete=p['personnel_basis']['boundary_complete'],synthetic_boundary_assumption='No work beyond exported incoming duties and current-week shifts. Previous-week incoming duty separately guaranteed and paid; >=35h replacement rest available in previous week. Remaining adjacent weeks free.',source_sha256=hashes)
 write('independent_validation.json',report)
 baseline=json.loads((OUT/'expanded_candidates.json').read_text(encoding='utf8'))
 comparison=dict(reference=baseline['baseline_metrics'],expanded_existing=baseline['expanded_metrics'],full=saved['metrics'],
  original_headcount=173,total_headcount=len(p['employees']),additional_headcount=len(p['employees'])-173,
  additional_synthetic_hours=sum(a.shift.minutes for a in additions)/60,
  additional_existing_hours=(sum(a.shift.minutes for a in expanded)-sum(a.shift.minutes for a in old))/60,
  additional_synthetic_current_week_hours=sum(sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date()) for a in additions)/60,
  additional_synthetic_prior_week_hours=sum(sum(n for d,n in footprint(a).items() if d<p['start'].date()) for a in additions)/60,
  additional_synthetic_base_wage_eur=round(sum(a.shift.minutes*p['employees'][a.employee].wage_cents/6000 for a in additions),2),
  cost_scope='Gross base shift wages only; no employer contributions or shift premiums; synthetic rate 17 EUR/hour',
  hiring_optimality='No global optimality proof. Original roster fixed during additive improvement; residual shifts optimized before headcount packing.')
 write('comparison.json',comparison)
 current=sum(sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date()) for a in exported)/60
 comparison['full']['current_week_staff_hours']=current
 comparison['full']['current_week_surplus_hours']=current-4214
 comparison['full']['current_week_base_wage_eur']=round(comparison['full']['wage_cost_eur']-comparison['additional_synthetic_prior_week_hours']*17,2)
 write('comparison.json',comparison)
 saved.update(status='COMPLETE_COVERAGE_CONTRACT_REQUIREMENTS_UNRESOLVED',validation=report,
  strict_contract_gaps=contract_gaps,metrics=comparison['full'],metric_scope='staff_hours and wage_cost_eur include full incoming shifts, including 6 prior-week hours; current_week_* fields exclude them')
 write('full_plan.json',saved)
 distribution=[]
 for label,assignments in [('Referenz',old),('Erweiterte Kandidaten',expanded),('Vollbesetztes Testszenario',exported)]:
  for b in ['F01','F02','F03','F04']:
   items=[a for a in assignments if a.shift.branch==b]
   distribution.append(dict(Szenario=label,Filiale=b,Personen=len({a.employee for a in items}),Schichten=len(items),Nettostunden=sum(a.shift.minutes for a in items)/60,
    Kassenstunden=sum(a.shift.minutes for a in items if a.role=='KASSE')/60,Kuechenstunden=sum(a.shift.minutes for a in items if a.role=='KUECHE')/60))
 write('shift_distribution.json',distribution)
 weekly=week_rows(p,result)
 document='<!doctype html><html lang="de"><meta charset="utf-8"><title>C10 – vollständiges synthetisches Testszenario</title><style>body{font:15px system-ui;margin:32px;color:#152d36}h1{font-size:26px}table{border-collapse:collapse;margin:20px 0;width:100%;font-size:12px}td,th{padding:7px;border:1px solid #c8d4d7;text-align:left;vertical-align:top}th{background:#165c62;color:white;position:sticky;top:0}tr:nth-child(even){background:#f1f6f6} .ok{padding:20px;background:#dcf1e4}a{color:#005b65}@media print{th{position:static}table{font-size:9px}}</style><h1>C10 – vollständiges synthetisches Testszenario</h1><p>23.–29.11.2026 · Vier Filialen · Zeiten Europe/Berlin</p>'
 document+='<p class="ok"><b>Unabhängig geprüft: 100 % Personalabdeckung; 0 Kassen-, Küchen- und Mindestbesetzungslücken; 0 Verstöße gegen die im bisherigen C10-Profil erzwungenen Schutzregeln.</b></p>'
 document+=f'<p style="background:#ffe7ce;padding:20px"><b>Gesamtes Erfolgskriterium nicht erfüllt:</b> {len(contract_gaps)} hinterlegte individuelle Stundenuntergrenzen werden unterschritten (zusammen {sum(r["missing_hours"] for r in contract_gaps):g} Stunden nach Reserve/Gutschriften). Das bestehende Profil erzwingt sie nicht. Ihre strikte Erzwingung kollidiert bei ausgeschlossenen Minderjährigen mit unveränderten Schutzregeln. Dieser Export bescheinigt daher keine vollständige Vertragserfüllung.</p>'
 document+=f'<p>173 unveränderte Bestandsmitarbeitende + {comparison["additional_headcount"]} synthetische Ergänzungskräfte mit {comparison["additional_synthetic_hours"]:g} Nettostunden. Neue IDs beginnen mit SYN_. Die zusätzlichen Testkräfte sind erwachsen, freiwillig nachts und am Wochenende verfügbar, in Kasse und Küche auf Niveau 3 qualifiziert und ausschließlich ihrer Stammfiliale zugeordnet. Vereinbarte Wochenstunden entsprechen ihrem Plan; Obergrenze 48 h. Stundenlohnannahme: 17 EUR brutto.</p>'
 document+='<p>Keine globale Minimalität nachgewiesen. Bestehender Wochenplan bleibt als Ausgangsgerüst erhalten. Stundenbedarf und sämtliche Schutzregeln bleiben unverändert. Für bestehendes Personal ist der Nachbarwochenkontext weiterhin unvollständig; das Ergebnis ist ein Testszenario und keine betriebliche oder rechtliche Freigabe. Für Zusatzkräfte werden außer den exportierten Randdiensten arbeitsfreie angrenzende Wochen und keine andere Beschäftigung angenommen. Die Vorabenddienste sind gesondert vereinbart und vergütet; der freie 35-Stunden-Ersatzruheblock liegt in der Vorwoche vor diesen Diensten.</p>'
 document+=f'<p>Zusatzkräfte: {comparison["additional_synthetic_current_week_hours"]:g} Stunden in der Planwoche und {comparison["additional_synthetic_prior_week_hours"]:g} Stunden am Vorabend. Gesamte Planwoche: {current:g} bezahlte Nettostunden, davon 4.214 bedarfswirksam und {current-4214:g} Überdeckung. Die Überdeckung kompensiert keine Lücken: jedes Viertelstundenfenster ist separat erfüllt. Grundlohnkosten aller exportierten Schichten: {saved["metrics"]["wage_cost_eur"]:.2f} EUR, davon 102 EUR Vorwochenanteil. Keine Arbeitgebernebenkosten oder Zuschläge eingerechnet.</p>'
 document+='<h2>Getestete Varianten und Grenzen</h2>'+table([dict(Variante='Erweiterter Kandidatenraum',Status='INFEASIBLE aus notwendiger Bedingung',Ergebnis='523.184 Kandidaten; 262 unmögliche Viertelstundenfenster; additive Verbesserung 397 → 395,5 h'),dict(Variante='Individuelle strikte Stundenuntergrenzen',Status='25 FEASIBLE / 27 UNKNOWN / 32 INFEASIBLE',Ergebnis='84 Einzelprüfungen; Untermenge aus vollen Stunden und bisherigen Schichten; keine globale Aussage aus UNKNOWN'),dict(Variante='Geometrieunabhängiger Widerspruch',Status=solver.StatusName(status),Ergebnis=f'{len(contradictions)} ausgeschlossene Minderjährige mit positiven Stundenuntergrenzen; unveränderte Schutzregeln verhindern jeden Einsatz'),dict(Variante='Synthetische Vollbesetzung',Status='Unabhängig geprüft',Ergebnis='0 Deckungslücken; 84 verbleibende individuelle Untergrenzen im exportierten Plan')])
 document+='<h2>Solverstatus der Ergänzungssuche</h2>'+table([dict(Phase=r['stage'],Filiale=r['branch'],Status=r['status'],Sekunden=round(r['seconds'],3),Schranke=r.get('bound'),Ergebnis=r.get('headcount',r.get('hours'))) for r in json.loads((OUT/'solver_stages.json').read_text(encoding='utf8'))])
 document+='<p>Validierungshinweis: Die zusätzliche Prüfung zählt individuelle Untergrenzen für alle 173 Personen ausdrücklich, einschließlich Personen ohne Schichten. Der bisherige gruppierte C10-Audit übersieht solche Untergrenzen bei vollständig unbeschäftigten Personen in einem ansonsten nichtleeren Plan. Produktiver Code wurde nicht verändert.</p>'
 document+='<h2>Vergleich und Schichtverteilung</h2>'+table(distribution)
 document+='<h2>Wochenplan – alle Mitarbeitenden</h2>'+table(weekly)
 document+='<h2>Einzelschichten mit Pausen und Kosten</h2>'+table(saved['plan'])
 document+='<h2>Viertelstundenprüfung – vollständiger Bedarfsnachweis</h2>'+table(saved['coverage'])
 document+='</html>'
 (OUT/'Wochenplan_100_Prozent.html').write_text(document,encoding='utf8')
 log(json.dumps(comparison,indent=2));log(json.dumps(report,indent=2))
if __name__=='__main__':main()
