"""Readable export and complete comparison of independently audited variants."""
import json,pickle,html,shutil,hashlib
from collections import Counter,defaultdict
from datetime import timedelta
from pathlib import Path
from validate_minimum_personnel import HERE,OUT
from restaurant_planning.optimization.c10_audit import errors,coverage
from restaurant_planning.optimization.c10_rules import footprint

def esc(x):return html.escape(str(x))
def dump(path,x):path.write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def main():
    reports=[]
    for file in OUT.glob('*/validation.json'):
        r=json.loads(file.read_text(encoding='utf8'));r['directory']=file.parent.name
        with (file.parent/'validated_output.pkl').open('rb') as f:rq,rr=pickle.load(f)
        r['additional_work_hours']=sum(sum(n for d,n in footprint(a).items() if rq['start'].date()<=d<rq['end'].date()) for a in rr['assignments'] if a.employee.startswith('SYN_'))/60
        reports.append(r)
    full=[r for r in reports if r['status']=='COMPLETE_VALIDATED']
    best=min(full,key=lambda r:(r['additional_people'],r['plan_base_wage_eur']))
    folder=OUT/best['directory']
    with (folder/'validated_output.pkl').open('rb') as f:q,result=pickle.load(f)
    assert not errors(q,result['assignments'],check_contract=True)
    assert all(not(r['shortage'] or r['role_shortage'] or r['minimum_shortage']) for r in coverage(q,result['assignments']))
    shutil.copyfile(folder/'plan.json',OUT/'Bester_Wochenplan.json')
    shutil.copyfile(folder/'validation.json',OUT/'Beste_Validierung.json')
    with (HERE/'contract_consistency_test/search_inputs.pkl').open('rb') as f:source=pickle.load(f)
    dump(OUT/'Personalpool_und_Auswahl.json',dict(week='2026-11-23/2026-11-29',employees={k:dict(selected=k in q['employees'],synthetic=k.startswith('SYN_'),attributes=e.attributes,details=e.details) for k,e in source['employees'].items()},policy=source['policy'],leave_credit_minutes=source['context'].leave_credits,held_reserve=[dict(employee=a.employee,start=a.shift.start,end=a.shift.end,breaks=a.shift.breaks,role=a.role) for a in source['context'].reserve]))
    dump(OUT/'comparison.json',reports)
    stats=defaultdict(lambda:dict(people=set(),extra=set(),hours=0,cost=0))
    for a in result['assignments']:
        s=stats[a.shift.branch];s['people'].add(a.employee)
        if a.employee.startswith('SYN_'):s['extra'].add(a.employee)
        hours=sum(n for d,n in footprint(a).items() if q['start'].date()<=d<q['end'].date())/60
        s['hours']+=hours;s['cost']+=hours*q['employees'][a.employee].wage_cents/100
    extra_hours=sum(sum(n for d,n in footprint(a).items() if q['start'].date()<=d<q['end'].date()) for a in result['assignments'] if a.employee.startswith('SYN_'))/60
    dump(OUT/'best_summary.json',best|dict(additional_work_hours=extra_hours,branches={k:dict(s,people=len(s['people']),extra=len(s['extra']),cost=round(s['cost'],2)) for k,s in stats.items()},input_sha256=hashlib.sha256((HERE/'contract_consistency_test/search_inputs.pkl').read_bytes()).hexdigest()))
    style='body{font:15px system-ui;margin:32px;color:#182533}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{border:1px solid #ccd5dd;padding:7px;text-align:left}th{background:#eaf1f7;position:sticky;top:0}.synthetic{background:#fff4d9}h1,h2{color:#17466b}.note{background:#edf5ee;padding:16px}small{color:#425568}@media print{body{margin:10px;font-size:9px}th{position:static}}'
    out=[f'<!doctype html><html lang="de"><meta charset="utf-8"><title>C10 Personalminimierung</title><style>{style}</style><h1>C10 Personalminimierung · 23.–29.11.2026</h1>',
         f'<p class="note"><b>Beste gefundene, unabhängig geprüfte Lösung: 173 + {best["additional_people"]} = {best["total_people"]} Personen.</b><br>100 % Abdeckung von 4.214 Bedarfsstunden; sämtliche Personal-, Kassen-, Küchen- und Mindestbesetzungslücken 0 h; 0 geprüfte Personalregelverstöße. Keine globale Minimalität nachgewiesen.</p>',
         '<p>Fester Pool: 173 ursprüngliche und 50 optionale Testkräfte. Unausgewählte Zusatzkräfte werden in der jeweiligen Variante nicht beschäftigt. Für alle ausgewählten Personen gelten die unveränderten Verträge und sämtliche Schutzregeln. Sind alle 50 Zusatzverträge bereits verbindlich abgeschlossen, ist diese Auswahl keine zulässige Aufhebung dieser Verträge.</p>',
         '<p>Die erweiterten freiwilligen Verfügbarkeiten und dokumentierten Vertragsannahmen des geprüften synthetischen Szenarios bleiben unverändert. Originaldaten, Produktionskonfiguration und Streamlit wurden nicht geändert. Der frühere fertige Referenzplan wurde nicht eingelesen; spätere Suchstufen verwenden ausschließlich die in diesem Experiment frisch erzeugten Zwischenlösungen.</p>',
         '<h2>Unabhängig geprüfte Varianten</h2><p>Lücken: Personal / Kasse / Küche / Mindestbesetzung in Stunden. Kosten sind Bruttobasislohn der Dienste einschließlich 6 Stunden fester Eingangsdienste aus der Vorwoche; ohne Zuschläge und Arbeitgeberanteile. Die gesonderte aktuelle Wochenabrechnung berücksichtigt Zeitgutschriften, gebundene Reserve und garantierte Bezahlung. Laufzeit bezeichnet die protokollierten CP-Solverzeiten der jeweiligen Suchstufe, nicht die gesamte Vorbereitung.</p>',
         '<table><tr><th>Variante</th><th>Personen</th><th>Zusatz</th><th>Abdeckung</th><th>Lücken h</th><th>Verstöße</th><th>Arbeitsstunden Woche</th><th>Davon Zusatzkräfte h</th><th>Planbasislohn €</th><th>Wochenbasislohn inkl. Gutschriften/Reserve/Garantie €</th><th>Solverstatus</th><th>Solver s</th></tr>']
    for r in sorted(reports,key=lambda r:(-r['additional_people'],r['directory'])):
        gaps=' / '.join(f'{r["gaps"][key]:g}' for key in ('person_hours','cash_hours','kitchen_hours','minimum_hours'))
        vals=[r['directory'],r['total_people'],r['additional_people'],f'{100*r["coverage"]:.4f} %',gaps,r['personnel_rule_violations'],r['work_hours_current_week'],r['additional_work_hours'],f'{r["plan_base_wage_eur"]:.2f}',f'{r["base_pay_current_week_including_credits_reserve_guarantees_eur"]:.2f}',r['solver_status'],f'{r["solver_seconds"]:.2f}']
        out.append('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in vals)+'</tr>')
    out.append('</table><h2>Schranken und ursprüngliche Verfügbarkeiten</h2>')
    for name in ('global_bounds.json','quarter_relaxation_bound.json','173_original_availability.json'):
        path=OUT/name
        if path.exists():
            data=json.loads(path.read_text(encoding='utf8'))
            if name=='173_original_availability.json':
                quarters=data.pop('impossible_quarters');data['impossible_quarter_count']=len(quarters);data['first_impossible_quarters']=quarters[:8]
            out.append('<h3>'+esc(name)+'</h3><pre style="white-space:pre-wrap">'+esc(json.dumps(data,ensure_ascii=False,indent=2))+'</pre>')
    out.append('<h2>Wochenplan der besten Lösung</h2><p>Gelb markiert: synthetische Zusatzkräfte. Unveränderte feste Eingangsdienste aus dem 22.11. sind enthalten. Pausen sind nicht als Arbeitszeit oder Deckung gezählt.</p><table><tr><th>Filiale</th><th>Person</th><th>Beginn</th><th>Ende</th><th>Pausen</th><th>Rolle</th><th>Netto h</th></tr>')
    for a in sorted(result['assignments'],key=lambda a:(a.shift.branch,a.shift.start,a.employee)):
        cls='synthetic' if a.employee.startswith('SYN_') else ''
        vals=[a.shift.branch,a.employee,a.shift.start.strftime('%d.%m. %H:%M'),a.shift.end.strftime('%d.%m. %H:%M'),'; '.join(f'{lo:%H:%M}–{hi:%H:%M}' for lo,hi in a.shift.breaks),a.role,a.shift.minutes/60]
        out.append(f'<tr class="{cls}">'+''.join('<td>'+esc(v)+'</td>' for v in vals)+'</tr>')
    out.append('</table></html>');(OUT/'Personalminimierung.html').write_text('\n'.join(out),encoding='utf8')
    print(json.dumps(best,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
