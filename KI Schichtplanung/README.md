# KI-gestützte Personal- und Schichtplanung

**Drei getrennte Planungsszenarien in Streamlit** – Originalbestand mit 173,
angepasste C10-Personalversion mit 173 und erweitertes synthetisches Szenario mit
199 Mitarbeitenden. Das Dashboard erläutert die geprüften Referenzwerte
79,91 %, 90,56 % und 100 % für 23.–29.11.2026. Angepasstes C10 verwendet nur
seinen vorhandenen datierten Wochenkontext; Original173 und 199 behalten die
freie Wochenwahl. Alle drei bieten neue Planung und Krankheits-Neuplanung.
[Bedienung, Annahmen und End-to-End-Tests](docs/dual_scenarios.md).

Dieses Hochschulprojekt zeigt, wie vier Restaurants ihre Schichtplanung mit
Python unterstützen können. Es liest Bestellungen und Personaldaten ein,
prognostiziert die Nachfrage und erstellt daraus einen Vorschlag für einen
Wochenplan. Fehlende Besetzung wird sichtbar ausgewiesen.

Alle gelieferten Daten sind synthetisch, also künstlich erzeugt. Auch das
Nachfragewachstum ist ausdrücklich eine synthetische Annahme. Das Programm ist
ein Prototyp und erteilt keine fachliche oder rechtliche Einsatzfreigabe.

[Phase-5-Teststand](reports/phase5/evaluation_20261118/quality_assurance.json) ·
[Bisheriger Teststand](reports/test_results.md) ·
[Berichtsindex](reports/README.md) ·
[Begründung der Testwartung](docs/test_maintenance.md) ·
[Architektur](docs/architecture.md)

## Wie funktioniert die Planung?

1. **Import:** Excel-Dateien und historische PDF-Schichtpläne werden geprüft
   und in einer lokalen SQLite-Datenbank gespeichert. Die Rohdateien werden
   dabei nicht verändert.
2. **Random Forest:** Viele Entscheidungsbäume schätzen gemeinsam, wie viele
   Bestellungen eine Filiale in einem 4-Stunden-Fenster erhält. Das Modell nutzt
   Kalenderangaben, angenommene Öffnungszeiten und bereits bekannte Werte aus
   früheren Wochen. Es lernt Bestellzahlen, keinen optimalen Personalbedarf.
3. **Personalbedarf:** Eine getrennte Formel rechnet die prognostizierten
   Bestellungen in benötigte Mitarbeitende um. Standard sind hypothetische
   6 Bestellungen pro Mitarbeiterstunde, mindestens 2 Personen bei Öffnung
   und Aufrunden auf ganze Personen. Geschlossene Fenster erhalten Bedarf 0.
4. **CP-SAT:** Der Optimierer von Google OR-Tools sucht eine Kombination
   zulässiger Schichten. Er berücksichtigt unter anderem Verfügbarkeit,
   Qualifikationen, Verträge, Pausen und das hinterlegte Arbeitszeitprofil.
   Eine regelbasierte Greedy-Planung dient als Vergleich.

Wenn die Anforderungen nicht vollständig erfüllt werden können, wird ein
Teilplan mit Lücken ausgegeben. Das Programm lockert dafür keine Personalregeln.
Die Produktivität von 6 Bestellungen ist keine gemessene reale Leistung.

## Aktueller Datenstand

- 8.760 Bestellfenster, vier Filialen, 1.004.627 synthetische Bestellungen; November 2025: 76.506, Oktober 2026: 103.021.
- Personalstammdaten, 173 Personen, historische Schichtpläne und alle Konfigurationen einschließlich Phase 3.3 unverändert.
- SQLite-Import und beide RF-Modelle erneuert. Die gesicherte alte Excel-Version entspricht exakt dem früheren Importhash.
- Standardbedarf: 6 Bestellungen pro Mitarbeiterstunde und Mindestbesetzung 2. Hauptband 5–8, zusätzliche Sensitivität 9/10. Keine empirisch validierte Produktivität.

## Welche Rohdaten werden benötigt?

Die Dateien liegen lokal unter `data/raw/`:

| Unterordner oder Datei | Inhalt |
|---|---|
| `Bestelldaten/Synthetische_Bestellzahlen_4_Restaurants_12_Monate.xlsx` | Bestellungen von November 2025 bis Oktober 2026 und angenommene Öffnungszeiten. |
| `Personaldaten/Personalstammdaten_für_vier_Restaurants.xlsx` | Mitarbeitende, Verträge, Qualifikationen und Verfügbarkeiten. |
| `Schichtpläne 12 Monate/Schichtplaene_2025-11_bis_2026-10.xlsx` | Historische synthetische Schichten und U-Tage. |
| `Schichtplaene_12_Monate_PDF (2).zip` | PDF-Kontrollnachweise zu den historischen Schichtplänen. |

