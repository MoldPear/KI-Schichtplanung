# KI Schichtplanung

Dieses Hochschulprojekt unterstützt die Wochenplanung für vier Restaurants:
Ein Random Forest prognostiziert Bestellzahlen; eine Bedarfsrechnung, globale
Heuristik und CP-SAT erzeugen daraus Schichtvorschläge. Eine lokale
Streamlit-Oberfläche bietet drei Personalszenarien, manuelle Planbearbeitung
und Krankheits-Neuplanung.

Die Daten und betrieblichen Annahmen sind synthetisch. Die Anwendung ist ein
Prototyp und erteilt keine fachliche oder rechtliche Betriebsfreigabe.

Die **[zentrale Projektdokumentation](KI%20Schichtplanung/README.md)** im Ordner
`KI Schichtplanung` erklärt Projektidee, Architektur, KI-Verfahren, Daten,
Installation, Bedienung, Tests und Grenzen.

## Schnellstart

1. Den vollständigen Projektstand herunterladen und gegebenenfalls entpacken.
2. Den Unterordner `KI Schichtplanung` öffnen und
   **[Start.bat](KI%20Schichtplanung/Start.bat)** doppelklicken.
3. Die Einrichtung abwarten und die Anwendung im Browser verwenden.
   Zum Beenden im Konsolenfenster **Strg+C** drücken.

Der Windows-Starter richtet die lokale Python-Umgebung bei Bedarf ein und
verwendet sie bei späteren Starts erneut. Voraussetzungen, Startoptionen und
Fehlerbehebung stehen unter
**[Installation und Start](KI%20Schichtplanung/README.md#1-installation-und-start)**.
Die mitgelieferten Modelle und Demo-Daten ermöglichen den Start ohne erneuten
Rohdatenimport oder Neutraining.
