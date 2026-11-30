# Demo199: unabhängige Prüfung des Krankheitsfalls vom 23.11.2026

## Ergebnis

Der gespeicherte Demo199-Wochenplan für den 23.–29.11.2026 wurde gegen die aktuellen Eingaben, die gespeicherten Abdeckungsdaten und die verbindlichen Personalregeln geprüft. Der gezielte Krankheitslauf für Philipp Novak (Restaurant Nord, Küche, 15:30–23:00 Uhr; Pause 18:30–19:00 Uhr) wurde anschließend mit der bestehenden Neuplanungsfunktion berechnet und unabhängig auditiert.

- Ausgangsbedarf: 4.214 Personalstunden; 4.214 gedeckt.
- Ohne Ersatz: 0,50 Personalstunden offen, Montag 19:30–20:00 Uhr. In diesen zwei Viertelstunden lagen 9 statt 10 benötigter Mitarbeitender. Es entstand dabei keine Kassen-, Küchen- oder Mindestbesetzungslücke.
- Küche: Die Küchenrollenanforderung wurde in allen 30 Viertelstunden von 15:30 bis 23:00 Uhr auch nach Abzug von Philipp erfüllt. Die kleinste gleichzeitig gezählte Küchenbesetzung sank von 6 auf 5.
- Neuplanung: 4.214 von 4.214 Personalstunden gedeckt (100 %), keine zusätzlichen Rollen- oder Mindestbesetzungslücken und keine Personalregelverstöße. Die unabhängige Prüfung meldete keine Fehler.
- Es wurde keine neue Ersatzperson eingeplant. Tessa Freitag blieb auf ihrer Getränkerolle. Im tatsächlich geprüften Ergebnis wurde ihr Dienst von 15:30–23:00 Uhr auf 17:30–23:00 Uhr verkürzt; die Pause verschob sich von 19:30–20:00 Uhr auf 20:30–21:00 Uhr. Dadurch deckt sie die beiden zuvor offenen Viertelstunden ab. Die Nettoarbeitszeit sank um zwei Stunden, die ausgewiesenen Wochenkosten um 31 €.

Die Aufgabenbeschreibung nennt als Nachher-Dienst für Tessa 17:00–22:00 Uhr ohne Pause. Dieser Dienst entspricht nicht dem hier erneut berechneten Ergebnis. Die Anwendung zeigt daher den tatsächlich erzeugten Vorschlag samt Pausenänderung und behauptet keine neue Ersatzkraft.

Die 100 % beziehen sich auf die im synthetischen Demo199-Szenario implementierte Nachfrage-, Rollen-, Mindestbesetzungs- und Personalregelprüfung. Der Plan bleibt ein unbestätigter Vorschlag; der Wochenkontext enthält keine vollständig bestätigten Nachbarwochen, daher ist dies keine betriebliche Freigabe.

## Prüfweg

1. Gespeicherten Wochenlauf gegen Szenario, Planwoche, Personalbestand, Nachfrage, Regeln, Abdeckungszeilen und Kennzahlen validiert.
2. Fehlende Stunden nach dem Ausfall aus den gespeicherten Diensten unabhängig je Viertelstunde neu berechnet.
3. Bestehende Krankheits-Neuplanung einmalig für den konkreten Fall ausgeführt.
4. Ergebnis gegen Personalregeln, Abdeckung und Küchenrolle unabhängig auditiert.

Die archivierte Demo199-Wochendatei `data/processed/saved_plans/demo199_2026-11-23.pkl` (SHA-256 `aa1425ade401354c8c3a358c22eb99b217a8f7b8274930359cd17af0b0e0ca62`) ist die Eingabe für die Schnell-Demo. Sie bleibt ein eigener gespeicherter Lauf und wird nicht als Original173-/C10-Referenzplan typisiert. Die Datei ist durch die `.gitignore`-Ausnahme nicht ausgeschlossen; da kein Commit/Push erstellt wurde, muss sie für einen späteren Klon noch in einen Commit aufgenommen werden.