Excel ist die maßgebliche historische Schichtquelle. Dieselben Schichten in den
PDFs werden nicht noch einmal als zusätzliche Schichten gezählt. Historische
Pläne sind keine bestätigten Beispiele für eine optimale Besetzung.

Rohdaten, Datenbank, trainierte Modelle und vollständige Laufartefakte werden
nicht mit Git veröffentlicht. Ein Git-Clone allein enthält diese lokalen
Dateien daher nicht. Sie müssen aus dem bereitgestellten Datenbestand ergänzt
werden. Die Quellen werden weder erfunden noch zum Bestehen der Tests verändert.

## Modell und Bedarf

| split | model | mae | rmse |
|---|---|---|---|
| validation | random_forest | 12.956 | 19.470 |
| validation | historical_mean | 18.319 | 25.317 |
| test | random_forest | 10.404 | 15.344 |
| test | historical_mean | 25.134 | 32.918 |

Diese gespeicherten Kennzahlen stammen aus dem Neutraining mit den angepassten
Bestellzahlen. MAE ist der mittlere absolute Fehler. RMSE gewichtet große Fehler
stärker. Beide Werte zählen Bestellungen pro Filiale und 4-Stunden-Fenster;
kleinere Werte sind besser. `historical_mean` ist die Durchschnitts-Baseline.

Trainiert wird bis August 2026. September dient zur Auswahl der Einstellungen,
Oktober zur abschließenden Bewertung. Die Auswertung ist zeitlich getrennt;
zukünftige Ist-Bestellungen werden nicht als Trainingsmerkmale verwendet.
Innerhalb eines Prognosemonats werden unbekannte frühere Werte durch eigene
Prognosen ersetzt, nicht durch später eingetroffene Istwerte.

Erst danach wird ein separates Betriebsmodell mit Daten bis 31.10.2026 trainiert.
Sein Prognosestichtag ist 01.11.2026, der Horizont beträgt höchstens 31 Tage.
Der beobachtete Vorteil des Random Forest gilt für dieses synthetische Szenario.

Zielwoche 16.–22.11.2026: 4198 Netto-Bedarfsstunden. CP-SAT deckt 69.90%; 1263.50 Stunden bleiben offen. Status PARTIAL_NOT_RELEASABLE; keine rechtliche Freigabe. [Planungsbericht](reports/phase3_2/planning_report.md), [Wochenplan](reports/phase3_2/cp_sat/plan.xlsx), [Lücken](reports/phase3_2/uncovered_intervals.csv).

Phase 3.3 verwendet dieselben zusätzlichen synthetischen Tagesöffnungs-/Verfügbarkeitsannahmen wie zuvor: COMPLETE, Deckung 100.00%. [Referenzbericht](reports/phase3_3/planning_report.md). Dieser separate Test belegt keine Deckung unter ursprünglichen Betriebsannahmen.

Der jeweils aktuelle Teststand steht unter [reports/test_results.md](reports/test_results.md).
Ältere Berichte mit sechs fehlgeschlagenen Tests dokumentieren den Stand vor der
begründeten Testwartung. Die Programmverfahren und Planungsannahmen wurden dabei
nicht verändert.

## Ordnerstruktur

```text
KI Schichtplanung/
├── app.py                 Start der Oberfläche
├── pyproject.toml         Paket, Abhängigkeiten und Testeinstellungen
├── requirements-lock.txt  Gespeicherte genaue Paketversionen
├── .streamlit/            Einstellungen der Oberfläche
├── config/                Regelprofile und separate Szenarioannahmen
├── src/restaurant_planning/
│   ├── importers/         Excel- und PDF-Import
│   ├── forecasting/       Nachfrageprognose und Modellbewertung
│   ├── optimization/      CP-SAT, Vergleichsplanung und Nachprüfung
│   ├── analysis/          Stunden- und Sensitivitätsanalysen
│   ├── models/            Fachliche Zeitverarbeitung, keine ML-Dateien
│   └── ui/                Streamlit-Ansichten
├── tests/                 Automatische Prüfungen
├── scripts/               Start- und Auswertungsskripte
├── docs/                  Architektur und Wartungsnachweise
├── data/raw/              Unveränderte lokale Quellen
├── data/interim/          Entpackte PDFs und Zwischenstände
├── data/processed/        Lokale SQLite-Datenbank
├── data/backups/          Gesicherte frühere Stände
├── models/                Trainierte Random-Forest-Dateien
└── reports/               Ausgaben, Berichte und aktueller Teststand
```

`__init__.py` gehört zum Paketaufbau. Einige dieser kleinen Dateien enthalten
zusätzlich Schnittstellen und Datenprüfungen; sie sind keine Caches.

## Programm starten

