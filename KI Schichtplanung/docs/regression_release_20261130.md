# Abschliessende Regression und Freigabe

**Datierter Testnachweis vom 30.11.2026, keine aktuelle Gesamtfreigabe.**
Testzahlen, Auslassungen und frühere Git-Aussagen gelten für den beschriebenen
Lauf. Sie wurden bei dieser Dokumentationsprüfung nicht erneut ermittelt.
Bedienung und einheitliche Szenarionamen: [Projektanleitung](../README.md).

Keine Aenderung an Modellen, Optimierungsalgorithmen, Regeln, Referenzplaenen oder Nutzerplaenen. Die Korrekturen dieses Nachlaufs betreffen Tests und Pruefdokumentation.

## Die zehn urspruenglichen Fehler

| Test | Ursache und aktuelle Pruefung |
|---|---|
| test_primary_manual_save_keeps_named_baseline_and_applied_change | Der vorige breite Lauf hatte die UI vor der letzten Meldungskorrektur geladen. Am aktuellen Stand bestanden, einschliesslich SQLite-Speicherung der angewendeten Aenderung. |
| test_ui_switching_search_strategy_invalidates_previous_result | Alte historische Ausgangsplanauswahl. Jetzt isolierten aktuellen Testplan mit gueltiger Eingaberevision verwenden; Strategiewechsel muss Ergebnis weiter ungueltig machen. Bestanden. |
| test_ui_can_simulate_both_modes_and_invalidates_old_results | Gleiche veraltete Ausgangsplanauswahl. Einzel-/Mehrfachausfall, Audits und Ergebnisreset bleiben geprueft. Bestanden. |
| test_modified_model_is_detected | Unvollstaendige Test-Fixture ohne neue Pflichtmanifeste; bereits korrigiert. Manipuliertes Modell wird weiterhin abgewiesen. Bestanden. |
| test_comparison_is_a_labelled_benchmark_not_a_current_plan | Historischer Vergleich ist nicht mehr Startseiten-Tabelle. Test prueft stattdessen, dass ohne passenden Plan keine aktuelle Abdeckung behauptet wird; bestaetigt Personalzahlen und rekonstruiert Abdeckung aus realen Referenz-Besetzungsdaten. Alte historische Prozentwerte unterscheiden sich von den aktuellen geprueften Archiven. Bestanden. |
| test_c10_third_workspace_fresh_plan_sickness_and_switching | Test erwartete bedingungslos Wiederherstellung eines Session-Ergebnisses. Die UI darf es nach Kontextpruefung verwerfen. Ein wiederhergestelltes Ergebnis muss zum Originalplan, zur Krankmeldung und zu den Kennzahlen passen; archiviertes Ergebnis bleibt erhalten. Echter Planungs-/Reparaturlauf bestand in 86,96 s. |
| test_no_raw_json_in_normal_planning_view | Erwartete einen eingeklappten Expertenbereich; dieser wurde auf Wunsch vollstaendig entfernt. Test verlangt jetzt dessen Abwesenheit. Bestanden. |
| test_repair_callback_exports_and_failure_retain_last_result | Alte historische Ausgangsplanauswahl. Jetzt isolierter aktueller Plan. Ergebnisreset, Fehlerfall und Erhalt des letzten erfolgreichen Ergebnisses bleiben geprueft. Bestanden. |
| test_reference_loader_matches_export_checksum_and_remembers_plan | Direkter technischer Loader hat Button Referenzplan laden; normale Planung nutzt Schnell-Demo laden. Mock muss den inzwischen verwendeten validierten Loader treffen. Pruefsumme, Export und Planuebergabe bleiben geprueft. Bestanden. |
| test_missing_optional_reference_files_show_an_explanation | Veraltete woertliche Meldungserwartung. Test verlangt weiterhin fehlenden Referenzplan und Hinweis auf neue Wochenplanung; kein stiller Solverstart. Bestanden. |

## Praesentationsablauf

