"""Consolidate only verified personnel experiments; no solver or source writes."""
from collections import Counter,defaultdict
from datetime import datetime,timezone
from pathlib import Path
import argparse,csv,json,sys
import engine as en
import scenario as sc
from compare_roles import read
from run import csv_write,digest


def main():
    ap=argparse.ArgumentParser();ap.add_argument('folders',nargs='+');ap.add_argument('--recommend',default='C10_reduced_confirmed');args=ap.parse_args()
    folders=[sc.HERE/x for x in args.folders];out=sc.HERE/'personnel_review'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S_%fZ');out.mkdir(parents=True)
    original,forecast=sc.load();rows=en.demand_rows(forecast,6);variants={};plans=0;integrity=[]
    for folder in folders:
        verification=read(folder/'verification.json');proof=read(folder/'integrity.json')
        assert verification['all_passed'] and not proof['changed'] and not proof['preexisting_experiment_files_changed']
        integrity.append(dict(folder=str(folder),**proof))
        for sub in sorted(folder.iterdir()):
            if not sub.is_dir() or not (sub/'cp_hybrid.json').is_file():continue
            p=read(sub/'personnel.json');manifest=read(sub/'manifest.json');cp=read(sub/'cp_hybrid.json');greedy=read(sub/'greedy_hybrid.json')
            assert len(p)==173 and set(p)==set(original)
            assert manifest['forecast_hash']==digest(forecast) and manifest['demand_hash']==digest(rows) and manifest['k']==6
            assert manifest['unchanged_engine_sha256']=='df5a7ada52c52c57a1f2123bef89a9fae6fac97646a47e3344a64025e6a50f66'
            for i,x in p.items():
                for field in ['geburtsdatum','stammfiliale_id','vertragsstunden_woche','arbeit_auf_abruf']:assert x['attributes'][field]==original[i]['attributes'][field]
                for cat in ['Abwesenheiten','Schulzeiten','Abrufvereinbarungen','Abruf-Referenzfenster']:assert x['details'].get(cat,[])==original[i]['details'].get(cat,[])
                if x['attributes']['geburtsdatum'][:10]>'2008-11-16':assert x==original[i]
            count=0
            for path in sub.glob('*.json'):
                value=read(path)
                if not isinstance(value,dict) or 'plan' not in value:continue
                assert value['independent_audit']['personnel_violations']==0 and not value['legally_released']
                count+=1
            plans+=count
            reserve=read(sub/'held_reserve.json');changes=read(sub/('changes_from_original.json' if (sub/'changes_from_original.json').is_file() else 'changes_from_experiment_baseline.json'))
            cases={case:read(sub/f'cp_hybrid_{case}_bounded.json')['independent_repair'] for case in sc.SCENARIOS}
            with (sub/'gap_diagnosis.csv').open(encoding='utf-8-sig') as f:diagnosis=list(csv.DictReader(f))
            variants[sub.name]=dict(folder=sub,people=p,manifest=manifest,cp=cp,greedy=greedy,reserve=reserve,changes=changes,cases=cases,diagnosis=diagnosis,plans=count)
    assert args.recommend in variants;best=variants[args.recommend];m=best['cp']['metrics']['All']
    summary=[]
    for name,v in variants.items():
        mm=v['cp']['metrics']['All'];g=v['greedy']['metrics']['All']
        item=dict(scenario=name,coverage_pct=100*mm['coverage_ratio'],covered_hours=mm['covered_hours'],quantity_gap_hours=mm['uncovered_hours'],
            cash_gap_hours=mm['cash_gap_hours'],kitchen_gap_hours=mm['kitchen_gap_hours'],minimum_gap_hours=mm['minimum_gap_hours'],
            net_hours=mm['net_hours'],overstaff_hours=mm['net_hours']-mm['covered_hours'],wage_eur=mm['wage_cost_eur'],
            held_reserve_hours=sum(x['net_hours'] for x in v['reserve']),held_reserve_hourly_value_eur=sum(x['net_hours']*v['people'][x['employee_id']]['attributes']['bruttostundenlohn_eur'] for x in v['reserve']),
            employees_used=mm['employees'],greedy_coverage_pct=100*g['coverage_ratio'],greedy_cash_gap_hours=g['cash_gap_hours'],greedy_kitchen_gap_hours=g['kitchen_gap_hours'],
            greedy_minimum_gap_hours=g['minimum_gap_hours'],greedy_wage_eur=g['wage_cost_eur'],greedy_seconds=v['greedy']['search']['seconds'],cp_seconds=v['cp']['search']['seconds'],
            cp_status=v['cp']['search']['status'],candidate_quantity_bound_hours=sum(float(x['candidate_quantity_lower_bound'])/4 for x in v['diagnosis']),
            full_sickness_cases=sum(all(c[k]==0 for k in ['additional_staff_gap_hours','additional_role_gap_hours','additional_minimum_gap_hours']) for c in v['cases'].values()),
            changed_employee_ids=len({x['employee_id'] for x in v['changes']}),delta_records=len(v['changes']),delta_origin=v['manifest'].get('personnel_delta_origin','experiment_baseline'),
            prior_incumbent=bool(v['manifest'].get('prior_incumbent_hash')))
        summary.append(item)
    csv_write(out/'scenario_comparison.csv',summary)
    proposed=[]
    for c in best['changes']:
        if c['action']=='attribute':description=f"{c['field']}: {c['old']} -> {c['new']}"
        elif c['sheet']=='Qualifikationen':description=f"{c['new']['qualifikation_code']}: Niveau {(c['old'] or {}).get('niveau','fehlt')} -> {c['new']['niveau']}, Status {c['new']['status']}"
        else:
            q=c['new'];description=f"{q['wochentag']} {q['verfuegbar_ab']}–{q['verfuegbar_bis']}, Folgetag={q['bis_folgetag']}"
        proposed.append(dict(employee_id=c['employee_id'],sheet=c['sheet'],action=c['action'],description=description))
    csv_write(out/'recommended_changes_by_employee.csv',proposed)
    datasets=len({digest(v['people']) for v in variants.values()})
    lines=['A. Tatsächlich erreichte Bedarfsdeckung bei unverändertem k=6',
        f"{datasets} getestete Personalszenarien, {len(variants)} Planvarianten und {plans} unabhängig geprüfte exportierte Pläne. Je Szenario genau 173 unveränderte IDs. Bedarf 4198h, dieselben Öffnungszeiten und Prognosen.",
        'Mengenorientierte Wochenplanung und sicherer Rollenabschluss unverändert. Frische Szenarien: 60s je Filiale plus5s Rollenbudget, gleicher Greedy-Startprozess. C10: zusätzliche Bestätigung mit gültigem C9-Incumbent; größere kumulative Suchhistorie, kein gleicher Gesamtzeitvergleich.']
    if args.recommend=='R11_operational_selection':
        lines.append('R11: unter16 bereits gerechneten Filialkombinationen auf exakt dem bereinigten C10-Datensatz ausgewählt, mindestens90% Menge, dann Mindest- und Pflichtrollenlücken. Keine neuen Solverläufe; kumulative Suchhistorie der beiden Quellen ausgewiesen. Gegenüber C10:20,5h weniger Mengenabdeckung, dafür1,5h weniger Mindest- und3,5h weniger Rollenlücken. Kein globales Optimum.')
    for x in summary:lines.append(f"{x['scenario']}: CP {x['coverage_pct']:.2f}%, {x['covered_hours']:.2f}h; Greedy+Rollen {x['greedy_coverage_pct']:.2f}%; offen {x['quantity_gap_hours']:.2f}h; Lohn {x['wage_eur']:.2f} EUR; Zeit CP {x['cp_seconds']:.2f}s / Greedy {x['greedy_seconds']:.2f}s; CP-Status {x['cp_status']}; Reserve {x['held_reserve_hours']:.2f}h.")
    for threshold in [90,95,100]:
        reached=[x['scenario'] for x in summary if x['coverage_pct']>=threshold]
        lines.append(f"Schwelle {threshold}%: {', '.join(reached) if reached else 'nicht erreicht'}; fehlender Sucherfolg ist kein globaler Unmöglichkeitsbeweis.")
    lines+=['B. Verbleibende Pflichtrollen- und Gesamtbesetzungslücken des empfohlenen weiteren Prüfstands '+args.recommend]
    for branch,mm in best['cp']['metrics'].items():lines.append(f"{branch}: Menge {mm['covered_hours']:.2f}/{mm['required_hours']:.2f}h, offen {mm['uncovered_hours']:.2f}h; KASSE {mm['cash_gap_hours']:.2f}h, KUECHE {mm['kitchen_gap_hours']:.2f}h, Mindestbesetzung {mm['minimum_gap_hours']:.2f}h.")
    with (best['folder']/'gap_blocks.csv').open(encoding='utf-8-sig') as f:blocks=list(csv.DictReader(f))
    for kind in ['quantity','KASSE','KUECHE']:
        for x in sorted([x for x in blocks if x['kind']==kind],key=lambda x:-float(x['gap_hours']))[:6]:lines.append(f"  {kind} {x['branch']} {x['start']} bis {x['end']}: {float(x['gap_hours']):.2f}h, Spitze {x['peak_missing']}.")
    lines+=['C. Krankheitsvertretung; zusätzliche Lücken gegenüber dem bereits lückenhaften eigenen Grundplan']
    for name,v in variants.items():
        for case,c in v['cases'].items():lines.append(f"{name} {case}: Personal {c['additional_staff_gap_hours']:.2f}h / Rollen {c['additional_role_gap_hours']:.2f}h / Minimum {c['additional_minimum_gap_hours']:.2f}h; {c['changed_original_duties']} begrenzt geänderte Grunddienste.")
    for case in sc.SCENARIOS:
        path=best['folder']/f'greedy_hybrid_{case}_bounded.json'
        if path.is_file():
            c=read(path)['independent_repair'];lines.append(f"Empfohlenes Szenario, Greedy {case}: Personal {c['additional_staff_gap_hours']:.2f}h / Rollen {c['additional_role_gap_hours']:.2f}h / Minimum {c['additional_minimum_gap_hours']:.2f}h zusätzlich.")
    lines+=['Konkret gehaltene Ersatzdienste (nicht als Grunddeckung gezählt):']
    for d in best['reserve']:lines.append(f"  {d['employee_id']} {d['branch_id']} {d['role']} {d['start']}–{d['end']}, netto {d['net_hours']:.2f}h, Pausen {d['breaks']}.")
    lines+=['D. Konkrete Änderungen gegenüber ORIGINAL, nicht nur gegenüber der bisherigen Experimentbasis']
    for p in proposed:lines.append(f"{p['employee_id']} {p['sheet']} {p['action']}: {p['description']}.")
    lines+=['E. Unverzichtbar / optional und Ursachen',
        'Die Bereinigung prüft, welche Änderungen für die tatsächlich gefundenen Wochen- UND Ersatzpläne entbehrlich sind, einschließlich früherer Experimentannahmen. Restliche Änderungen sind konstruktiv begründet, nicht global minimal oder in jeder anderen Planung unverzichtbar.',
        'Originale Ausgangslücke678,5h: F01 228,5; F02 239; F03 100,5; F04 110,5. Davon231,5h nachts23–06 und308,5h am Wochenende (überschneiden sich). Kandidatenprofil-Untergrenze417,5h, keine generelle Unmöglichkeit mit173 Personen.',
        'Ausgangskapazität Erwachsene nach Urlaub und48h Reserve: F01 1236,75/1252h, F02 1176,75/1192h, F03 936,5/937h, F04 889/817h. Mindestens31h filialgebundene Stundenlücke schon aggregiert; spätere Reserveerweiterungen benötigen zusätzlich Budget.',
        'F02 hatte nur8 Erwachsene mit Nachtbereitschaft bei bis zu14 benötigten Personen spätabends. Neue freiwillige Zusagen sind gesonderte synthetische Annahmen; Urlaub, Schule, Abrufvereinbarungen und28 Minderjährige bleiben unverändert. Minderjährige werden im bestehenden Modell vollständig ausgeschlossen, nicht als ausgefallene oder neu zu qualifizierende Erwachsene gezählt.',
        f"Empfohlener Prüfstand: {m['net_hours']-m['covered_hours']:.2f} produktive Stunden liegen über dem jeweils gemessenen Bedarf. Solche zeitlich falsch liegenden Stunden und noch freie Wochenkapazität verhindern, jede offene Stunde als echten Personalstundenmangel zu bezeichnen.",
        'Technische Grenzen: F02 Montag00–02 und F04 Montag00–01 sind bei Mindestdienst3h ohne Vorwochendienst nicht besetzbar (mindestens6h Minimum-/Rollenlücke). Zusätzlich halbstündige Dienststarts/Netto-Längen, begrenzte Pausenfamilien, filialgebundener Einsatz, fünf feste Vergleichsanker, vollständiger Ausschluss Minderjähriger und zeitbegrenzte Vier-Personen-Nachbarschaften. Unbekannte Nachbarwochen verhindern eine sichere automatische Randkorrektur.',
        'Keine Schutzregeländerung: tägliches/wochenweises Budget, Ruhe, Pausen, Ersatzruhe, Reservebudget, keine Doppelrollen und genehmigte Abwesenheiten werden unabhängig geprüft. Besetzungslücken sind gesonderte betriebliche Mängel und werden nicht als0 Regelverstöße verschwiegen.',
        'F. Später nötige Excel-Werte']
    mapping=read(best['folder']/'excel_changes_cumulative.json')
    cells=mapping['cells'];sheet_counts=Counter(c['sheet'] for c in cells)
    lines.append(f"Originalquelle: {mapping['source']}; SHA256 {mapping['source_sha256']}. Nur gelesen. {len(cells)} explizite Zellvorschläge: {dict(sheet_counts)}.")
    lines+=['Mitarbeitende: O=flex_obergrenze_stunden, V=bereitschaft_nachtschicht, W=wochenendverfuegbar_grundsaetzlich. Qualifikationen: D=niveau, E=niveau_beschreibung, F=status. Verfügbarkeit: A=ID, B=Wochentag, C=ab, D=bis, E=bis_folgetag, F=Präferenz.',
        'Jede genaue Zelladresse und jeder Alt-/Neuwert stehen in excel_changes_cumulative.csv/json des empfohlenen Szenarios; neue Zeilen haben vollständige A:F-Werte. 24:00 wird als00:00 mit bis_folgetag=Ja dargestellt. Keine Excel-Änderung wurde ausgeführt.',
        'Gehaltene Ersatzdienste sind ein separater Planungseingang held_reserve.json. Ein bloßes Excel-Verfügbarkeitsfenster garantiert keine freie Wochenkapazität. Das Original besitzt kein Reserveblatt; Regeln, Abwesenheiten, Schulzeiten und Abrufblätter bleiben unverändert.',
        'G. Empfehlung',f"{args.recommend} ist der bereinigte, tatsächlich bestätigte weitere Prüfstand. Noch keine produktive Übernahme: offene Mengen-/Pflichtrollen-/Mindestlücken und fehlende Nachbarwochen-/Vertrags-/Jahresnachweise verhindern die vollständige Freigabe.",
        'Kein globales Wochenoptimum; OPTIMAL einzelner Rollen-/Teilmodelle ist kein Beweis maximaler Wochenabdeckung. Kosten sind Stundenlohnkosten, ohne Vollkosten/Reservevergütung/Zuschlagsprüfung. Alle Schutzdateien unverändert, keine Git-Befehle.',
        f"Nachweise: {out}",f"Empfohlenes Szenario: {best['folder']}"]
    text='\n'.join(lines)+'\n'
    with (out/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf8') as f:f.write(text)
    sc.write_json(out/'verification.json',dict(scenarios=datasets,plan_variants=len(variants),plans=plans,all_source_integrity_checks_passed=True,source_integrity=integrity,
        recommendation=args.recommend,original_file_unchanged=True,global_weekly_optimality_proven=False))
    print(text,flush=True)


if __name__=='__main__':sys.stdout.reconfigure(encoding='utf8');main()
