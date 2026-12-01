# Kontrollierte Integration angepasster Personalprofile

**Historischer technischer Integrationsbericht.** Die hier dokumentierte
isolierte Vorschau und ihre Woche 16.–22.11.2026 sind kein Menüpunkt der
heutigen normalen Oberfläche. Die reguläre Auswahl heißt in dieser Anleitung
**Angepasster Personalbestand (173 Mitarbeitende)** und ist an den gesonderten,
geprüften Wochenkontext für 23.–29.11.2026 gebunden. Aktuelle Bedienung und
[technische Zuordnung](../README.md#technische-zuordnung) stehen in der
[Projektanleitung](../README.md). Die folgenden Architektur- und Versuchsdaten
bleiben historische Nachweise; sie aktivieren keine neue Personalversion.

## Architektur

- `personnel_basis.import_c10`: nativer Import der geprüften Excel und ihrer
  Metadaten in einen neuen Datenbankklon. Die ursprünglichen Mitarbeitenden,
  Historie und Bestellungen bleiben darin unverändert. `personnel_versions`
  enthält die neue vollständige Personalversion mit denselben 173 IDs.
- `load_employees(database, as_of=...)`: vor 16.11.2026 ursprüngliche Profile, danach die damaligen angepassten Profile. Historische Regeln werden nicht rückwirkend überschrieben.
- Metadaten ergänzen die zeilenbezogene Gültigkeit von Qualifikationen und
  Verfügbarkeiten. Neue Sonntagsfenster werden vor dem Gültigkeitsbeginn nicht
  als Übertrag aus der Vorwoche verwendet.
- `c10_rules`: separates CP-SAT-Regelprofil ohne zusätzliche Startsperre,
  weiterhin 11h Erwachsenenruhe, 8h Tagesgrenze, 48h Projektwochengrenze,
  Pausen, volle Schultagssperren, Abrufverträge und individuelle Obergrenzen.
  Der konservative 35h-Ersatzruheblock enthält einen vollständigen Werktag
  und darf bis zu 11h vor dessen Mitternacht beginnen.
- `c10_audit`: vom CP-Modell getrennte Ressourcen- und Viertelstundenprüfung.
  Statische Zulässigkeit verwendet weiterhin den zentralen Personalfilter.
- `role_refinement`: ausschließliche Rollenänderung bei unveränderter Person,
  Filiale, Dienstzeit, Pause, Nettozeit und Reserve. Keine neue Pflichtrollenlücke
  in einer einzelnen Viertelstunde. Ein Zeitlimit erhält den gültigen Startplan.
- Reserve ist ein gebuchtes Zeit-/Ruhebudget. Sie zählt im Grundplan nicht zur
  Besetzung. Aktivierung bei Ausfall zählt denselben Dienst genau einmal.
  Urlaubsgutschriften verbrauchen ebenfalls das Wochenbudget.
- Vertretung mit angepassten Personalprofilen: zuerst Ergänzungen, danach höchstens zwei zeitlich begrenzte
  Änderungen aus höchstens acht geeigneten Grunddiensten. Begonnene, geschützte,
  erkrankte und Abrufdienste bleiben erhalten. Krankheitszeit deckt keinen Bedarf.
  Jede Viertelstunde und Pflichtrolle erhält mindestens das Niveau des geprüften
  Ergänzungsplans. Ergebnisse durchlaufen die unabhängige Neuplanungsprüfung.

## Isoliert prüfen

Mit der vorhandenen Projektumgebung, beispielsweise:

```powershell
.venv/Scripts/python.exe -B scripts/verify_c10_integration.py `
  --output experiments/controlled_20261119/integration_20261121/neuer_lauf `
  --seconds 30 --repair-seconds 15
```

Das Zielverzeichnis muss neu sein. Der Lauf importiert die fertige
Excel-Datei mit angepassten Personalprofilen mit 203 logischen Änderungen/954 Zellen, erstellt eine separate
Testdatenbank, misst einen frischen Lauf und eine ausdrücklich mit dem alten
bestehenden Plan mit angepassten Personalprofilen gestartete Bestätigung. Beide Vergleiche haben unterschiedliche
Suchhistorien. Es folgen die drei Ausfälle M0001, M0136 und
M0136/M0138/M0139, jeweils Mittwoch 12:00 bis Donnerstag 12:00, Meldung 10:00.

Die vollständige Testsuite läuft mit `pytest`; Ergebnisse gehören in einen
neuen Experimentordner. Originale, Modelle, produktive Datenbank und bestehende
Versuchsexporte werden nicht überschrieben. Die Anwendung trainiert hierbei
keinen neuen Random Forest.

## Grenzen vor einer Aktivierung

Die 57h-Reserve und die Urlaubsgutschriften wurden ausschließlich für
16.–22.11.2026 bestätigt. Eine andere Woche benötigt einen neuen bestätigten
Reserve-/Urlaubskontext. Der Import verweigert die Nutzung derselben Buchungen
für spätere Wochen. Ein alter RF-Modellhorizont wird nicht künstlich verlängert.

Der Angepasste Personalbestand (173 Mitarbeitende) bleibt synthetisch und unvollständig. Schulungen, Bereitschaften,
Nachbarwochen, externe Arbeit, Feiertage und individuelle Freigaben sind nicht
belegt. Ein reproduzierter Experimentwert ist weder ein globaler
Optimalitätsnachweis noch eine Betriebsfreigabe. Eine Aktivierung erfordert
gesonderte Bestätigung und eine ausdrückliche Entscheidung über die Zielwoche.

Rechtsquellen des unverändert konservativen Standardprofils:
[Arbeitszeit](https://www.gesetze-im-internet.de/arbzg/__3.html),
[Pausen](https://www.gesetze-im-internet.de/arbzg/__4.html),
[Ruhezeit](https://www.gesetze-im-internet.de/arbzg/__5.html),
[Ersatzruhetag](https://www.gesetze-im-internet.de/arbzg/__11.html).
Die Wochenbegrenzung und die Ersatzruhe innerhalb derselben Woche sind
zusätzliche Projektgrenzen; die Implementierung erteilt keine Rechtsfreigabe.
