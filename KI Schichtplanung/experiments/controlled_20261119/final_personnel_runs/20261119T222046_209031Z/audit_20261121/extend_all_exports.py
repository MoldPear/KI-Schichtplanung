"""Verify a smaller personnel delta against all 16 stored C10 exports.

No new planning. Reuses the no-planner import guard from verify_only.
"""
from copy import deepcopy
from datetime import datetime, timezone
import math
import sys
import verify_only as v


def main():
    old_files = v.inventory(v.OUT)
    protected_before = v.rv.sc.protected()
    experiment_before = v.inventory(v.EXP, v.OUT)
    git_before = v.inventory(v.ROOT.parent/'.git')
    evidence = v.read(v.OUT/'PRUEFNACHWEIS.json')
    source = next((v.ROOT/'data/raw/Personaldaten').glob('Personalstammdaten*.xlsx'))
    tables = v.rv.source_tables(source)
    folder = v.RUN/'C10_reduced_confirmed'
    people = v.read(folder/'personnel.json')
    original_changes = v.read(folder/'changes_from_original.json')
    changes = deepcopy(original_changes)
    credits = v.read(folder/'leave_credits.json')
    held = v.read(folder/'held_reserve.json')
    exports = {}
    for path in folder.glob('*.json'):
        result = v.read(path)
        if isinstance(result, dict) and 'plan' in result:
            exports[path.stem] = result
    assert len(exports) == 16
    reductions = []
    for c in list(changes):
        if c.get('field') != 'flex_obergrenze_stunden':
            continue
        i = c['employee_id']
        maximum = max(sum(r['net_hours'] for r in result['plan']+result['remaining_reserve']
                          if r['employee_id'] == i)+credits[i]/60 for result in exports.values())
        proposed = max(c['old'], math.ceil(maximum*2-1e-9)/2)
        if proposed < c['new']:
            reductions.append(dict(employee_id=i, original=c['old'], measured=c['new'],
                                   reviewed=proposed, maximum_all_16_with_reserve_leave=maximum))
            people[i]['attributes']['flex_obergrenze_stunden'] = proposed
            if proposed == c['old']:
                changes.remove(c)
            else:
                c['new'] = proposed
    assert {r['employee_id'] for r in reductions} == {'M0018', 'M0079'}
    rows = v.rv.demand()
    replays = []
    for name, result in sorted(exports.items()):
        replay = deepcopy(result)
        base = floor = None
        if name.endswith(('_additions', '_bounded')):
            prefix = 'greedy_hybrid' if name.startswith('greedy_hybrid_') else 'cp_hybrid'
            base = exports[prefix]
            floor = base if name.endswith('_additions') else exports[name.rsplit('_', 1)[0]+'_additions']
        v.rv.check(replay, people, credits, rows, base=base, floor=floor)
        assert replay['metrics'] == result['metrics']
        assert replay.get('independent_repair') == result.get('independent_repair')
        replays.append(name)
    mapped, logical = v.rv.map_changes(tables, changes)
    updated, errors = v.rv.apply_cells(tables, mapped)
    assert not errors and not v.rv.same_people(v.rv.as_people(updated), people, tables)
    imported = v.rv.import_check(updated, source)
    assert not imported['quarantine'] and imported['employee_count'] == 173
    assert not [i for i in imported['issues'] if i['severity'] == 'error']
    assert len(changes) == 203 and len(mapped) == 954
    # Each retained whole change has a concrete blocker in this jointly reduced family.
    blockers = []
    for c in changes:
        i = c['employee_id']
        errors = v.rv.person_errors(v.rv.reverse(people[i], c), i, exports, credits)
        assert errors, ('No fixed-export justification', c)
        blockers.append(dict(employee_id=i, sheet=c['sheet'], field=c.get('field'),
                             action=c['action'], evidence=errors))
    integrity = dict(checked_at=datetime.now(timezone.utc).isoformat(),
        protected_changed=v.diffs(protected_before, v.rv.sc.protected()),
        preexisting_experiment_changed=v.diffs(experiment_before, v.inventory(v.EXP, v.OUT)),
        existing_audit_outputs_changed=v.diffs(old_files, v.inventory(v.OUT)),
        git_changed=v.diffs(git_before, v.inventory(v.ROOT.parent/'.git')))
    assert all(not integrity[k] for k in ['protected_changed', 'preexisting_experiment_changed',
                                         'existing_audit_outputs_changed', 'git_changed'])
    scope = ('Sufficient for all 16 existing C10 exports, including Greedy, CP, all stored illness repairs, '
             'unchanged leave credits and 57h held reserve. No guarantee for a new search or other weeks.')
    v.jwrite('C10_ALLE_EXPORTE_ANPASSUNGEN.json', dict(scope=scope,
        source_excel_sha256=v.sha(source), logical_changes=203, cell_count=954,
        changes=changes, cells=mapped, reductions=reductions,
        experiment_valid_from='2026-11-16',
        retained_sidecar_metadata_required=True,
        held_reserve_reference=str((folder/'held_reserve.json').relative_to(v.EXP)),
        held_reserve_sha256=v.sha(folder/'held_reserve.json'),
        leave_credits_reference=str((folder/'leave_credits.json').relative_to(v.EXP)),
        leave_credits_sha256=v.sha(folder/'leave_credits.json')))
    v.cwrite('C10_ALLE_EXPORTE_ANPASSUNGEN.csv', logical)
    v.cwrite('C10_ALLE_EXPORTE_ZELLEN_954.csv', mapped)
    v.jwrite('ALLE_EXPORTE_PRUEFUNG.json', dict(scope=scope, exports_passed=replays,
        all_metrics_and_repair_metrics_unchanged=True, full_import=imported,
        reductions=reductions, whole_change_necessity=blockers, integrity=integrity,
        no_new_planning=True, global_minimality_proven=False, new_search_guaranteed=False))
    text = '''ABSCHLUSS UND ERGÄNZUNG FÜR ALLE C10-EXPORTE

Primäre Übernahmeliste bei Erhalt aller gemessenen Vergleichspläne:
C10_ALLE_EXPORTE_ANPASSUNGEN.json/csv und C10_ALLE_EXPORTE_ZELLEN_954.csv.
203 logische Änderungen und 954 Zelländerungen gegenüber der ursprünglichen Personal-Excel.
Zusammensetzung: 30 Obergrenzen, 8 Nachtzusagen, 5 Wochenendzusagen,
16 Qualifikationen, 142 neue Verfügbarkeitszeilen und zwei Verfügbarkeitskorrekturen.

Gegenüber dem gemessenen C10-Snapshot mit 204 Änderungen/955 Zellen:
- M0018 bleibt auf der ursprünglichen Obergrenze 35h statt 35.5h.
- M0079 erhält 22.5h statt 23h, ursprünglich 18h.
Beide Kürzungen wurden gemeinsam gegen ALLE 16 vorhandenen C10-Exporte geprüft,
einschließlich Greedy, CP, Ausfallvertretungen, Urlaubsgutschriften und Reserve.
Alle bisherigen Kennzahlen der festen Exporte bleiben rechnerisch unverändert.
Jede verbleibende vollständige Änderung ist in dieser Kombination durch mindestens
einen festen Export oder eine Reserve begründet. Kein globales Minimum bewiesen.
Die Original-Excel wurde weder gespeichert noch verändert.
Kein neuer Suchlauf, keine Zusage gleicher Ergebnisse bei erneuter Optimierung.

Die stärkere Kürzung auf 201 Änderungen/952 Zellen aus GESAMTNACHWEIS.txt bleibt
eine separate Option NUR für die sieben gespeicherten CP-Pläne:
zusätzlich M0021 zurück auf 38h, M0099 Sonntag zurück auf 10:00,
M0022 auf 36.5h reduzieren. Diese stärkere Kürzung verletzt bestehende Greedy-Pläne.
Die 954- und 952-Zelllisten sind Alternativen. Niemals nacheinander anwenden.
Beide beziehen sich auf dieselbe unveränderte ursprüngliche Excel.

Weitere Ergebnisse und Grenzen im GESAMTNACHWEIS.txt und PRUEFNACHWEIS.json:
- 26 Zielpläne und insgesamt 134 Exporte aus elf Szenarien konsistent nachgerechnet.
- Die vorgefundene KeyError-Korrektur funktioniert; Bericht neu aus Exporten erzeugt.
- 955 ursprüngliche Zellen ohne doppelte Ziele, Konflikte, No-ops oder Importablehnungen.
- 56 Verfügbarkeitsüberschneidungen, darunter 16 enthaltene Intervallpaare, keine doppelte Kapazität.
- Veraltete lokale Planzählungen auch bei S0, S5 und T8: jeweils 10 statt 16.
  Zusammen mit der veralteten C10-Zählung vollständig im PRUEFNACHWEIS ausgewiesen.
- C10-Vertragsuntergrenzen: 77 Personen/325.5h Unterdeckung. C9: 73 Personen/294.5h.
  Diese weichen Untergrenzen bleiben ein zusätzlicher fachlicher Nachteil von C10.
- Keine Betriebsfreigabe: C10 158 und C9 154 Konflikte mit produktiver 1440-Minuten-Startregel.
- Excel bildet Gültigkeit ab 16.11.2026 und 57h Reserve nicht vollständig ab.
  Metadaten, held_reserve.json und leave_credits.json müssen separat erhalten bleiben.
- Qualifikationen und Bereitschaften sind hypothetische Annahmen, keine Schulungs-/Zusagebelege.

Empfehlung: C10 als mengenorientierte synthetische Basis mit 954-Zellliste vormerken,
wenn sämtliche vorhandenen Vergleichsexporte gültig bleiben sollen. C9 für Priorität
Pflichtrollen/Mindestbesetzung vorziehen. C10 hat mehr Mengenabdeckung, aber mehr
Küchen-/Mindestlücken und Vertragsunterdeckung. Warmstart und zusätzliche Suchzeit
schließen einen isolierten kausalen Nachweis zugunsten der C10-Personalbasis aus.

Vor endgültiger Übernahme: Zielregelprofil festlegen, nativen Import einer Excel-Kopie
mit Metadaten/Reserve prüfen, Nachbarwochen und Vertrags-/Schulungs-/Zusageannahmen
validieren. Reproduzierbarkeits-, Seed- und weitere Ausfalltests benötigen neue,
gesondert autorisierte Planungsläufe. Hier wurde keiner gestartet.
'''
    with (v.OUT/'ABSCHLUSS_ALLE_EXPORTE.txt').open('x', encoding='utf8') as f:
        f.write(text)
    v.jwrite('ABSCHLUSS_SHA256.json', {p.name: v.sha(p) for p in sorted(v.OUT.iterdir()) if p.is_file()})
    print('ABSCHLUSS IN DER KONSOLE', flush=True)
    print('Nachweis: 134 gespeicherte Exporte konsistent im Experimentprofil; alte Berichtsaussagen berichtigt, keine Produktivfreigabe.', flush=True)
    print('Excel-Liste: 955 ursprüngliche Zellen technisch gültig. Für alle 16 C10-Exporte reichen gemeinsam 203 Änderungen/954 Zellen.', flush=True)
    print('Entbehrlich: M0018-Erhöhung. Kürzbar: M0079 auf 22.5h. Alle festen Greedy-/CP-Kennzahlen und Reparaturen erneut geprüft.', flush=True)
    print('201 Änderungen/952 Zellen bleiben eine CP-only-Alternative und erhalten nicht alle Greedy-Exporte. Keine neue Suchgarantie.', flush=True)
    print('Bevorzugen: C10 mengenorientiert; C9 bei Vorrang Pflichtrollen/Mindestbesetzung. C10 hat zudem mehr Vertragsunterdeckung.', flush=True)
    print('Vor Übernahme: nativer Excel-Kopienimport mit Metadaten/Reserve, Zielprofil/1440-Minuten-Regel, Nachbarwochen, Verträge, Schulungen, Zusagen.', flush=True)
    print('Keine Originale/alten Ergebnisse/Git-Dateien geändert. Keine CP-SAT-/Greedy-Planung, kein Commit, kein Push.', flush=True)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
