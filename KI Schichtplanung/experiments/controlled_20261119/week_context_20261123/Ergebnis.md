# Angepasster Personalbestand (173 Mitarbeitende): historischer Wochentest für 23.–29.11.2026

Dies ist ein datierter technischer Versuch, keine aktuelle Bedienungsanleitung.
Aussagen über damals fehlenden Wochenkontext gelten für diesen Prüfstand.
Aktuelle unterstützte Eingaben, Installation und Bedienung stehen in der
[Projektanleitung](../../../README.md); ältere Kürzel sind unter
[Technische Zuordnung](../../../README.md#technische-zuordnung) erläutert.

Der isolierte Plan deckt 3.816 von 4.214 benötigten Personalstunden. Der Vergleich verwendet jeweils Seed 53, drei frische Startlösungen, 60 Sekunden iterativen Neuaufbau und 40 Sekunden CP-SAT über vier Filialen, ergänzt durch die sichere Rollenoptimierung. In Woche zwei übernahm CP-SAT in allen vier Filialen den frisch erreichten Startwert.

| Woche | Deckung | Personal offen | Kasse offen | Küche offen | Mindestbesetzung offen |
|---|---:|---:|---:|---:|---:|
| 16.–22.11. | 91,14 % | 372 h | 10,5 h | 11,5 h | 12,5 h |
| 23.–29.11. | 90,56 % | 398 h | 18,5 h | 10 h | 15,5 h |

Das frühere Mittel der ersten Woche über drei Seeds beträgt 91,03 %. Für Woche zwei liegt ein Lauf vor. Mengen-, Mindest- und Rollenlücken können dieselben Zeitfenster betreffen.

**Daten und Annahmen.** Der bisherige Lader koppelt die Datierung des Personalsnapshots an die Gültigkeit seiner Reserve und Urlaubsgutschriften. Für Woche zwei fehlen bestätigte, datierte Reservebuchungen und Zeitgutschriften je ID. Die versionierten Stammdaten und die Prognose für alle vier Filialen stehen zur Verfügung. Der Test verwendet dieselben 173 IDs, Verträge, datierten Qualifikationen, Verfügbarkeiten und Abwesenheiten. Genehmigte Abwesenheiten sperren den betroffenen Zeitraum über die bestehende Eignungsprüfung.

Die synthetische Zeitgutschrift verwendet pro genehmigtem Urlaubs- oder Fortbildungstag ein Fünftel der Wochenvertragszeit, höchstens die Wochenvertragszeit, gerundet auf Viertelstunden je Person. Auch Wochenendtage zählen unter dieser Annahme. Überlappende Einträge zählen einmal. Daraus ergeben sich 110,25 Stunden bei zehn Personen. Für alle anderen IDs ist die Testgutschrift explizit null. Für den Vergleich wurde das Reserveprofil der Vorwoche um sieben Tage versetzt und erneut mit zulässigen Kandidaten besetzt. Die 12 synthetischen Zusagen ergeben 57 Stunden. Diese belegen Zeitbudgets und Ruhezeiten. Die Grunddeckung entsteht ausschließlich aus eingeplanten Diensten.

**Wochenübergänge.** Als synthetisch feststehende Vorwoche dient der gespeicherte Wochenplan mit Seed 53, ergänzt um dessen Reserve. Aus 595 Diensten und zwölf Reservebuchungen ergaben sich 1.488 ausgeschlossene Kandidaten. Die Vorwoche lieferte ausschließlich Randbedingungen. Nach dem Export wurden sämtliche 597 neuen Dienste samt aktueller Reserve gegen alle bekannten Vorwochenbuchungen derselben Person auf Kompatibilität geprüft. Das unabhängige Ressourcenaudit fand im modellierten Kontext keine Personalregelverletzungen. Die Deckung wurde je Viertelstunde aus den exportierten Diensten rekonstruiert. Die historischen Daten der Testdatenbank reichen bis 31.10.2026. Sowohl die tatsächlichen Novemberdienste als auch die Dienste ab 30.11. sind unbestätigt. Der Übergang zur Folgewoche bleibt ungeprüft.

**Technischer Adapter für isolierte Wochenversuche.** `weekly_input.prepare_week` akzeptiert den Montag, den Planungshorizont des vorhandenen Modells, die effektive Personalversion über eine separate Datenbank mit angepassten Profilen, die Filialen, den Meldestand, eine datierte JSON-Datei und bekannte Nachbardienste. Der Prognosehorizont wird vom vorhandenen Planungsdienst geprüft. Als Beispiel dient `week_context.json`. Reserven werden als Planzeilen mit ID, Filiale, Rolle, Anfang, Ende und Pausen eingelesen. Gutschriften müssen für alle IDs vorliegen. Ein abweichendes Wochendatum wird abgewiesen. Der Adapter ist für isolierte Einzelprozess-Tests gedacht und hebt die Wochenbindung der normalen Oberfläche nicht auf. Überlappende Randdienste, die eine Aufteilung auf beide Wochen erfordern, weist er ausdrücklich zurück.

Für den Regelbetrieb braucht es einen Wochenkontext unabhängig von der Version der Stammdaten. Ein Import sollte datierte Zusagen aus der Reserveplanung, genehmigte Zeitgutschriften aus der Personalverwaltung und freigegebene Nachbarpläne samt Reserve und tatsächlichen Überträgen zusammenführen. Jede Quelle braucht Version, Gültigkeit und Bestätigungsstand pro Filiale. Ein bestätigter Nullwert muss von fehlenden Angaben unterscheidbar sein. Für offene Wochenübergänge ist eine spätere erneute Prüfung erforderlich. Außerhalb des vorhandenen Prognosehorizonts ist außerdem eine gültige neue Bedarfsprognose nötig.

Damit gibt es einen wiederverwendbaren Testzugang und zwei messbare Wochen. Für eine automatische Standardplanung fehlen insbesondere die laufende Datenversorgung und vollständige Randprüfung. Die beiden synthetischen Wochen sind dafür kein Freigabenachweis.
