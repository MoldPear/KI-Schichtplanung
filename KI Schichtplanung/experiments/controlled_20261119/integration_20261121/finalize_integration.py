"""Summarize completed isolated tests; do not execute a planner or change inputs."""
from pathlib import Path
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def read(path): return json.loads(path.read_text(encoding='utf8'))
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def write(name,value):
    with (HERE/name).open('x',encoding='utf8') as f: json.dump(value,f,ensure_ascii=False,indent=2,default=str)


def main():
    run=HERE/'run_final_30s'
    result=read(run/'comparison.json')
    xml=ET.parse(HERE/'full_suite_final.xml')
    suites=list(xml.getroot().iter('testsuite'))
    tests=sum(int(s.attrib['tests']) for s in suites)
    failures=sum(int(s.attrib.get('failures',0))+int(s.attrib.get('errors',0)) for s in suites)
    assert tests==299 and failures==0
    baseline=read(HERE/'protected_before.json')
    changed=[name for name,h in baseline.items() if not (ROOT/name).is_file() or sha(ROOT/name)!=h]
    assert not changed,changed
    with sqlite3.connect((run/'c10_test.sqlite').as_uri()+'?mode=ro',uri=True) as db:
        count=db.execute('SELECT COUNT(*) FROM employees').fetchone()[0]
        effective,people,metadata=db.execute('SELECT effective_from,employees_json,metadata_json FROM personnel_versions WHERE name=?',('C10',)).fetchone()
        version=read_json(people); meta=read_json(metadata)
        assert count==len(version)==len(set(version))==173 and effective=='2026-11-16'
        assert sum(r['net_hours'] for r in meta['held_reserve'])==57
    comparison=[]
    for label,m in [('C10-Experiment',result['historical_replay']),('Frisch, 30s/Filiale',result['fresh']),('C10-Startplan, 30s/Filiale',result['confirmed'])]:
        comparison.append(dict(variant=label,coverage_percent=100*m['coverage_ratio'],
            uncovered_hours=m['uncovered_staff_hours'],role_gap_hours=m['unmet_role_staff_quarters']/4,
            minimum_gap_hours=m['unmet_minimum_staff_quarters']/4,wage_eur=m['wage_cost_eur'],
            personnel_rule_violations=m['personnel_rule_violations']))
    repairs=[dict(base=r['base'],case=r['case'],additional_quantity_hours=r['additional_gap_hours'],
        additional_role_hours=r['additional_role_gap_hours'],additional_minimum_hours=r['additional_minimum_gap_hours'],
        additions_only_quantity_hours=r['additions_only']['additional_gap_hours'],
        removed_original_duties=r['removed_assignments'],activated_reserve_hours=r['activated_reserve_hours'],
        independent_errors=r['audit']['errors'],last_search_status=r['search_status']) for r in result['repairs']]
    assert all(not r['independent_errors'] for r in repairs)
    modules=['c10_rules.py','c10_audit.py','c10_replanning.py','personnel_basis.py','role_refinement.py',
             'domain.py','eligibility.py','problem.py','solver.py','partial.py','service.py','replanning.py','replan_audit.py']
    source_hashes={f'src/restaurant_planning/optimization/{n}':sha(ROOT/'src/restaurant_planning/optimization'/n) for n in modules}
    source_hashes.update({str(p.relative_to(ROOT)):sha(p) for p in [ROOT/'src/restaurant_planning/ui/planning.py',
        ROOT/'src/restaurant_planning/ui/replanning.py',ROOT/'tests/test_c10_integration.py',
        ROOT/'scripts/verify_c10_integration.py',ROOT/'docs/c10_integration.md']})
    summary=dict(checked_at=datetime.now(timezone.utc).isoformat(),suite_tests=tests,suite_failures=failures,
        targeted_C10_tests=18,targeted_tests_passed=True,production_activated=False,
        original_employee_count=count,versioned_C10_employee_count=len(version),effective_from=effective,
        reserve_hours=57,comparison=comparison,repairs=repairs,
        protected_files=len(baseline),protected_changed=changed,source_sha256=source_hashes,
        production_model_retrained=False,legacy_strategy_is_default=True,legacy_policy_start_gap_minutes=1440,
        C10_extra_start_gap_minutes=0,adult_rest_minutes=660,
        recommendation='Controlled historical Streamlit preview only. Do not activate as the production default.',
        remaining_problems=['Fresh native search does not reproduce historic C10 coverage with the tested budget',
            'Historical-incumbent confirmation has greater search history and a different candidate pool',
            'Reserve/leave credit consent only covers 16-22 November 2026',
            'Incomplete quantity, role and minimum coverage; unconfirmed training/consent and neighboring weeks',
            'Current RF model forecast horizon is not extended'],
        test_scope='30s per branch plus 5s role refinement. Neighborhood search disabled for this controlled comparison; UI retains its separately tested legacy neighborhood budget.',
        aborted_probe='run_10s was interrupted to remove repeated auditing; outputs preserved',
        earlier_comparison='run_10s_optimized completed with all three cases restored; final 30s run is authoritative')
    write('INTEGRATION_VERIFICATION.json',summary)
    lines=['C10-INTEGRATION: ABSCHLUSS UND AKTIVIERUNGSEMPFEHLUNG','',
        'Integriert in das Hauptprojekt, ohne produktive Datenaktivierung:',
        '- Getrennte C10-Personalversion: nativer Excel-Import plus Metadaten in einer neuen Testdatenbank.',
        '- Genau 173 IDs. Ursprüngliche employees-/Historientabellen bleiben unverändert. Auswahl nach Gültigkeitsdatum.',
        '- Vor 16.11.2026 Originalbestand. Neue Qualifikationen und Fenster gelten erst ab ihrem Beginn; kein rückwirkender Sonntagsübertrag.',
        '- 57h Reserve und Urlaubsgutschriften werden vollständig in der Personalversion gespeichert und im Planungsbudget berücksichtigt.',
        '- Reserve deckt im Grundplan keinen Bedarf. Aktivierung zählt dieselbe Buchung genau einmal.',
        '- Sicherer CP-SAT-Rollenschritt: feste Personen, Dienstzeiten, Pausen, Kosten und Mengenbesetzung; keine neue Pflichtrollenlücke je Viertelstunde.',
        '- Eigenes C10-Zeitmodell ohne zusätzliche 24h-Startsperre, weiterhin 11h Erwachsenenruhe, Tages-/Wochenlimits, Pausen, Schule, Abruf- und Vertragsregeln.',
        '- 35h-Ersatzruhe mit vollständig freiem Werktag innerhalb der Woche. CP-Modell und separater Ressourcenprüfer gemeinsam getestet.',
        '- Vollständige CP-Hints einschließlich Hilfsvariablen für Stunden, Ersatzruhe und Lücken. Rohe Suchstatus bleiben sichtbar.',
        '- Krankheitsvertretung: Ergänzungen und höchstens zwei begrenzte Grunddienständerungen aus höchstens acht geeigneten Diensten.',
        '- Streamlit bietet eine isolierte C10-Vorschau und einen ausdrücklich historischen Replay. Alte Strategie bleibt Standard und Rückfallmöglichkeit.',
        '',f'Tests: {tests} vollständige Suite-Tests bestanden, 0 Fehler. Darunter 18 gezielte C10-Regressionen.',
        'Die gezielten Regressionen wurden nach der letzten Absicherung des Legacy-Datenzugriffs zusätzlich erneut bestanden.',
        'Geprüft wurden Import, 173 IDs, unveränderte Historie, Gültigkeit, Reserve-/Urlaubsbudget, Aktivierung, Ruhe/Ersatzruhe, Rollen, Zeitlimit-Fallback und Streamlit.',
        '', 'Vergleich der Wochenpläne (gleicher Bedarf 4198h):']
    for r in comparison:
        lines.append(f"{r['variant']}: {r['coverage_percent']:.4f}% Deckung, {r['uncovered_hours']:.1f}h Mengenlücke, {r['role_gap_hours']:.1f}h Rollenlücke, {r['minimum_gap_hours']:.1f}h Mindestlücke, {r['wage_eur']:.2f} EUR Nettoarbeitslohn.")
    lines += ['', 'Der frische native Lauf bleibt deutlich unter dem C10-Experiment. Der bestätigte Lauf übernimmt ausdrücklich den unabhängig geprüften C10-Startplan.',
        'Das ist ein Nachweis der Übertragbarkeit des gespeicherten Ergebnisses, kein unabhängiger Nachweis gleicher oder besserer frischer Suchqualität.',
        'Die Kandidatenräume und Suchhistorien unterscheiden sich. Der Vergleich deaktiviert die zusätzlichen Nachbarschaftssuchen und ist kein Leistungsbeweis für jede UI-Budgetkombination.',
        '', 'Alle drei Ausfälle, Meldung Mi 10:00, Ausfall Mi 12:00 bis Do 12:00:']
    for r in repairs:
        lines.append(f"{r['base']} {r['case']}: zusätzlich Menge/Rollen/Minimum {r['additional_quantity_hours']}/{r['additional_role_hours']}/{r['additional_minimum_hours']}h; nur Ergänzungen {r['additions_only_quantity_hours']}h Mengenlücke; {r['removed_original_duties']} Grunddienste geändert; {r['activated_reserve_hours']}h Reserve aktiviert; letzter Suchstatus {r['last_search_status']}; unabhängige Fehler {len(r['independent_errors'])}.")
    lines += ['', 'Wiederherstellung bedeutet das vorherige Grundniveau einschließlich vorhandener Lücken, keine vollständige Deckung und keine rechtliche Freigabe.',
        'Der neue begrenzte Suchraum darf andere bis zu acht Dienste freigeben als das historische Experiment. Begonnene, kranke, Abruf- und ausdrücklich zugesagte Dienste bleiben geschützt.',
        'Kosten sind keine Arbeitgeber-/Reservevollkosten. Krankheitsberichte führen nominale und effektive Stunden getrennt.',
        '', 'Empfehlung: Historische, isolierte Streamlit-Vorschau nutzbar. Noch keine Aktivierung als produktive Standardvariante.',
        'Vor Aktivierung frische Suchqualität mit angeglichenen Kandidaten, Ankern, Nachbarschaftsbudgets und mehreren Seeds untersuchen.',
        'Für eine neue Zielwoche bestätigte Reserve- und Urlaubsgutschriften bereitstellen; die 57h werden nicht pauschal auf spätere Wochen kopiert.',
        'Prognosehorizont, echte Nachbarwochen, Qualifikations-/Bereitschaftsnachweise, Feiertage und individuelle Vertrags-/Regelfreigaben klären.',
        'Mengen-, Pflichtrollen- und Mindestlücken sowie Vertragsunterdeckungen bleiben ausgewiesene Freigabehindernisse.',
        '',f'Integrität: {len(baseline)} geschützte Daten-/Modell-/Berichts-/Experimentdateien unverändert. Produktive Datenbank unverändert.',
        'Kein Überschreiben der Original-Excel, keine Änderung historischer Schichtpläne oder Random-Forest-Modelle. Kein Commit, kein Push.',
        'Quellcode- und Testnachweise: INTEGRATION_VERIFICATION.json, full_suite_final.xml und docs/c10_integration.md.',
        'Isolierte Datenbank und Vergleich: run_final_30s/c10_test.sqlite und run_final_30s/comparison.json.',
        'Die Auswahl in Streamlit heißt C10 – isolierte Vorschau. Pfad zur Testdatenbank angeben und für diese Testwoche den historischen Replay ausdrücklich wählen.']
    with (HERE/'INTEGRATIONSBERICHT.txt').open('x',encoding='utf8') as f: f.write('\n'.join(lines)+'\n')
    write('DELIVERY_SHA256.json',{str(p.relative_to(HERE)):sha(p) for p in HERE.rglob('*') if p.is_file()})
    print(json.dumps(dict(tests=tests,failures=failures,protected_changed=changed,
        comparison=comparison,repairs=repairs,recommendation=summary['recommendation']),ensure_ascii=False),flush=True)


def read_json(text): return json.loads(text)

if __name__=='__main__': main()
