"""Independent export audit and explicit payroll ledger for synthetic agreements."""
from reconcile_contracts import *
from verify_full_test import table
from restaurant_planning.optimization.problem import load_employees
def main():
 with (OUT/'final.pkl').open('rb') as f:p,old,existing,extras,result=pickle.load(f)
 saved=json.loads((OUT/'full_plan.json').read_text(encoding='utf8'))
 selected=read_assignments(saved)
 original=load_employees(DB,as_of=p['start'].date())
 changes=json.loads((OUT/'changes.json').read_text(encoding='utf8'))
 changed_availability={r['employee'] for r in changes if r['field']=='Verfügbarkeit'}
 for k,e in original.items():
  attributes=copy.deepcopy(e.attributes)
  if e.minor(p['start'].date()):attributes['flex_untergrenze_stunden']=0
  assert p['employees'][k].attributes==attributes
  details=copy.deepcopy(e.details)
  if k in changed_availability:details['Verfügbarkeit']=p['employees'][k].details['Verfügbarkeit']
  assert p['employees'][k].details==details
 assert p['policy']['enforce_contract_minimum'] and not p['policy']['include_minors']
 assert not any(a.employee in original and original[a.employee].minor(p['start'].date()) for a in selected)
 issues=errors(p,selected,check_contract=True);mismatch=verify_rows(p,selected,saved['coverage'])
 rows=coverage(p,selected)
 gaps=dict(staff_hours=sum(r['shortage']*.25 for r in rows),minimum_hours=sum(r['minimum_shortage']*.25 for r in rows),cash_hours=sum(max(0,s.roles['KASSE']-r['role_KASSE'])*.25 for s,r in zip(p['slots'],rows)),kitchen_hours=sum(max(0,s.roles['KUECHE']-r['role_KUECHE'])*.25 for s,r in zip(p['slots'],rows)))
 assert not issues and not mismatch and not any(gaps.values())
 assert len(rows)==2184 and sum(s.demand*.25 for s in p['slots'])==4214
 for s in p['slots']:
  active=[a for a in selected if a.shift.branch==s.branch and any(lo<=s.start and hi>=s.end for lo,hi in a.shift.work)]
  assert len(active)>=max(s.demand,s.minimum)
  assert all(sum(a.role==r for a in active)>=n for r,n in s.roles.items())
 used=used_minutes(p,selected);ledger=[];newids=set(p['employees'])-set(original)
 for k,e in sorted(p['employees'].items()):
  work=sum(sum(n for d,n in footprint(a).items() if p['start'].date()<=d<p['end'].date()) for a in selected if a.employee==k)
  prior=sum(sum(n for d,n in footprint(a).items() if d<p['start'].date()) for a in selected if a.employee==k)
  credit=p['context'].leave_credits.get(k,0)
  guarantee=original[k].target if k in original else e.target
  lower=round(float(e.attributes.get('flex_untergrenze_stunden',0))*60)
  assert used[k]>=lower
  topup=max(0,guarantee-used[k]);paid=used[k]+topup
  assert paid>=guarantee
  ledger.append(dict(employee=k,synthetic_new=k in newids,branch=e.home,work_hours=work/60,prior_week_hours=prior/60,
   reserve_only_hours=(used[k]-work-credit)/60,time_credit_hours=credit/60,hard_work_account_minimum_hours=lower/60,
   accounted_work_hours=used[k]/60,original_lower_hours=original[k].attributes['flex_untergrenze_stunden'] if k in original else lower/60,
   paid_release=bool(k in original and original[k].minor(p['start'].date())),guaranteed_paid_hours=guarantee/60,
   pay_only_topup_hours_equivalent=topup/60,paid_hours_equivalent=paid/60,base_pay_current_week_eur=round(paid*e.wage_cents/6000,2)))
 dump('contract_payroll_ledger.json',ledger)
 report=dict(status='PASS_EXPLICIT_SYNTHETIC_AGREEMENTS',actual_contract_interpretation_verified=False,
  original_personnel_count=173,scenario_personnel_count=len(p['employees']),additional_people=len(newids),additional_people_by_branch=dict(Counter(p['employees'][k].home for k in newids)),
  all_required_quarters=len(rows),demand_hours=4214,coverage=1.0,gaps=gaps,personnel_errors=issues,coverage_mismatches=mismatch,
  hard_work_minimum_violations=0,pay_guarantee_violations=0,paid_release_agreements=28,voluntary_availability_changes=len(changed_availability),
  extra_current_week_hours=sum(r['work_hours'] for r in ledger if r['synthetic_new']),extra_prior_week_hours=sum(r['prior_week_hours'] for r in ledger if r['synthetic_new']),
  current_week_work_hours=sum(r['work_hours'] for r in ledger),pay_only_topup_hours_equivalent=sum(r['pay_only_topup_hours_equivalent'] for r in ledger),
  base_pay_current_week_eur=round(sum(r['base_pay_current_week_eur'] for r in ledger),2),shift_base_cost_export_eur=saved['metrics']['wage_cost_eur'],
  global_hiring_minimality_proven=False,originals_untouched=True,
  limitations=['Original contract text and averaging period unavailable; this is an explicit synthetic one-week agreement scenario.','Existing dated credits retained as declared synthetic inputs, without new unsubstantiated credits.','No youth school-credit assumptions or youth deployments.','Original adjacent-week context remains incomplete; synthetic extra people have no other work beyond exported shifts.','Base wages only, excluding employer contributions and premiums.'])
 previous=json.loads((BASE/'independent_validation.json').read_text(encoding='utf8'))
 unchanged={name:hashlib.sha256(Path(name).read_bytes()).hexdigest()==value for name,value in previous['source_sha256'].items()}
 assert all(unchanged.values())
 report['source_hashes_unchanged']=unchanged
 dump('independent_validation.json',report)
 saved['validation']=report;saved['contract_payroll_ledger']=ledger;saved['status']='COMPLETE_UNDER_EXPLICIT_SYNTHETIC_AGREEMENTS'
 saved['metrics']['legacy_planned_vs_target_shortfall_hours']=saved['metrics'].pop('contract_shortfall_hours',saved['metrics'].get('legacy_planned_vs_target_shortfall_hours',0))
 saved['metrics']['unmet_binding_work_minimum_hours']=0
 saved['metrics']['unmet_guaranteed_pay_hours']=0
 saved['metric_notes']='Legacy planned-vs-target deviation ignores reserve, dated credit and pay-only guarantees. Work obligation and paid guarantee are validated separately in the ledger. Shift staff hours include full incoming duties; validation.current_week_work_hours excludes prior-week portions.'
 dump('full_plan.json',saved)
 # Keep fresh search inputs separate from every solved assignment/reference.
 fresh=copy.deepcopy(p);fresh['assignments']=[];fresh['context'].previous_keys=set()
 with (OUT/'search_inputs.pkl').open('wb') as f:pickle.dump(fresh,f)
 weekly=week_rows(p,result)
 doc='<!doctype html><html lang="de"><meta charset="utf-8"><title>Konsistentes C10-Testszenario</title><style>body{font:15px system-ui;margin:32px;color:#17373b}table{border-collapse:collapse;width:100%;font-size:12px;margin:20px 0}th,td{border:1px solid #ccd8db;padding:6px;vertical-align:top;text-align:left}th{background:#165c62;color:white}tr:nth-child(even){background:#f2f7f7}.ok{background:#dcf1e4;padding:20px}.note{background:#fff0d2;padding:20px}</style><h1>Konsistentes synthetisches C10-Testszenario</h1><p>23.–29.11.2026 · 4.214 unveränderte Bedarfsstunden</p>'
 doc+=f'<p class="ok">Unabhängiger Export-Audit bestanden: 100 % Gesamtdeckung, 0 Kassen-, Küchen- und Mindestbesetzungslücken, 0 harte Arbeitszeit-Untergrenzenverletzungen, 0 Vergütungsgarantieverletzungen und 0 C10-Schutzregelverstöße. 173 bestehende IDs + {len(newids)} Zusatzkräfte; keine bewiesene globale Minimalität.</p>'
 doc+='<p class="note">Gültig ausschließlich unter den ausdrücklich synthetischen Vereinbarungen: 28 Minderjährige bleiben ausgeschlossen und werden für diese Woche bezahlt freigestellt; ihre Arbeitsverpflichtung ist suspendiert, ihre ursprüngliche Zielstunden-Vergütung garantiert. Erwachsenen-Untergrenzen sind harte Bedingungen. Freiwillige Verfügbarkeiten werden nur in der separaten Szenariokopie erweitert. Originalverträge sind nicht ausgelegt oder tatsächlich geändert worden. Ohne diese Vereinbarungen bleibt der dokumentierte Widerspruch bestehen.</p>'
 doc+='<h2>Bezahlung, Arbeit und Gutschrift</h2><p>Vergütung ohne Arbeit ist keine Arbeitszeitgutschrift und deckt keine Nachfrage. Pay-only-Zuschläge sichern die definierte Vergütungsgarantie; sie erfüllen keine Arbeitszeituntergrenze und werden nicht in Arbeitszeitbudgets geschrieben. Vorhandene datierte Gutschriften bleiben eigenständige synthetische Eingaben, keine unabhängig belegten Rechtsansprüche. Allgemeine Schulzeiten werden nicht automatisch als Berufsschulzeit gutgeschrieben. <a href="https://www.gesetze-im-internet.de/bgb/__615.html">§615 BGB</a>, <a href="https://www.gesetze-im-internet.de/tzbfg/__12.html">§12 TzBfG</a>, <a href="https://www.gesetze-im-internet.de/jarbschg/__9.html">§9 JArbSchG</a>.</p>'
 doc+='<h2>Prüfergebnis</h2>'+table([dict(Kennzahl=k,Wert=v) for k,v in report.items() if not isinstance(v,(dict,list))])
 captest=json.loads((OUT/'173_capacity_test.json').read_text())
 doc+='<h2>173-Personen-Test</h2>'+table(captest['branches'])+'<p>Bei unverändert gehaltener, nicht aktivierter Reserve liegt die Stundenobergrenze in F01 selbst bei idealer Verfügbarkeit 1,75 Stunden unter dem Bedarf. Das ist eine notwendige Untergrenze, keine ausreichende Personalzahl und kein genereller Unmöglichkeitsbeweis für 173 Personen mit anderen Reserve-/Mobilitäts-/Randdienstvereinbarungen.</p>'
 doc+='<h3>Stundenrelaxation bei vollständiger Reserveaktivierung</h3>'+table(captest['reserve_activation_relaxation'])+'<p>Allein aus diesen Stundensummen wird 100 % nicht widerlegt. Ein entsprechender vollständiger Plan ist damit nicht nachgewiesen. Zusätzlich bleiben die ursprünglichen Montag-Randfenster von 1 bzw. 2 Stunden ohne neue Eingangsdienste bei einer Mindestschichtdauer von 3 Stunden unbesetzbar.</p>'
 doc+='<p>Jugendausschluss: include_minors=false und keine bestätigte Jugendfreigabe. Das ist ein konservativer Modellausschluss und kein pauschales gesetzliches Beschäftigungsverbot sämtlicher 28 Jugendlicher. Angaben zu Schulpflicht, Nachweisen und zulässiger Beschäftigungsform fehlen; diese Voraussetzungen werden nicht durch Annahmen ersetzt.</p>'
 doc+='<h2>Dokumentierte Szenarioänderungen</h2>'+table([dict(Person=r['employee'],Feld=r['field'],Grund=r['reason']) for r in changes])
 doc+='<h2>Arbeitszeit- und Vergütungsnachweis aller Personen</h2>'+table(ledger)
 doc+='<h2>Wochenplan</h2>'+table(weekly)+'<h2>Einzelschichten</h2>'+table(saved['plan'])+'<h2>Alle erforderlichen Viertelstunden</h2>'+table(saved['coverage'])
 doc+='<h2>Grenzen der Aussage</h2><p>'+html.escape(' '.join(report['limitations']))+'</p></html>'
 (OUT/'Konsistenter_Wochenplan.html').write_text(doc,encoding='utf8')
 log(json.dumps(report,indent=2))
if __name__=='__main__':main()
