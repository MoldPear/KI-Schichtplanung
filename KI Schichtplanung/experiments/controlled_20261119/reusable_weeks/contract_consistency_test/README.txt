Historischer Konsistenztest für angepasste Profile, 23.-29.11.2026

Diese technische Versuchsanleitung beschreibt einen gesonderten Testdatensatz,
keine aktuelle Auswahl in Streamlit. Die aktuelle Bedienung steht in
../../../../README.md; ältere Kennungen sind dort unter Technische Zuordnung erklärt.
Der Angepasste Personalbestand (173 Mitarbeitende) ist von diesem Versuch mit
50 zusätzlichen Testkräften zu unterscheiden. Dieser Versuch ist auch nicht
der Erweiterte Personalbestand (199 Mitarbeitende) der Anwendung.
Die folgenden Ergebnisse und Befehle sind historische Nachweise; sie wurden
bei der Dokumentationsprüfung nicht erneut ausgeführt.

Ergebnis: PASS unter ausdruecklich synthetischen Vereinbarungen, keine reale Vertragsauslegung.
173 Original-IDs plus 50 neue Testkraefte; 781.0 Zusatzstunden in der Woche, 6.0 Vorwochenstunden. Keine globale Minimalitaet bewiesen.

Konsistenter_Wochenplan.html: vollstaendiger Plan, Viertelstunden, Arbeitszeit-/Verguetungsledger und Ergebnis.
full_plan.json / independent_validation.json: exportierter und separat wieder eingelesener Plan sowie Audit.
all_173_audit.json: Einzelpruefung jeder Originalperson, inklusive Abwesenheiten, Verfuegbarkeit, Qualifikationen und Grenzen.
changes.json / release_agreements.json / semantics.json: genaue Szenarioveraenderungen und Bedeutung.
contract_payroll_ledger.json: reine Geldgarantie erfuellt keine Arbeitszeitpflicht, erzeugt keine Deckung.
173_capacity_test.json: Stundenrelaxation bei gehaltener Reserve; Reserveaktivierung nicht allein aus Stunden widerlegt. Keine allgemeine 173-Unmoeglichkeit behauptet.
fresh_search_result.json: damalige Suche mit angepassten Profilen, 1.029.205 neue Kandidaten, kein Referenzplan; Abbruch wegen harter Untergrenzen vor CP-Wochensuche.

Reproduktion mit Projekt-.venv-Python und Skripten im uebergeordneten Verzeichnis:
reconcile_contracts.py audit; repair; rebuild; complete (jeweils separates Argument)
build_full_test.phase2 und phase3 mit OUT auf diesen Szenarioordner gesetzt
validate_consistent_test.py; test_fresh_consistent.py; finalize_consistent_report.py

Quellen/Produktionskonfiguration unveraendert, Hashvergleich im Audit. Einziger damaliger produktiver Codefix: Ressourcen-Audit prueft bei check_contract auch unbeschaeftigte Personen; Integrationstests 20/20 bestanden.
