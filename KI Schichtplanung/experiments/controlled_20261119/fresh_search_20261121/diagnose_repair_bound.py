"""Output-only diagnosis of role aggregation and repair stage bound mismatch."""
from pathlib import Path
import hashlib
import json
import pickle
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import lab
from restaurant_planning.optimization.reporting32 import read_assignments


def main():
    sys.addaudithook(lab.no_reference)
    with (HERE/'fresh_inputs.pkl').open('rb') as f: p=pickle.load(f)
    summary=json.loads((HERE/'FRESH_OUTAGE_RESULTS.json').read_text(encoding='utf8'))
    fresh=json.loads((HERE/'runs'/summary['selected_plan']/'result.json').read_text(encoding='utf8'))
    original=lab.coverage(p,read_assignments(fresh))
    records=[]
    for case in summary['cases']:
        out=json.loads((HERE/'fresh_outage_checks'/(case['case']+'.json')).read_text(encoding='utf8'))
        details=[]; exact=aggregate=0
        for s,b,c in zip(p['slots'],original,out['coverage']):
            exact_here=sum(max(0,max(0,n-c['role_'+r])-max(0,n-b['role_'+r])) for r,n in s.roles.items())
            aggregate_here=max(0,c['role_shortage']-b['role_shortage'])
            exact+=exact_here; aggregate+=aggregate_here
            if exact_here!=aggregate_here:
                details.append(dict(branch=s.branch,start=s.start.isoformat(),
                    per_role_additional_quarters=exact_here,aggregate_additional_quarters=aggregate_here,
                    original_staff_by_role={r:b['role_'+r] for r in s.roles},
                    repaired_staff_by_role={r:c['role_'+r] for r in s.roles}))
        assert aggregate/4==out['metrics']['additional_role_gap_hours']
        records.append(dict(case=case['case'],aggregate_additional_role_hours=aggregate/4,
            per_role_additional_hours=exact/4,distinct_role_details=details,
            final_solver_status=out['solver_status'],stages=out['stage_diagnostics'],
            additions_only_stages=out['additions_only_stage_diagnostics']))
    lab.write(HERE/'REPAIR_BOUND_DIAGNOSIS.json',dict(no_planning_run=True,no_source_changes=True,
        cases=records,
        demonstrated_issue='The per-role positive-part objective differs from positive-part of summed role gaps used for stage transfer and reporting.',
        consequence='The next stage can receive a bound smaller than the actual feasible incumbent objective. INFEASIBLE is a stage outcome, not proof the returned independently audited plan is invalid.',
        qualification='Saved diagnostics omit stage objective values; exact attribution of the observed infeasibility requires instrumented reproduction before fixing production.'))
    text='''Abschließende Beurteilung nach zusätzlicher Prüfung der Krankheitsmetriken
======================================================================

Dieser Nachtrag ergänzt FRESH_SEARCH_REPORT.txt und präzisiert die dort genannte
zusätzliche Rollenlücke. Alle Suchergebnisse, Rohresultate und früheren Berichte
bleiben unverändert erhalten. Kein weiterer Planungslauf wurde für diesen Nachtrag
gestartet; die Prüfung rekonstruiert ausschließlich vorhandene Exporte.

Die beste getestete frische Strategie bleibt: drei globale Starts, 60 Sekunden
iterativer Neuaufbau kleiner Personengruppen, sichere CP-Rollennachoptimierung.
Drei unabhängige Seeds: 90,98380–91,29347 %, Mittel 91,12673 %.
Der kurze native CP-Hauptlauf übernimmt gute frische Starts; die gemessene große
Verbesserung stammt aus der Heuristik. Größeres CP-Budget allein bringt hier wenig.
Es wurde kein fertiger C10-Referenzplan als Start verwendet.

Zusätzlicher Übernahmeblocker in der bestehenden Krankheitsreparatur:
Die erste CP-Stufe minimiert zusätzliche Defizite einzeln pro Pflichtrolle.
Die Übergabe der erreichten Grenze an die nächste Stufe benutzt dagegen eine
Kennzahl, die Pflichtrollendefizite erst addiert und dann die positive Differenz
zum Original bildet. Diese Größen sind bei einem Rollenwechsel nicht identisch.

Konkreter Exportnachweis M0001, F01, 19.11.2026 um 06:00 und 06:15:
Vorher jeweils KASSE=0, KUECHE=1; nach Reparatur KASSE=1, KUECHE=0.
Die Zahl gleichzeitig offener Pflichtrollen bleibt gleich; eine neue Küchenlücke
verschwindet dadurch in der aggregierten Differenz hinter einer geschlossenen
Kassenlücke. Insgesamt meldet die bestehende Kennzahl 0,5 h zusätzliche Rollenlücke;
einzeln pro Rolle positiv gerechnet sind es 1,0 h. Beide Größen beantworten
verschiedene Fragen. Für die Garantie bestehender Einzelrollen ist die zweite
maßgeblich. M0136 und Mehrfachfall: jeweils 0,0 h nach beiden Definitionen.

In M0001 endet die jeweilige erste Reparaturstufe OPTIMAL, die Folgestufe danach
INFEASIBLE. Der ausgegebene Zwischenplan bleibt unabhängig personalregelkonform.
Die nachgewiesene ungleiche Grenzberechnung kann eine zu enge Folgegrenze erzeugen.
Die gespeicherten Stufendiagnosen enthalten keine Zielwerte; ob sie genau diesen
Abbruch vollständig erklärt, muss vor einer Korrektur instrumentiert reproduziert
werden. INFEASIBLE ist hier kein Nachweis, dass überhaupt kein Ersatzplan möglich ist.

Vor Aktivierung erforderlich:
- Einheitliche rollenweise Defizitdefinition für Modellziel, Stufenübergabe,
  Vergleich und Bericht festlegen und mit einem Rollenwechsel-Gegenbeispiel testen.
- Erreichte Zielwerte/übergebene Schranken protokollieren; M0001 erneut isoliert
  prüfen und vorhandene 299 Tests plus neue Regression vollständig ausführen.
- Alle Krankheitsfälle bei allen Startseeds und weiteren Wochen prüfen; angrenzende
  Wochenkontexte ergänzen (hier boundary_context_complete=false).
- Mengen-, Mindest- und Rollenlücken reduzieren; die Teilpläne sind keine Freigabe.

Fazit: vielversprechender isolierter Suchkandidat, derzeit keine sichere automatische
Produktivübernahme. Produktive Standardstrategie unverändert lassen. 173 Personen,
57 h Reserve und alle bisherigen harten Regeln bleiben unverändert. Die unabhängigen
Audits bestätigen 17 Exporte ohne Personalregelverstöße, nicht eine vollständige
Betriebsdeckung. Vier neue Labortests bestanden; 299 Tests sind ein Vorbefund.
Keine 90-%-Garantie aus einer synthetischen Woche und drei Seeds ableiten.

Nachweise: FRESH_SEARCH_VERIFICATION.json, REPAIR_BOUND_DIAGNOSIS.json,
FRESH_SEARCH_REPORT.txt, fresh_outage_checks/*, FINAL_DELIVERY_SHA256.json.
'''
    with (HERE/'FINAL_ASSESSMENT.txt').open('x',encoding='utf8') as f:f.write(text)
    protected=json.loads((HERE/'protected_before.json').read_text(encoding='utf8'))
    changed=[name for name,h in protected.items() if hashlib.sha256((lab.ROOT/name).read_bytes()).hexdigest()!=h]
    assert not changed
    files={str(f.relative_to(HERE)).replace('\\','/'):hashlib.sha256(f.read_bytes()).hexdigest()
        for f in HERE.rglob('*') if f.is_file() and '__pycache__' not in f.parts and f.name!='FINAL_DELIVERY_SHA256.json'}
    lab.write(HERE/'FINAL_DELIVERY_SHA256.json',files)
    print(json.dumps(dict(protected_files=len(protected),changed=changed,repair_diagnosis=records),ensure_ascii=False,indent=2))


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8');main()
