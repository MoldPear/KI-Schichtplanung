# KI-gestützte Personal- und Schichtplanung

Hochschulprototyp zur Nachfrageprognose und Wochenplanung für vier synthetische
Restaurants. Random Forest schätzt Bestellungen; eine getrennte Bedarfsrechnung,
Heuristik und CP-SAT erstellen und prüfen Schichtvorschläge.

**Die Daten sind synthetisch. Die Anwendung erteilt keine betriebliche,
arbeitsrechtliche oder organisatorische Freigabe.**

## Start unter Windows

Voraussetzung ist Python 3.12 mit 64 Bit. Den vollständigen Projektordner laden,
eine ZIP-Datei zunächst vollständig entpacken, den Ordner `KI Schichtplanung`
öffnen und `Start.bat` doppelklicken. Beim ersten
Start richtet das Skript die Umgebung ein und installiert die festgehaltenen
Abhängigkeiten. Anschließend öffnet sich die Anwendung im Browser.

Die drei Personalbestände heißen in dieser Anleitung einheitlich:

- **Ursprünglicher Personalbestand (173 Mitarbeitende)**
- **Angepasster Personalbestand (173 Mitarbeitende)**
- **Erweiterter Personalbestand (199 Mitarbeitende)**

Abweichende ältere Namen in der Oberfläche und technische Kürzel sind einmal in
der [technischen Zuordnung](KI%20Schichtplanung/README.md#technische-zuordnung)
erklärt. Die vollständige [Installation auf einem neuen Rechner](KI%20Schichtplanung/README.md#schnellstart-unter-windows)
beschreibt auch Python-Installation, Paketinstallation und Fehlerbehebung.

Die ausführliche Anleitung zu Szenarien, Schnell-Demos, benannten und lokal
gespeicherten Plänen, manueller Bearbeitung, Krankheits-Neuplanung, Tests und
Projektgrenzen steht in der **[Projektdokumentation](KI%20Schichtplanung/README.md)**.

Persönlich gespeicherte Pläne liegen lokal auf dem jeweiligen Rechner und werden
nicht über GitHub synchronisiert. Die geprüften Projekt-Schnell-Demos sind Teil
des vollständigen Projektstands.
