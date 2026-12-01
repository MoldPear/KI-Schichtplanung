"""German presentation labels; never mutate planning inputs or export data."""
import re


def show_error(error, title='Die Aktion konnte nicht abgeschlossen werden'):
    """Keep actionable German errors visible and technical details collapsed."""
    import streamlit as st
    text=str(error)
    technical=isinstance(error,(OSError,KeyError,TypeError)) or bool(
        re.search(r'[A-Za-z]:[\\/]|\b[a-z]+_[a-z_]+\b|Traceback|\.sqlite\b',text))
    st.error(title+'. Bitte die Auswahl und Datengrundlage prüfen.' if technical else title+': '+text)
    if technical:
        with st.expander('Technischer Fehlerbericht'): st.code(text)

LABELS = {
    'beschaeftigungsmodell':'Vertragsart', 'position':'Position', 'wochentag':'Wochentag',
    'verfuegbar_ab':'Verfügbar ab', 'verfuegbar_bis':'Verfügbar bis', 'bis_folgetag':'Ende am Folgetag',
    'qualifikation':'Qualifikation','niveau':'Stufe','niveau_beschreibung':'Kenntnisstand',
    'praferenz':'Dienstwunsch', 'mobilitaet':'Mobilität', 'zeitkonto_stunden':'Zeitkonto (h)',
    'resturlaubstage':'Resturlaubstage','bereitschaft_nachtschicht':'Bereitschaft zur Nachtschicht',
    'wochenendverfuegbar_grundsaetzlich':'Grundsätzlich am Wochenende verfügbar',
    'filialwechsel_grundsaetzlich':'Restaurantwechsel grundsätzlich möglich',
    'arbeit_auf_abruf':'Arbeit auf Abruf', 'modell_monatsentgelt_eur':'Modelliertes Monatsentgelt (€)',
    'beschaeftigt_als':'Beschäftigt als', 'alter_am_2026_11_01':'Alter am 01.11.2026',
    'jugendarbeitsschutz_relevant':'Jugendarbeitsschutz relevant',
    'random_forest': 'Random Forest', 'historical_mean': 'Durchschnittsprognose',
    'seasonal_naive': 'Vorwochenprognose', 'synthetisch_beobachtet': 'Synthetische Beobachtungen',
    'prognostiziert': 'Prognose', 'test': 'Oktober 2026 · Test', 'validation': 'September 2026 · Validierung',
    'All': 'Alle Restaurants', 'cp_sat': 'CP-SAT-Optimierung', 'greedy': 'Einfache Vergleichsplanung',
    'cp_sat_repair': 'Optimierte Ersatzsuche', 'greedy_repair': 'Einfacher Ersatz',
    'M0001': 'Ausfall M0001', 'M0136': 'Ausfall M0136', 'three_absences': 'Drei gleichzeitige Ausfälle',
    'method': 'Verfahren', 'status': 'Status', 'branch_id': 'Restaurant', 'filiale_id': 'Restaurant-ID',
    'stammfiliale_id': 'Stammrestaurant', 'employee_id': 'Personal-ID', 'mitarbeiter_id': 'Personal-ID',
    'employee': 'Personal-ID', 'name': 'Name', 'vorname': 'Vorname', 'nachname': 'Nachname',
    'timestamp': 'Zeitpunkt', 'window_end': 'Fensterende', 'date': 'Datum', 'start': 'Beginn', 'end': 'Ende',
    'start_local': 'Beginn (Ortszeit)', 'end_local': 'Ende (Ortszeit)', 'start_time': 'Beginn',
    'end_time': 'Ende', 'start_hour': 'Uhrzeit', 'hour': 'Uhrzeit', 'weekday': 'Wochentag',
    'weekday_name': 'Wochentag', 'month': 'Monat', 'is_weekend': 'Wochenende',
    'split': 'Prüfzeitraum', 'model': 'Prognoseverfahren', 'orders': 'Bestellungen',
    'predicted_orders': 'Prognostizierte Bestellungen', 'open_hours': 'Öffnungsstunden',
    'required_staff': 'Benötigte Personen', 'required': 'Personalbedarf', 'assigned': 'Besetzte Stellen',
    'minimum': 'Mindestbesetzung', 'shortage': 'Offene Stellen', 'minimum_shortage': 'Offene Mindestbesetzung',
    'role_shortage': 'Offene Pflichtrollen', 'unfilled_roles': 'Fehlende Rollen', 'role_KASSE': 'Besetzung Kasse',
    'role_KUECHE': 'Besetzung Küche', 'complete': 'Vollständig gedeckt', 'slot_hours': 'Intervall (h)',
    'contract_hours': 'Vertragsstunden (h)', 'planned_hours': 'Geplante Stunden (h)',
    'shortfall_hours': 'Unterplanung (h)', 'overtime_hours': 'Mehrstunden (h)',
    'staff_hours': 'Arbeitsstunden (h)', 'required_staff_hours': 'Personalbedarf (h)',
    'covered_staff_hours': 'Gedeckter Bedarf (h)', 'uncovered_staff_hours': 'Offener Bedarf (h)',
    'surplus_staff_hours': 'Zusätzliche Besetzung (h)', 'coverage_ratio': 'Personalabdeckung',
    'wage_cost_eur': 'Plankosten (€)', 'seconds': 'Berechnungszeit (s)', 'total_seconds': 'Gesamtdauer (s)',
    'rule_violations': 'Regelverstöße', 'personnel_rule_violations': 'Personalregelverstöße',
    'shifts': 'Dienste', 'employees_scheduled': 'Eingeplante Personen',
    'contract_shortfall_hours': 'Vertragsunterplanung (h)', 'absolute_contract_deviation_hours': 'Vertragsabweichung (h)',
    'cross_site_assignments': 'Restaurantwechsel', 'reason': 'Hinweis', 'role': 'Aufgabe',
    'KASSE': 'Kasse', 'KUECHE': 'Küche', 'kind': 'Eintragsart', 'shift': 'Dienst',
    'simulated_leave': 'Modellierter Urlaubstag', 'time_status': 'Zeitprüfung',
    'source_id': 'Quellen-ID', 'source': 'Quelle', 'category': 'Kategorie', 'attributes': 'Quelldetails',
    'severity': 'Schweregrad', 'code': 'Prüfcode', 'message': 'Meldung', 'context': 'Kontext',
    'error': 'Fehler', 'warning': 'Hinweis', 'info': 'Information', 'path': 'Dateipfad',
    'value': 'Wert', 'location': 'Fundstelle', 'id': 'ID', 'sha256': 'SHA-256-Prüfsumme',
    'scenario': 'Ausfallszenario', 'repeat': 'Wiederholung', 'repetitions': 'Wiederholungen',
    'solver_status': 'Suchstatus', 'primary_optimality_proven': 'Beste Lückendeckung nachgewiesen',
    'assignment_changes_optimality_proven': 'Wenigste Änderungen nachgewiesen',
    'lexicographic_optimality_proven': 'Alle Prioritäten optimal nachgewiesen',
    'rf_mae': 'Mittlerer Fehler · Random Forest', 'mean_mae': 'Mittlerer Fehler · Durchschnitt',
    'rf_rmse': 'RMSE · Random Forest', 'mean_rmse': 'RMSE · Durchschnitt',
    'mae': 'Mittlerer absoluter Fehler (Bestellungen)', 'rmse': 'Quadratischer Fehler (Bestellungen)',
    'mae_improvement_percent': 'Verringerung des MAE (%)', 'windows': 'Vierstundenfenster',
    'feature': 'Modellmerkmal', 'impurity_importance': 'Bauminterne Merkmalsgewichtung',
    'validation_permutation_mae_increase': 'Zusätzlicher Prognosefehler bei Vertauschung',
    'permutation_std': 'Streuung der Vertauschung', 'horizon_day': 'Tag im Prognosehorizont',
    'predicted_lag_count': 'Rekursiv geschätzte Vorwerte', 'simulation_extrapolation': 'Außerhalb des Modellhorizonts',
    'staff_equivalent_4h': 'Abgeleiteter Bedarf je 4 Stunden',
    'historical_plan_equivalent_4h': 'Historische Besetzung je 4 Stunden',
    'difference_equivalent_4h': 'Differenz zur historischen Besetzung',
    'historical_time_uncertain': 'Ungeklärte Zeitumstellung', 'bruttostundenlohn_eur': 'Bruttostundenlohn (€/h)',
    'vertragsstunden_woche': 'Vertragsstunden je Woche (h)', 'flex_untergrenze_stunden': 'Wochenuntergrenze (h)',
    'flex_obergrenze_stunden': 'Wochenobergrenze (h)', 'geburtsdatum': 'Geburtsdatum',
    'vertrag_seit': 'Vertragsbeginn', 'vertrag_befristet_bis': 'Befristet bis',
    'original_uncovered_hours': 'Ursprüngliche Lücke (h)', 'outage_uncovered_hours': 'Lücke ohne Ersatz (h)',
    'outage_restored_hours': 'Wiederhergestellte Besetzung (h)', 'additional_gap_hours': 'Zusätzliche Restlücke (h)',
    'original_gap_improvement_hours': 'Verbesserte Ursprungslücken (h)',
    'changed_assignments': 'Geänderte Zuweisungen', 'warm_start_seconds': 'Dauer des Startplans (s)',
    'repair_seconds': 'Dauer der Ersatzsuche (s)', 'label': 'Arbeitsschritt', 'count': 'Anzahl',
    'mean_orders': 'Mittlere Bestellungen', 'total_orders': 'Bestellungen gesamt',
    'day_of_month': 'Tag im Monat', 'weekend': 'Wochenende',
    'year_day_sin': 'Jahreszeitlicher Verlauf (Sinus)', 'year_day_cos': 'Jahreszeitlicher Verlauf (Kosinus)',
    'lag_mean4w': 'Mittlere Bestellungen der vier Vorwochen',
    'branch_F01': 'Restaurant F01', 'branch_F02': 'Restaurant F02',
    'branch_F03': 'Restaurant F03', 'branch_F04': 'Restaurant F04',
    'day_of_year_sin': 'Jahreszeitlicher Verlauf (Sinus)', 'day_of_year_cos': 'Jahreszeitlicher Verlauf (Kosinus)',
    'scheduled_open_hours': 'Angenommene Öffnungsstunden',
    'mean_previous_4_weeks': 'Mittlere Bestellungen der vier Vorwochen',
    'c10_fresh_portfolio': 'Globale Startheuristik', 'c10_fresh_cp_sat': 'Hybride Wochenplanung',
    'c10_fresh_week_patterns': 'Wochenplanung mit Musterverbesserung', 'manual': 'Manuelle Arbeitsversion',
    'COMPLETE': 'Bedarf vollständig gedeckt', 'PARTIAL_NOT_RELEASABLE': 'Teilplan mit offenen Stellen',
    'FEASIBLE': 'Zulässiger Plan', 'BASELINE_FEASIBLE': 'Zulässiger Vergleichsplan',
    'OPTIMAL': 'Optimum im geprüften Modell', 'INFEASIBLE': 'Im geprüften Modell unlösbar',
    'UNKNOWN': 'Suche ohne Lösungsergebnis', 'NO_VALID_PLAN': 'Kein gültiger Plan gefunden',
    'NO_VALID_START': 'Kein gültiger Startplan',
    'uncovered_staff_or_qualification_requirement': 'Personalbedarf oder Pflichtrolle nicht gedeckt',
}


