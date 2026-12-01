# Phase 5: systematische Evaluation

**Technische Versuchsanleitung, keine zusätzliche Hauptseite der Anwendung.**
Die normalen Bereiche und den Start beschreibt die [Projektanleitung](../README.md).
Vorhandene Evaluationen sind über **Daten & Personal → Datenqualität →
Evaluation und wissenschaftliche Nachweise öffnen** erreichbar. Die folgenden
Befehle erzeugen neue technische Messläufe und sind für die normale Nutzung
oder Installation nicht erforderlich.

Die Evaluation verwendet die bestehenden Funktionen und unveränderten Daten,
Modelle und Regeln. Sie trainiert nichts neu und schreibt ausschließlich in
einen **neuen** Laufordner unter `reports/phase5/`.

```powershell
# Im Projektordner:
$env:PYTHONHASHSEED='0'
.\.venv\Scripts\python.exe scripts/run_phase5.py --repeats 3 --output reports/phase5/mein_neuer_lauf
.\.venv\Scripts\python.exe scripts/measure_phase5_branches.py --output reports/phase5/mein_neuer_lauf
.\.venv\Scripts\python.exe scripts/diagnose_solver.py --output data/processed/phase5_checks --label full_1 --kind full --timeout 2400
.\.venv\Scripts\python.exe scripts/verify_phase5.py --output reports/phase5/mein_neuer_lauf --tests data/processed/phase5_checks/full_1
```

Die Laufordner und Testlabels müssen jeweils neu sein. Die überwachten Skripte
verhindern während des Laufs automatischen Standby und geben die Anforderung
anschließend frei; Energieplan und Bildschirm-Standby bleiben unverändert.

Verglichen werden:

- Random Forest mit Trainingsstand Ende August gegen den bestehenden
  Durchschnitt, getrennt für September und Oktober, je Filiale und insgesamt.
  Die im September gewählte Konfiguration bleibt unverändert; innerhalb eines
  Prognosemonats werden keine echten Zielwerte als Merkmale verfügbar gemacht.
- CP-SAT gegen Greedy auf derselben RF-Woche 16.–22.11.2026, mit demselben
  Kandidatenraum und denselben verbindlichen Personalregeln.
- Einfache Ersatzsuche gegen `stable_v2` auf dem gespeicherten Phase-3.2-Plan:
  M0001, M0136 und M0136/M0138/M0139 gleichzeitig.

Jeder Aufruf berechnet seine Greedy-Lösung frisch. CP-SAT-Zeiten enthalten diese
Startlösung; gemeinsame Vorbereitung und Export werden separat behandelt.
Es werden mindestens drei Wiederholungen mit wechselnder Methodenreihenfolge
ausgeführt. Alle Kennzahlen haben Einzelwerte und Zusammenfassungen mit Mittel,
Stichproben-Standardabweichung, Minimum und Maximum. Die gemeinsame Laufzeit
der vier Filialen wird nicht mehrfach als Filiallaufzeit ausgegeben.
Die ergänzende Einzelmessung führt beide Planer je Restaurant isoliert aus,
mit denselben lokalen Eingaben und jeweils eigenem frischen Startplan. Sie
liefert vergleichbare Filiallaufzeiten; diese werden getrennt vom gemeinsamen
Vier-Filialen-Aufruf interpretiert.

Jeder JSON-Plan wird nach dem Speichern erneut eingelesen und unabhängig
geprüft. Personalregelverstöße sind von offenen Betriebsanforderungen zu
unterscheiden: unbesetzte Stunden und Pflichtrollen verhindern weiterhin die
Freigabe. Alle Pläne haben `legally_released=false`.

`report.md` enthält die deutsche Interpretation, CSV-Dateien die Einzelwerte
und Zusammenfassungen, PNG-Dateien die Diagramme. Der Lauf vom 18.11.2026 steht
unter `reports/phase5/evaluation_20261118/`. In Streamlit zeigt die neue Ansicht
**Evaluation** ausschließlich abgeschlossene Messungen an und unterstützt den
Restaurantfilter. Ausfallszenarien bleiben als Gesamtszenarien sichtbar.

Die Untersuchung ist auf synthetische Bestellzahlen mit modelliertem Wachstum,
unvalidierte Produktivität und einen begrenzten Schichtvorlagenraum beschränkt.
Es fehlen reale Betriebsvalidierung und vollständige bestätigte Nachbarwochen.
Wiederholungen einer synthetischen Testperiode sind keine unabhängigen
Stichproben und kein statistischer Nachweis der Übertragbarkeit.