`test_demo199_presentation_save_reopen_real_illness`: bestanden in 131,09 s. Echte UI-Schritte mit drei unterschiedlich benannten Kopien derselben Schnell-Demo, drei IDs und vollstaendiger Abdeckung; Plan 2 ausgewaehlt; echte Krankheits-Neuplanung gestartet und unabhaengig auditiert; Vorschlag gespeichert; neue AppTest-Sitzung gestartet und denselben Plan erneut geoeffnet. Isolierte SQLite-Dateien, keine persoenlichen Daten angefasst. AppTest ist kein Browser-End-to-End-Test und keine neue Betriebssysteminstallation.

Alle drei Szenarien bestehen ausserdem persistente Dreifach-Speicherung, Doppel-Klick-Deduplizierung, Wiedereroeffnung mit leerem Sitzungszustand und Isolation. Erweiterter Personalbestand (199 Mitarbeitende) bestaetigt 100 Prozent am vorhandenen Referenzplan; Ersatzdeckung wird nicht vorgegeben.

## Bewusst separat behandelte langsame Optimierungstests

Nicht im breiten Lauf: tests/test_dual_scenarios_e2e.py (drei lange Wochenoptimierungen), test_c10_streamlit.py::test_fresh_c10_plan_and_m0098_repair (historische Vollberechnung mit angepasstem Personalbestand), test_phase33.py::test_end_to_end_four_restaurants_full_week (weitere Vollwochenoptimierung). Der konkrete Szenariowechseltest mit angepasstem Personalbestand wurde separat wirklich ausgefuehrt und im breiten Lauf deshalb deselectiert. Tests wurden nicht geloescht oder per Code-Skip umgangen. Eingabevalidierung für angepasste Personalprofile ist Teil der breiten Suite.

## Clone und Git

Isolierte Kopie aus versionierten/nicht ignorierten Projektdateien: Datei-, Manifest-, Modell-, Daten- und Importpruefung erfolgreich. Keine persoenlichen SQLite-Dateien, Caches oder lokale Original-Importdatenbanken erforderlich. Getestet mit vorhandener separater Python-Umgebung; kein neuer Paketdownload und kein echter GitHub-Download. Start.bat und manuelle Startvoraussetzungen werden auch durch die Regression geprueft. GitHub synchronisiert keine persoenlich gespeicherten Plaene.


## Endergebnis

Breite Regression: **599 bestanden, 0 fehlgeschlagen, 0 per pytest skip uebersprungen, 3 gezielt deselectiert**, 898,04 Sekunden. Die drei langen Dual-Szenario-E2E-Faelle waren zusaetzlich nicht eingelesen. Von diesen sechs nicht im breiten Lauf ausgefuehrten Faellen bestand der konkrete Szenariowechseltest mit angepasstem Personalbestand separat. Somit bleiben **fuenf lang laufende Volloptimierungstests bewusst unausgefuehrt**.

Zusaetzlich bestanden der echte Fehlernachlauf mit angepasstem Personalbestand und der neue echte Präsentationsablauf mit erweitertem Personalbestand. Diese beiden sind nicht in den 599 enthalten: **601 unterschiedliche erfolgreich ausgefuehrte Faelle**, keine verbleibenden Testfehler. Wiederholte Einzelpruefungen werden nicht erneut addiert. Die spaeter ergaenzte unabhaengige Abdeckungsrechnung im Benchmarktest wurde ebenfalls separat bestanden.

**Freigabe: A. Bereit fuer GitHub.** Keine kritischen Fehler in den geprueften Ablaeufen. Verbleibende Pruefgrenzen: fuenf nicht wiederholte Volloptimierungen, kein Browser-End-to-End-Test, kein frischer Paketdownload und kein echter GitHub-Clone. Es wurde ein neuer AppTest-Sitzungszustand verwendet, kein kompletter Rechnerneustart. Die isolierte Projektkopie startet den echten Streamlit-Server mit Health-Status ok.