def label(value):
    if not isinstance(value, str):
        return value
    if value in LABELS:
        return LABELS[value]
    if re.fullmatch(r'F0[1-4]', value):
        return f'Restaurant {value}'
    for suffix, ending in [('_mean', ' · Mittelwert'), ('_std', ' · Streuung'),
                           ('_min', ' · Minimum'), ('_max', ' · Maximum')]:
        if value.endswith(suffix):
            return label(value[:-len(suffix)]) + ending
    if value.startswith('lag_'):
        return value.replace('lag_', 'Bestellungen vor ').replace('d', ' Tagen')
    return value.replace('_', ' ').strip().capitalize() if '_' in value else value


def numeric_format(column):
    """Return display scale, decimals, suffix from the original field/label."""
    text = str(column).lower()
    if any(key in text for key in ['coverage_ratio', 'abdeckungsquote', 'personalabdeckung']):
        return 100, 2, ' %'
    if 'percent' in text or '(%)' in text:
        return 1, 2, ' %'
    if any(key in text for key in ['_eur', 'kosten', 'lohn', 'eur)', '€']):
        return 1, 2, ' €'
    if any(key in text for key in ['hours', 'stunden', '(h)']):
        return 1, 2, ' h'
    if any(key in text for key in ['seconds', '(s)']):
        return 1, 1, ' s'
    return 1, None, ''