Die Befehle werden in PowerShell im Ordner `KI Schichtplanung` ausgeführt.
Das Projekt benötigt Python ab Version 3.11; der vorhandene Stand wurde mit
Python 3.12 ausgeführt.

Falls noch keine Umgebung vorhanden ist:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
```

Die letzte Zeile installiert das eigene Projekt und seine Testabhängigkeiten.
Sie erneuert auch die automatisch erzeugten Paketmetadaten. Die vorhandene
Umgebung muss für den normalen Start nicht neu installiert werden.

Wenn die lokale Datenbank und die Modelle bereits vorhanden sind:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Anschließend die angezeigte lokale Adresse öffnen, normalerweise
`http://127.0.0.1:8501`. Alternativ startet `scripts/start_app.ps1` die Oberfläche.
Beenden: `Strg+C` im Startterminal.

## Daten und Ergebnisse neu erzeugen

Vor einem erneuten Import oder Neutraining die bisherigen lokalen Ergebnisse
sichern. Die folgenden Befehle erzeugen Dateien neu und können aktive Ergebnisse
ersetzen; sie sind für den normalen Programmstart nicht erforderlich.

```powershell
.\.venv\Scripts\python.exe -m restaurant_planning.pipeline
.\.venv\Scripts\python.exe -m restaurant_planning.forecasting.training
.\.venv\Scripts\python.exe -m restaurant_planning.analysis.staffing
.\.venv\Scripts\python.exe -m restaurant_planning.analysis.capacity_sensitivity
.\.venv\Scripts\python.exe scripts/run_phase32.py
.\.venv\Scripts\python.exe -m restaurant_planning.optimization.reference33
```

Die beiden November-Planungsläufe sind dokumentierte, zeitlich eingefrorene
Szenarien. Sie sind keine laufend aktualisierte reale Einsatzplanung.
Phase 3.3 verwendet zusätzliche hypothetische Tagesöffnungen und Verfügbarkeiten;
ihre Deckung darf nicht mit Phase 3.2 unter gleichen Bedingungen gleichgesetzt werden.

`scripts/refresh_demand.py` und `scripts/report_demand_refresh.py` dokumentieren
den einmaligen Bestelldatenaustausch. Sie sind keine allgemeinen Startbefehle.
Die darin gespeicherten alten Test-Prüfsummen bleiben historische Nachweise;
nach der autorisierten Testwartung darf dieser alte Austauschbericht nicht
einfach über den aktuellen Stand neu geschrieben werden.

