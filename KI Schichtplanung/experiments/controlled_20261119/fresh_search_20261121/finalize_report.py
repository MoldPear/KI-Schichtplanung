"""Read-only independent export audit and exclusive final research reports."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import pickle
import statistics
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
import lab
from restaurant_planning.optimization.reporting32 import read_assignments


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    assert (HERE/'FOLLOWUP_COMPLETED.json').exists()
    outbreaks = read(HERE/'FRESH_OUTAGE_RESULTS.json')
    manifest = read(HERE/'fresh_inputs_manifest.json')
    with (HERE/'fresh_inputs.pkl').open('rb') as f:
        problem = pickle.load(f)
    assert lab.invariants(problem) == manifest
    protected = read(HERE/'protected_before.json')
    altered = [p for p,h in protected.items() if not (ROOT/p).exists() or sha(ROOT/p) != h]
    assert not altered, altered
    matrix = read(HERE/'MATRIX_COMPLETED.json') + read(HERE/'FOLLOWUP_COMPLETED.json')
    assert all(r['returncode'] == 0 for r in matrix)
    controlled = [r['name'] for r in matrix]
    runs = {p.parent.name:read(p) for p in sorted((HERE/'runs').glob('*/result.json'))}
    code_hash = sha(HERE/'lab.py')
    assert all(runs[n]['script_sha256'] == code_hash for n in controlled)
    audits = []
    summaries = []
    candidates = {a.key for a in problem['assignments']}
    for name,run in runs.items():
        assert run['invariants'] == manifest and run['reference_plan_read'] is False
        selected = read_assignments(run)
        assert all(a.key in candidates for a in selected)
        issues = lab.errors(problem,selected,check_contract=True)
        assert not issues, (name,issues)
        reconstructed = lab.finish(problem,selected,'reread_export_audit',0)
        expected = reconstructed['metrics']
        mismatches = [k for k,v in expected.items() if k != 'seconds' and abs(v-run['metrics'][k])>1e-7]
        assert not mismatches, (name,mismatches)
        cash = sum(max(0,s.roles.get('KASSE',0)-r.get('role_KASSE',0))
                   for s,r in zip(problem['slots'],reconstructed['coverage']))/4
        kitchen = sum(max(0,s.roles.get('KUECHE',0)-r.get('role_KUECHE',0))
                      for s,r in zip(problem['slots'],reconstructed['coverage']))/4
        assert cash == run['metrics']['cash_gap_hours'] and kitchen == run['metrics']['kitchen_gap_hours']
        audits.append(dict(name=name,assignments=len(selected),employees_in_basis=len(problem['employees']),
                           export_metrics_match=True,personnel_errors=issues,
                           complete=reconstructed['complete'],legally_released=reconstructed['legally_released']))
        m=run['metrics']
        start=run.get('cp_start_metrics') or run['initial_metrics']
        summaries.append(dict(name=name,controlled_final_protocol=name in controlled,seed=run['seed'],
            coverage_percent=100*m['coverage_ratio'],uncovered_hours=m['uncovered_staff_hours'],
            cash_gap_hours=cash,kitchen_gap_hours=kitchen,
            minimum_gap_hours=m['unmet_minimum_staff_quarters']/4,
            wage_cost_eur=m['wage_cost_eur'],reserve_hours=m['reserve_hours'],
            staff_hours=m['staff_hours'],surplus_hours=m['surplus_staff_hours'],
            employees_scheduled=m['employees_scheduled'],elapsed_seconds=run['elapsed_seconds'],
            heuristic_seconds=run['heuristic_seconds'],requested_search_budget_seconds=run['requested_solver_seconds'],
            search=run['search'],cp_quantity_gain_hours=(start['uncovered_staff_hours']-m['uncovered_staff_hours'])
                if run['search'] in {'native','igs_native'} else None,
            branch_solver_status=[s.get('solver_status',s.get('status')) for s in run['search_statistics']]
                if run['search'] in {'native','igs_native','lns','geometry'} else [],
            role_solver_status=run['roles']['solver_status'],source_hash=run.get('script_sha256')))
    groups={}
    for label,names in {
        'fresh_60s_igs':['portfolio_igs60_s11','portfolio_igs60_s23','portfolio_igs60_s37'],
        'fresh_30s_igs_plus_40s_native':['fresh_hybrid30_native40_s11','fresh_hybrid30_native40_s23','fresh_hybrid30_native40_s37']
    }.items():
        values=[100*runs[n]['metrics']['coverage_ratio'] for n in names]
        assert len({runs[n]['initial_plan_hash'] for n in names})==3
        groups[label]=dict(names=names,seeds=[runs[n]['seed'] for n in names],n=3,
            min_percent=min(values),mean_percent=statistics.mean(values),max_percent=max(values),
            median_percent=statistics.median(values),independent_fresh_starts=True,
            same_code_inputs_rules_workers_budgets=True)
    tests=ET.parse(HERE/'lab_tests.xml').getroot().find('testsuite').attrib
    assert tests['tests']=='4' and tests['failures']==tests['errors']=='0'
    previous=read(HERE/'PREVIOUS_RUN_CANONICAL_COMPARISON.json')
    aliases=read(HERE/'CANDIDATE_ALIAS_ADJUDICATION.json')
    verification=dict(created_utc=datetime.now(timezone.utc).isoformat(),input_manifest=manifest,
        protected_files_checked=len(protected),protected_files_changed=altered,
        laboratory_source_sha256=code_hash,final_protocol_runs=controlled,
        all_export_audits=audits,results=summaries,replication_groups=groups,
        isolated_tests=tests,previous_299_tests='Prior integration result, not rerun in this research task',
        fresh_outages=outbreaks,candidate_comparison=aliases,
        no_production_source_config_data_model_write=True,no_activation=True,no_git_commit_push=True,
        scope='Synthetic week 2026-11-16 through 2026-11-22; no global optimum or 90 percent guarantee')
    lab.write(HERE/'FRESH_SEARCH_VERIFICATION.json',verification)
    by={r['name']:r for r in summaries}
    best=by[outbreaks['selected_plan']]
    old=previous['fresh']['metrics']; ref=previous['confirmed']['metrics']
    lines=[
        'C10: Untersuchung der frischen Schichtplanung, 21.11.2026',
        '========================================================',
        '',
        'ERGEBNIS UND EMPFEHLUNG',
        'Die gemessene Hauptursache ist die schlechte zeitliche Verteilung des chronologischen',
        'Startplans und die geringe Umplanungskraft der kurzen, dichten CP-SAT-Suche.',
        'Ein aus den unveränderten Kandidaten frisch erzeugtes Portfolio mit iterativem',
        'Neuaufbau erzielt hier bessere Ergebnisse. Die Verbesserung entsteht überwiegend',
        'in der Heuristik; die große CP-SAT-Suche ist dadurch noch nicht grundsätzlich gelöst.',
        'Empfehlung: diese Suchstrategie als nächsten isolierten Integrationskandidaten prüfen.',
        'Keine Produktivaktivierung, keine 90-%-Garantie und keine Freigabe unvollständiger Pläne.',
        '',
        'VERSUCHSAUFBAU UND ABGRENZUNG',
        '173 unveränderte Mitarbeiter-IDs; vier Restaurants; synthetische Woche 16.–22.11.2026.',
        '4198 Bedarfsstunden; 57 Stunden fest gebuchte Krankheitsreserve. Die Reserve verbraucht',
        'Arbeitszeit/Ruhezeit/Vertragskapazität, zählt aber ohne Aktivierung nicht zur Deckung.',
        'Unselektierter Kandidatenraum einmal aus der isolierten C10-Testdatenbank erzeugt:',
        '143768 Rollen-Zuweisungen / 107732 unterschiedliche Person-Schicht-Geometrien.',
        'Der Cache enthält keinen ausgewählten Plan, keine previous_keys, keine locked-Dienste',
        'und keinen validated_incumbent. Jeder Lauf startet neu aus diesem gleichen Cache.',
        'Suchprozesse lesen keinen C10-Referenzplan; zusätzlich sperrt ein Python-Audithook',
        'bekannte Referenzpfade. Nur der getrennte read-only Vorhervergleich liest Altresultate.',
        'Daten-, Kandidaten-, Bedarfs-, Regel-, Reserve- und Urlaubs-Hashes sind in allen',
        '17 Resultaten identisch. Replikationen verwenden die gleiche eingefrorene lab.py.',
        'Finale Läufe seriell in separaten Prozessen, CP-SAT ein Worker; PYTHONHASHSEED=0,',
        'OMP/MKL/OPENBLAS jeweils 1 Thread. Seeds 11,23,37; Portfolio intern Seed bis Seed+2.',
        'Die Seed-Portfolios überlappen nicht. Keine gleichzeitigen Planungsprozesse.',
        'Laufzeiten umfassen Heuristik, Modellbau, Suche und Rollennachoptimierung, aber nicht',
        'die gemeinsame Cache-Erzeugung/Geometrie-Aufbereitung oder den Python-Prozessstart.',
        'Zeitbudgets begrenzen Suchzeit, nicht die gesamte Antwortzeit. Wallclock-Limits können',
        'bei anderer Rechnerlast andere Iterationszahlen/Resultate erzeugen.',
        '',
        'VERGLEICH DER URSPRÜNGLICHEN LÄUFE',
        f"Frisch: {100*old['coverage_ratio']:.5f} %, {old['uncovered_staff_hours']:.1f} h Lücke,",
        f"{old['staff_hours']:.1f} h geplant, {old['surplus_staff_hours']:.1f} h Überdeckung, {old['wage_cost_eur']:.2f} EUR.",
        f"C10-Startplan: {100*ref['coverage_ratio']:.5f} %, {ref['uncovered_staff_hours']:.1f} h Lücke,",
        f"{ref['staff_hours']:.1f} h geplant, {ref['surplus_staff_hours']:.1f} h Überdeckung, {ref['wage_cost_eur']:.2f} EUR.",
        '338 h zusätzliche Deckung = 28,5 h mehr geplante Arbeit + 309,5 h weniger Überdeckung.',
        'Gleiche Personen, Bedarf, C10-Regeln, Reserve und Kalenderannahmen; keine zusätzliche',
        '24-Stunden-Startsperre. Die bestehenden Ruhezeiten, Pausen, Tages-/Wochenobergrenzen,',
        'Arbeitstage, Qualifikationen, Verfügbarkeiten, Urlaub und Ersatzruhe bleiben bestehen.',
        'Die 833 zusätzlichen Rohschlüssel des bestätigten Laufs sind 775 geometrisch und',
        'rollengleiche Aliase sowie 58 weitere Supportrollen-Labels (WARE15, GETRAENKE9,',
        'DRIVE30, LOBBY4). Keine neue Dienstgeometrie, keine fehlende KASSE/KUECHE-Option.',
        'Alle 626 Referenz-Dienstgeometrien waren im nativen Kandidatenraum vorhanden.',
        'Die Schlüsselzahl allein erklärt den Deckungsunterschied daher nicht.',
        'PREVIOUS_RUN_COMPARISON.json war eine vorläufige Diagnose; maßgeblich sind',
        'PREVIOUS_RUN_CANONICAL_COMPARISON.json und CANDIDATE_ALIAS_ADJUDICATION.json.',
        '',
        'ZIELFUNKTION UND SUCHE',
        'Native CP-SAT: lexikografisch Mengenlücke, Pflichtrollenlücke, danach gewichtete',
        'Kosten/Vertragsabweichung/Mehrarbeit/Fairness/Präferenzen/Wechsel/Planänderungen.',
        'Ein Worker, HINT_SEARCH, Presolve aus, Linearisierung 0; Budgetanteile 55/15/30 %.',
        'Altvergleich Seed42 mit 30 s je Restaurant (120 s nominell insgesamt), keine',
        'CP-Nachbarschaftssuche. Vollständige Hinweise aus dem jeweiligen Startplan.',
        'Die Primärphase beweist kein Optimum; Rollenphasen enden häufig UNKNOWN.',
        'Trotzdem geht ein Teil des Budgets in die weiche dritte Stufe. Modellbau und',
        'Initialisierung verbrauchen zusätzlich Zeit. Bei kurzen Budgets bleibt der Startplan.',
        'Die native chronologische Heuristik bindet früh Personal und Ruhezeiten lokal an',
        'den zuerst besuchten Slot. Das neue globale Verfahren bewertet den absoluten',
        'zusätzlichen Deckungsgewinn einer ganzen Schicht über alle noch offenen Slots.',
        'Es nutzt Menge*1000 + Pflichtrollengewinn*10, gleiche Kandidaten und harte Regeln.',
        'Portfolio: drei frisch erzeugte Starts, Auswahl nach Menge/Rollen/weichen Kosten.',
        'Iterativer Neuaufbau: je sechs zufällig ausgewählte Personen eines Restaurants',
        'entfernen und mit derselben globalen Heuristik neu einplanen; übrige Pläne fix.',
        'Nur lexikografische Verbesserung wird übernommen; Reserve/Urlaub bleiben gebucht.',
        'Weiche Bewertung nutzt dieselben Gewichte, zählt Reserve und Urlaub mit; die',
        'globale Heuristik ist keine identische Suchreihenfolge der filialweisen CP-Softphase.',
        'Sichere CP-Rollennachoptimierung vor/nach Suche, maximal 3 s je Aufruf, erhält',
        'Geometrie, Personalzählung und bisherige Rollendeckung. In allen 17 Endläufen OPTIMAL',
        'für diese feste Geometrie; kein Beweis eines optimalen Gesamtwochenplans.',
        'Nebenbefund: native Fallback-Softbewertung berücksichtigt Reserve/Urlaub anders als',
        'die C10-Modellzielfunktion. Das wurde nicht geändert und erklärt keinen Mengenvorsprung;',
        'vor späterer Integration sollten diese Bewertungen angeglichen werden.',
        '',
        'KONTROLLIERTE ABSCHLUSSMATRIX (gemeinsamer Code- und Eingabehash)',
        'Lücken in Personalstunden, Min = Mindestbesetzung; Lohn = geplante Nettolohnkosten.',
        'Lohn enthält keine pauschale Reservevergütung/Arbeitgebernebenkosten.',
        'Lauf | Deckung % | offen h | Kasse h | Küche h | Min h | Lohn EUR | Dauer s',
    ]
    for name in controlled:
        r=by[name]
        lines.append(f"{name} | {r['coverage_percent']:.5f} | {r['uncovered_hours']:.1f} | {r['cash_gap_hours']:.1f} | {r['kitchen_gap_hours']:.1f} | {r['minimum_gap_hours']:.1f} | {r['wage_cost_eur']:.2f} | {r['elapsed_seconds']:.2f}")
    lines += ['',
        '40/120 im Namen = nominelles natives CP-Gesamtbudget über vier Restaurants.',
        'IGS15/60 = Budget des iterativen Heuristik-Neuaufbaus zusätzlich zu den drei Starts.',
        'Hybrid30_native40 = 30 s Neuaufbau plus 40 s native CP-Suche, zusätzlich Startportfolio.',
        f"Saubere Startheuristik-Ablation bei gleichem Seed/CP40: +{by['baseline_chrono_native40_s11']['uncovered_hours']-by['global_native40_s11']['uncovered_hours']:.1f} h Deckung.",
        'Dreifaches CP-Budget mit demselben globalen Start: nur +1,5 h Deckung; ca. 69→178 s',
        'Gesamtdauer. Mehr reine CP-Zeit ist in diesem Test kein effizienter Ersatz für bessere Starts.',
        'Bei allen drei frischen Hybridläufen behält die native CP-Suche die bereits frisch',
        'erzeugte gute Mengenlösung ohne weitere Deckungsverbesserung (WARM_START_ONLY).',
    ]
    for label,g in groups.items():
        lines.append(f"{label}: n=3, min/mittel/max = {g['min_percent']:.5f}/{g['mean_percent']:.5f}/{g['max_percent']:.5f} %.")
    lines += [
        '60 s Neuaufbau ist der beste getestete Ansatz: 90,98–91,29 % in ca. 89–91 s.',
        f"Bestlauf {best['name']}: {best['uncovered_hours']:.1f} h offen, Kasse {best['cash_gap_hours']:.1f} h, Küche {best['kitchen_gap_hours']:.1f} h, Minimum {best['minimum_gap_hours']:.1f} h.",
        f"Gegenüber dem alten C10-Startplan: {ref['uncovered_staff_hours']-best['uncovered_hours']:.1f} h mehr Deckung und {ref['wage_cost_eur']-best['wage_cost_eur']:.2f} EUR weniger modellierter Lohn.",
        'Nicht jede Einzelmetrik verbessert sich mit jedem Seed: s23 hat 15,5 h Kassenlücke',
        'gegenüber 11 h beim alten C10-Plan. Gesamtdeckung allein ist kein Freigabekriterium.',
        '',
        'VORVERSUCHE (nicht als Replikationen der Abschlussmatrix ausgeben)',
        'Während der Erkundung wurde lab.py weiterentwickelt. Frühere Quellstände ohne',
        'Hash oder mit anderem Hash bleiben als Screening erhalten; Ergebnisdateien wurden',
        'nicht überschrieben. Insbesondere 30-s-Screening ist keine kontrollierte Wiederholung.',
        'Lauf | Deckung % | offen h | Dauer s',
    ]
    for r in summaries:
        if not r['controlled_final_protocol']:
            lines.append(f"{r['name']} | {r['coverage_percent']:.5f} | {r['uncovered_hours']:.1f} | {r['elapsed_seconds']:.2f}")
    lines += [
        'Getestet: Gewinn pro Minute (zu kurze Dienste/Ruhezeitbindungen, hier deutlich schlechter),',
        'deterministische Reihenfolge, CP-Teilnachbarschaften mit geometrischer Projektion,',
        'Presolve/Linearisierung2/automatischer Suche sowie ohne Presolve/HINT_SEARCH und',
        'Default-Linearisierung1. Jeweils kurze Teilbudgets, typischerweise 5 s je Teilmodell.',
        'LP/Presolve-Teilmodelle lieferten hier im Zeitbudget keine Verbesserung; HINT-Variante',
        'gewann 6 h, Default-Variante 0,5 h. Das ist keine allgemeine Aussage gegen Presolve/LP.',
        '',
        'KRANKHEITSPRÜFUNG AM BESTEN FRISCHEN PLAN',
        'Auswahl erst nach Abschluss der Deckungsläufe; Krankheitsfälle nicht zur Startwahl',
        'oder Heuristikoptimierung benutzt. Ausschließlich der beste neue 60-s-Plan geprüft,',
        'nicht alle Seeds. Gleiche ursprüngliche drei Fälle, Mittwoch12 bis Donnerstag12,',
        'Meldung Mittwoch10, nativer Greedy-/CP-Reparaturpfad mit 15-s-Phasenbudget.',
        'Fall | betroffene Dienste | zusätzlich durch Ausfall offen h | verbleibende zusätzliche Mengen-/Rollen-/Minlücke h | aktivierte Reserve h',
    ]
    for case in outbreaks['cases']:
        m=case['metrics']
        activation={k:v for k,v in m.items() if 'reserve' in k}
        lines.append(f"{case['case']} | {m['absence_affected_duties']} | {m['outage_added_gap_hours']} | {m['additional_gap_hours']}/{m['additional_role_gap_hours']}/{m['additional_minimum_gap_hours']} | {json.dumps(activation,ensure_ascii=False)}")
    lines += [
        'Alle drei Fälle betreffen tatsächlich eingeplante Dienste. Die Mengenlücken werden',
        'jeweils vollständig auf das ursprüngliche Niveau zurückgeführt. Beim Fall M0001',
        'bleibt jedoch eine zusätzliche Pflichtrollenlücke von 0,5 h. Nur die Mengenvertretung',
        'ist damit für alle drei Fälle gelungen, nicht die vollständige Rollenwiederherstellung.',
        'M0001 aktiviert 9 h Reserve; die endgültigen beiden anderen Reparaturen aktivieren',
        'keine gebuchte Reserve. Die Existenz von 57 h beweist keine universelle Vertretbarkeit.',
        'Im Nur-Ergänzen-Modus bleiben bei M0001 und beim Mehrfachausfall zusätzlich 0,5 h',
        'Mengenlücke. Das bessere Endergebnis benötigt begrenzte Änderungen bestehender Dienste.',
        'Der angrenzende Wochenkontext ist in allen drei Audits ausdrücklich unvollständig',
        '(boundary_context_complete=false, 0 geprüfte Randdienste). Wochenübergreifende',
        'Ruhezeit-/Kontextkonformität ist mit diesen isolierten Daten nicht vollständig belegt.',
        'Nur tatsächlich ausgefallene eingeplante Stunden prüfen die Vertretung. Ein Fall ohne',
        'betroffenen Dienst ist kein Nachweis für die Belastbarkeit der Krankheitsreserve.',
        'Zusätzliche Restlücken und schon vorher offene Lücken sind getrennt zu beurteilen.',
        'Auch erfolgreiche Wiederherstellung auf das Ausgangsniveau macht den Teilplan nicht',
        'vollständig oder betrieblich freigegeben. Detailmetriken: FRESH_OUTAGE_RESULTS.json.',
        '',
        'PRÜFUNGEN, INTEGRITÄT UND VERBLEIBENDE RISIKEN',
        f"Alle 17 Exporte erneut eingelesen, Kandidatenzugehörigkeit, sämtliche berechneten",
        'Exportkennzahlen und unabhängige Ressourcen-/Deckungsprüfung nachvollzogen: keine',
        'Abweichungen und keine Personalregelverstöße. 173 Personen bleiben in der Basis;',
        'nicht alle müssen in dieser Woche einen Dienst erhalten. Reserve überall unverändert57 h.',
        'Alle Pläne bleiben wegen Mengen-/Mindest-/Rollendefiziten PARTIAL_NOT_RELEASABLE.',
        'Vier zusätzliche isolierte adversariale Tests bestanden (absoluter Gewinn vs kurze',
        'Schicht, Reserve/Urlaub/Vertragscap, CP-Geometrieprojektion, Referenzzugriffssperre).',
        'Die zuvor gemeldeten 299 Integrationstests sind ein Vorbefund. Die vollständige',
        'Produktivtestsuite wurde in dieser Recherche nicht erneut ausgeführt.',
        f"{len(protected)} bestehende Dateien per SHA-256 vorher/nachher unverändert: src, config,",
        'Modelle, Roh-/Zwischen-/verarbeitete Daten, Tests, Skripte und frühere Experimente.',
        'Alle neu erzeugten Dateien liegen ausschließlich in diesem neuen Experimentordner.',
        'Keine produktiven Einstellungen geändert, kein Commit/Push und keine Aktivierung.',
        'Vor Übernahme: mehrere weitere Wochen und Lastprofile, mehr unabhängige Seeds und',
        'reproduzierbare Iterationsbudgets, Rollen-/Mindestlücken gezielt priorisieren, alle',
        'Krankheitsfälle je Seed und variierte echte Ausfälle/Reserveausfälle prüfen,',
        'Nachbarwochenkontext und synthetische Personalannahmen bestätigen, Laufzeitgrenzen',
        'sowie Abbruch/Fallback testen. Danach kontrollierte Integration und volle Regression.',
        'Diese einzelne synthetische Woche und drei Seeds erlauben keine 90-%-Garantie.',
        '',
        'Nachweise: FRESH_SEARCH_VERIFICATION.json, runs/*/result.json, lab_tests.xml,',
        'fresh_inputs_manifest.json, MATRIX_COMPLETED.json, FOLLOWUP_COMPLETED.json,',
        'FRESH_OUTAGE_RESULTS.json und DELIVERY_SHA256.json.',
    ]
    with (HERE/'FRESH_SEARCH_REPORT.txt').open('x',encoding='utf8') as f:
        f.write('\n'.join(lines)+'\n')
    deliverables={str(p.relative_to(HERE)).replace('\\','/'):sha(p)
                  for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts
                  and p.name!='DELIVERY_SHA256.json'}
    lab.write(HERE/'DELIVERY_SHA256.json',deliverables)
    print(json.dumps(dict(exports_checked=len(audits),protected_files=len(protected),
                         unchanged=True,tests=4,groups=groups,outages=outbreaks['cases']),ensure_ascii=False,indent=2))


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
