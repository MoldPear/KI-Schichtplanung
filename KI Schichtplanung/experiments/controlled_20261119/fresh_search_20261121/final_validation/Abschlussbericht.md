# Historische Abschlussvalidierung: Angepasster Personalbestand (173 Mitarbeitende)

Dieser Bericht beschreibt den damaligen isolierten Versuch, keine aktuelle
Streamlit-Bedienung. Insbesondere bezieht sich die unten noch fehlende Bestätigung
der zweiten Woche auf diesen Prüfzeitpunkt. Für die heute unterstützte Woche,
Installation und Bedienung gilt die [Projektanleitung](../../../../README.md).
Ältere Kürzel sind dort unter [Technische Zuordnung](../../../../README.md#technische-zuordnung)
erklärt. Messwerte und technische Dateinamen bleiben historische Nachweise.

Die Standardaktivierung bleibt zurückgestellt. Für die zweite Woche fehlt ein bestätigter Wochenkontext. In der geprüften Woche bleiben Mindest- und Rollenlücken.

| Woche 16.–22.11.2026 | Seed | Deckung | Offen (h) | Kasse (h) | Küche (h) | Mindestbesetzung (h) |
|---|---:|---:|---:|---:|---:|---:|
| Neuaufbau und CP-Rollenoptimierung | 53 | 91.043 % | 376.0 | 10.5 | 11.5 | 13.0 |
| Neuaufbau und CP-Rollenoptimierung | 71 | 90.972 % | 379.0 | 10.5 | 11.5 | 10.5 |
| Neuaufbau und CP-Rollenoptimierung | 89 | 90.996 % | 378.0 | 8.5 | 11.0 | 12.5 |
| Neuaufbau, CP-Wochenmodell und CP-Rollenoptimierung | 53 | 91.139 % | 372.0 | 10.5 | 11.5 | 12.5 |
| Neuaufbau, CP-Wochenmodell und CP-Rollenoptimierung | 71 | 90.948 % | 380.0 | 10.5 | 11.5 | 10.5 |
| Neuaufbau, CP-Wochenmodell und CP-Rollenoptimierung | 89 | 90.996 % | 378.0 | 8.5 | 11.0 | 12.5 |

Jeder Lauf erzeugte drei neue Startlösungen aus denselben 143.768 unselektierten Kandidaten. Die drei äußeren Seeds verwenden getrennte Zufallsfolgen. Das Zeitbudget für den iterativen Neuaufbau betrug 60 Sekunden, das optionale CP-Wochenbudget weitere 40 Sekunden über vier Restaurants. Alle sechs Endpläne wurden erneut eingelesen und unabhängig geprüft. Personalbasis 173 Mitarbeitende, gebuchte Reserve 57 Stunden. Keine erkannten Personalregelverstöße im vorhandenen Wochenkontext.

Für den 23.–29.11.2026 hat der reguläre Import des Wochenkontexts die Berechnung abgewiesen. Bestätigte Reserve und Urlaubsgutschriften gelten ausschließlich für die Woche ab 16.11. Es gibt daher keine gemessene Abdeckung oder Lückenwerte für Woche zwei. Angaben zu Diensten in den angrenzenden Wochen sind für eine vollständige Randprüfung ebenfalls erforderlich.

Die bereits geprüften Krankheitsfälle beziehen sich auf den früheren frischen Plan portfolio_igs60_s11. Die Reparaturversion wurde seit diesen Tests nicht geändert.

| Krankheitsfall | Zusätzliches Personaldefizit (h) | Kasse (h) | Küche (h) | Mindestbesetzung (h) |
|---|---:|---:|---:|---:|
| M0001 | 0.0 | 0.0 | 1.0 | 0.0 |
| M0136 | 0.0 | 0.0 | 0.0 | 0.0 |
| multiple | 0.0 | 0.0 | 0.0 | 0.0 |

Hauptprojektsuite: 300 Testfälle, 0 fehlgeschlagen, 0 Fehler, 0 übersprungen.

Die SHA-256-Prüfung der erfassten Bestandsdateien unter data/ und models/ ergab keine Änderungen. Weitere Rohmetriken, Quell-Hashes und Verweise auf die Prüfartefakte stehen in validation.json.