## Tests ausführen

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Mit einem getrennten maschinenlesbaren Ergebnis:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=data/processed/manual_test_run_01.xml
```

Für die XML-Ausgabe einen noch nicht verwendeten Dateinamen wählen, damit alte
Nachweise erhalten bleiben. Die vollständige Testsuite enthält auch Integrationstests. Sie benötigt den
lokalen Rohdatenbestand, die importierte Datenbank, beide Modelle, die aktuellen
Auswertungsdateien und die historischen Phase-3-/Austauschnachweise einschließlich
des alten Bestell-Backups. Fehlende Dateien sind eine fehlende Voraussetzung,
kein Anlass, Testerwartungen zu lockern oder neue Personaldaten zu erfinden.

Geprüft werden unter anderem Importqualität, Zeitumstellungen, fehlende Werte,
unzulässige zukünftige Informationen, Bedarfsformeln, Personalregeln,
Planexporte, die Oberfläche und die Git-Ausschlussregeln.

Für nachvollziehbare Solverprüfungen auf Windows steht zusätzlich ein Runner
bereit. Er verhindert während des Laufs automatischen Standby, protokolliert
Solverstatus und Laufzeiten und stellt den vorherigen Zustand anschließend wieder her:

```powershell
.\.venv\Scripts\python.exe scripts/diagnose_solver.py --output data/processed/solver_checks --label full_1 --kind full
```

Für jede weitere Messung einen neuen Namen verwenden. Vorhandene Ergebnisse
werden nicht überschrieben. Die [F04-Untersuchung](docs/f04_solver_diagnosis.md)
erklärt den früheren Standby-Ausreißer und die sechs erfolgreichen Wiederholungen.
Der [damalige Teststand vor Phase 4](reports/test_results.md) enthält zwei vollständige Läufe
mit jeweils 221 bestandenen Tests. Der Runner verändert keine Solverbudgets.

## Neu: Ersatz bei Krankheit (Phase 4)

In der Streamlit-Seitenleiste **Ausfall-Neuplanung** öffnen und einen bestehenden
Plan laden. Einzelne oder mehrere Krankheitsausfälle können mit genauem Zeitraum
simuliert werden. Begonnene, abgeschlossene und ausdrücklich zugesagte Dienste
bleiben geschützt. CP-SAT sucht möglichst passenden Ersatz und wird mit einer
einfachen Methode ohne Solver verglichen. Ursprüngliche und zusätzliche Lücken
werden getrennt ausgewiesen; ein Teilplan erhält keine Betriebsfreigabe.

Die beiden reproduzierbaren Standardszenarien mit aktuellen Daten starten mit:

```powershell
.\.venv\Scripts\python.exe scripts/run_phase4.py
```

Ergebnisse landen in einem neuen Unterordner von `reports/phase4/`. Alte Pläne,
Rohdaten, Modelle und Regeldateien bleiben erhalten. Vollständiger bestätigter
Nachbarwochen-Kontext fehlt weiterhin; bekannte Randdienste werden geprüft.
[Bedienung, Annahmen, Kennzahlen und Tests](docs/phase4.md).
Der abschließende Phase-4-Gesamtlauf besteht mit **254 Tests**;
[Testnachweis und verbleibende Grenzen](reports/phase4/validated_20261113/test_results.md).

Die Ausfall-Neuplanung verwendet seit 16.11.2026 die verbesserte Suche
`stable_v2`: Ausfalllücken und möglichst wenige Änderungen werden von Beginn an
gemeinsam priorisiert, innerhalb eines gemeinsamen 30-Sekunden-Solverbudgets.
Die bisherige Variante bleibt als `legacy_v1` in Oberfläche, API und mit
`scripts/run_phase4.py --strategy legacy_v1` reproduzierbar auswählbar.
[Suchstrategie, Vergleichsmessungen und aktuelle Prüfungen](docs/phase4_search_strategy.md).
Die oben verlinkten 254 Tests dokumentieren den unverändert erhaltenen Stand vom 13.11.
Der neue vollständige Lauf besteht mit **264 Tests**; bestehende Tests wurden
nicht geändert. [Aktueller Test- und Integritätsnachweis](reports/phase4/search_comparison_20261116/test_results.md).

## Phase 5: Evaluation

Die Ansicht **Evaluation** vergleicht Random Forest mit Durchschnitt, CP-SAT
mit Greedy sowie die Ersatzsuche bei M0001, M0136 und drei Ausfällen mit
`stable_v2`. Die Messungen verwenden mindestens drei Wiederholungen, dieselben
Eingaben und Regeln sowie unabhängige Exportprüfungen. Bestehende Daten,
Modelle und Berichte bleiben erhalten.
[Protokoll und Reproduktion](docs/phase5.md) ·
[Evaluationsbericht](reports/phase5/evaluation_20261118/report.md).

## Was gehört in Git?

Quellcode, Konfigurationen, Tests, Skripte und Dokumentation können versioniert
werden. Lokale Rohdaten, Datenbank, Modelle, generierte Berichte, vollständige
Backups, Caches und Geheimnisdateien werden ausgeschlossen. Unter `reports/`
bleiben die bewusst gepflegten Dateien `README.md` und `test_results.md` sichtbar.

Bereits früher erfasste Dateien werden durch eine `.gitignore` nicht automatisch
aus der Versionsverwaltung genommen. Ein Entfernen aus dem Git-Index lässt die
lokalen Dateien und die alte Git-Historie bestehen. Ein Commit ist ein eigener,
ausdrücklich freizugebender Schritt.

## Quellen, Struktur und Grenzen

`data/raw` enthält ausschließlich aktive Quellen: synthetische Bestellzahlen, Personalstammdaten sowie historische Excel-/PDF-Schichtpläne. Excel bleibt die maßgebliche historische Planquelle; PDF-Nachweise werden nicht als zusätzliche Schichten gezählt. Backups liegen außerhalb des Raw-Verzeichnisses. `data/processed/planning.sqlite`, `models`, `reports`, `src/restaurant_planning`, `tests` und `config` bilden Datenbank, Modelle, Ergebnisse, Implementierung, Prüfungen und Konfiguration ab. [Architektur](docs/architecture.md).

Historische Planbesetzung ist kein optimales Personalbedarfslabel. 15 Schicht/U-Überschneidungen, 19 DST-Fälle und drei überlappende Abwesenheitseinträge bleiben unverändert dokumentiert. Pausenpositionen, reale Produktivität und individuelle rechtliche Betriebsfreigaben fehlen weiterhin. Phase 4 ergänzt die synthetische Ausfallsimulation; sie ist keine reale Betriebsfreigabe.

## Frühere Ergebnisse

Die frühere README und sämtliche bisherigen Ergebnisse liegen unter `data/backups/demand_refresh_20261113T152528513771Z`. Alte Phase-3-Berichte sind historische, veraltete Referenzen und tragen einen entsprechenden Hinweis. Die früheren Modellkennzahlen, 3.149 Bedarfsstunden und 82,09 % Deckung gelten nicht für die neue Nachfragebasis.
