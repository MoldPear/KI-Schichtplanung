"""Replay independent audits from disk and produce a concrete console report."""
from collections import Counter
from datetime import datetime
from pathlib import Path
import argparse
import csv
import json
import hashlib
import unittest
import sys
from audit import audit, verify_metrics, stamp
import scenario as sc
from test_experiment import ExperimentTests


def read(path):return json.loads(path.read_text(encoding='utf-8'))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);args=ap.parse_args()
    folder=args.run.resolve()
    if not folder.is_relative_to((sc.HERE/'runs').resolve()):raise ValueError('Run must be inside experiment/runs')
    original,forecast=sc.load();checks=[];plans={}
    # Independently reconstruct demand directly from forecast rows and opening clocks.
    import math
    for path in sorted(folder.glob('*.json')):
        result=read(path)
        if not isinstance(result,dict) or 'plan' not in result:continue
        name=result['name'];variant=name.split('_k')[0];k=int(name.split('_k')[1][0])
        people=read(folder/(variant+'_personnel.json'));credits=read(folder/(variant+'_leave_credits.json'))
        for p in people.values():p['_start_gap']=1440 if variant.endswith('_24h') else 0
        assert len(people)==173 and set(people)==set(original)
        for i,p in people.items():
            for category in ['Abwesenheiten','Schulzeiten','Abrufvereinbarungen','Abruf-Referenzfenster']:
                assert p['details'].get(category,[])==original[i]['details'].get(category,[])
            for key in ['mitarbeiter_id','geburtsdatum','stammfiliale_id','bereitschaft_nachtschicht','wochenendverfuegbar_grundsaetzlich','vertragsstunden_woche']:
                assert p['attributes'][key]==original[i]['attributes'][key]
        absent=result['absent'];new=result.get('repair',{}).get('added_keys',[])
        checked,counts=audit(result['plan'],people,credits,result['remaining_reserve'],absent,3480,new)
        assert checked['violation_count']==0,(path,checked['violations'])
        rows=[]
        for r in forecast:
            h=float(r['open_hours']);n=max(2,math.ceil(float(r['predicted_orders'])/(k*h))) if h else 0
            for t in range(stamp(r['timestamp']),stamp(r['timestamp'])+240,15):
                opening,closing=sc.OPEN[r['branch_id']];m=t%1440
                if opening==closing or (opening<=m<closing if opening<closing else m>=opening or m<closing):rows.append((r['branch_id'],t//15,n))
        verify_metrics(rows,counts,result['metrics'])
        # Costs, net minutes and serialized effective intervals are checked separately.
        for branch,metric in result['metrics'].items():
            pp=[r for r in result['plan'] if branch=='All' or r['branch_id']==branch]
            minutes=0;cost=0
            for r in pp:
                work=[];prev=stamp(r['start'])
                for a,b in r['breaks']:work.append((prev,stamp(a)));prev=stamp(b)
                work.append((prev,stamp(r['end'])))
                for a,b in absent.get(r['employee_id'],[]):
                    work=[piece for s,t in work for piece in [(s,min(t,a)),(max(s,b),t)] if piece[1]>piece[0]]
                assert work==[(stamp(a),stamp(b)) for a,b in r['effective_work_intervals']]
                net=sum(b-a for a,b in work);minutes+=net
                cost+=net/60*float(people[r['employee_id']]['attributes']['bruttostundenlohn_eur'])
            assert abs(minutes/60-metric['net_hours'])<1e-8
            assert abs(cost-metric['wage_cost_eur'])<1e-6
            assert len({r['employee_id'] for r in pp})==metric['employees']
        if 'repair' in result:
            # Extract base name without relying on the method's underscores.
            if '_base_cp_sat_' in name:base_name=name.split('_base_cp_sat_')[0]+'_cp_sat'
            else:base_name=name.split('_base_greedy_')[0]+'_greedy'
            base=read(folder/(base_name+'.json'));basekeys={r['key'] for r in base['plan']}
            keys={r['key'] for r in result['plan']}
            assert basekeys<=keys
            _,basecounts=audit(base['plan'],people,credits,base['remaining_reserve'])
            _,directcounts=audit(base['plan'],people,credits,base['remaining_reserve'],absent)
            for b,q,n in rows:
                assert max(0,n-counts[b,q,'staff'])<=max(0,n-directcounts[b,q,'staff'])
                for role in ['KASSE','KUECHE']:assert max(0,1-counts[b,q,role])<=max(0,1-directcounts[b,q,role])
            added=sum(max(0,max(0,n-counts[b,q,'staff'])-max(0,n-basecounts[b,q,'staff'])) for b,q,n in rows)/4
            assert abs(added-result['repair']['remaining_additional_staff_gap_hours'])<1e-8
        plans[name]=result;checks.append(dict(file=path.name,violations=0,metric_replay='passed'))
    protection=read(folder/'protection_check.json')
    assert not protection['changed'] and protection['git_index_unchanged']
    with (folder/'tests_verified.txt').open('x',encoding='utf-8') as output:
        suite=unittest.defaultTestLoader.loadTestsFromTestCase(ExperimentTests)
        result=unittest.TextTestRunner(stream=output,verbosity=2).run(suite)
    assert result.wasSuccessful()
    sc.write_json(folder/'export_verification.json',dict(plans=checks,count=len(checks),tests_run=result.testsRun,
        all_passed=True,protected_files=len(read(folder/'protected_before.json')),protection=protection,
        verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        test_sha256=hashlib.sha256((sc.HERE/'test_experiment.py').read_bytes()).hexdigest()))
    lines=['A. Fertiggestellt',f'Runner, gemeinsames Regelprofil, unabhängiger JSON-Replay, {result.testsRun} Tests, {len(checks)} geprüfte Pläne, drei k-Szenarien und zwei k=6-Ablationen.',
           '173 IDs unverändert; Urlaub, Schule, Jugendschutz und Bereitschaften unverändert. 48h Reserve; 102h synthetische Urlaubsgutschrift.',
           f"Dateischutz: {len(read(folder/'protected_before.json'))} Dateien unverändert, Git-Index unverändert.",
           'B. Tatsächliche Bedarfsdeckung',
           'k Methode Filiale gedeckt/Bedarf h | Quote | offen h | Kasse/Küche h | Personen | Lohn EUR']
    for k in [6,7,8]:
        for method in ['greedy','cp_sat']:
            r=plans[f'targeted_caps_k{k}_{method}']
            for b in ['F01','F02','F03','F04','All']:
                m=r['metrics'][b]
                lines.append(f"{k} {method} {b}: {m['covered_hours']:.2f}/{m['required_hours']:.2f} | {100*m['coverage_ratio']:.2f}% | {m['uncovered_hours']:.2f} | {m['cash_gap_hours']:.2f}/{m['kitchen_gap_hours']:.2f} | {m['employees']} | {m['wage_cost_eur']:.2f}")
            personnel=read(folder/'targeted_caps_personnel.json')
            adult_slack=sum(value for i,value in r['audit']['unused_cap_by_employee'].items()
                            if personnel[i]['attributes']['status']=='Aktiv' and personnel[i]['attributes']['geburtsdatum'][:10]<='2008-11-16')
            lines.append(f"  Laufzeit {r['search']['seconds']:.2f}s; nicht verplante Erwachsene {r['reserve']['unused_eligible_people']}; freies rechnerisches Erwachsenenbudget {adult_slack:.2f}h (keine garantierte Reserve); synthetisch vereinbarte Modellreserve {r['reserve']['remaining_held_hours']:.2f}h.")
    lines+=['C. CP-SAT gegen Greedy']
    for k in [6,7,8]:
        cp=plans[f'targeted_caps_k{k}_cp_sat'];g=plans[f'targeted_caps_k{k}_greedy']
        delta=cp['metrics']['All']['covered_hours']-g['metrics']['All']['covered_hours']
        lines.append(f'k={k}: CP-SAT deckt {delta:.2f}h mehr. '+', '.join(f"{b}: {i['status']} (letzte Suche {i['last_search_status']}, Abdeckungsoptimum {i['coverage_optimality_proven']})" for b,i in cp['search']['branches'].items()))
        lines.append(f"  Pflichtrollenlücken CP-SAT {cp['metrics']['All']['role_gap_hours']:.2f}h gegen Greedy {g['metrics']['All']['role_gap_hours']:.2f}h: mehr Personaldeckung bedeutet hier schlechtere Rollenbesetzung, kein uneingeschränkter Vorteil.")
    lines+=['Keine maximal mögliche Abdeckung behauptet: begrenzte Suchzeit, feste Vergleichsanker, endliche Dienstmuster und fehlende externe Nachweise.',
            'D. Krankheitsvertretung: zusätzliche Personal-/Rollenlücken nach Ersatz; alle Grunddienste erhalten']
    for k in [6,7,8]:
        for base in ['greedy','cp_sat']:
            for case in ['M0001','M0136','multiple']:
                for method in ['greedy','cp_sat']:
                    r=plans[f'targeted_caps_k{k}_base_{base}_{case}_{method}'];m=r['repair']
                    lines.append(f"k{k} Grundplan {base}, {case}, Ersatz {method}: Ausfall {m['lost_productive_hours']:.2f}h; direkt zusätzlich offen {m['direct_additional_staff_gap_hours']:.2f}h; danach Personal {m['remaining_additional_staff_gap_hours']:.2f}h / Rollen {m['remaining_additional_role_gap_hours']:.2f}h; {m['added_duties']} Zusatzdienste; andere Slots schlechter {m['unaffected_slots_worsened']}.")
    lines+=['E. Konkrete verbleibende Probleme']
    for k in [6,7,8]:
        r=plans[f'targeted_caps_k{k}_cp_sat'];bounds=read(folder/f'diagnostics_targeted_caps_k{k}.json')
        for b in sc.OPEN:
            m=r['metrics'][b];bb=bounds[b]
            lines.append(f"k{k} {b}: {m['uncovered_hours']:.2f}h offene Personalzeit; davon mindestens {bb['individual_window_gap_lower_bound_hours']:.2f}h aus individuell unzureichenden Kandidatenzeitfenstern (optimistische Schranke, kein vollständiger Unmöglichkeitsbeweis). Mindestbesetzung fehlt {m['minimum_gap_hours']:.2f}h; Pflichtrollen fehlen {m['role_gap_hours']:.2f}h.")
        c=r['audit']['contract_shortfalls'];lines.append(f"k{k}: {len(c)} Personen unter weicher Vertragsuntergrenze; zusammen {sum(x['hours'] for x in c):.2f}h inklusive konservativer Urlaubs-/Reservereservierung.")
    for name in ['targeted_no_caps_k6_cp_sat','targeted_caps_24h_k6_cp_sat']:
        if name in plans:
            r=plans[name];lines.append(f"Ablation {name}: {r['metrics']['All']['covered_hours']:.2f}h gedeckt; {r['metrics']['All']['uncovered_hours']:.2f}h offen; {r['search']['status']}.")
    if (folder/'targeted_caps_24h_rejected.json').exists():
        reject=read(folder/'targeted_caps_24h_rejected.json')
        assert reject['status']=='INFEASIBLE'
        lines.append('24h-Ablation: INFEASIBLE. M0137 hat Mittwoch 15–21 Uhr und Donnerstag 08–12 Uhr Reserve. Die 11h Ruhe sind eingehalten, die 17h zwischen Starts verletzen die zusätzliche Startsperre. Derselbe 48h-Reserveumfang ist damit unmöglich; CP-SAT-Festteilbeweis gespeichert. Kein Reservefenster entfernt.')
    lines+=['Konkreter Engpass selbst bei k=8: F02 Sonntag 22.11. 23–24 Uhr benötigt zehn Personen; Kandidatenfamilie enthält nur eine mögliche Person und keine Kassen-/Küchenbesetzung.',
            'Die höheren Vertragsobergrenzen liefern in diesem Lauf keinen gesicherten Vorteil: ohne Erhöhung findet die zeitbegrenzte CP-Suche sogar 6,5h mehr Deckung. Das belegt keinen Nachteil größerer Obergrenzen, sondern begrenzte Suchstabilität; nicht pauschal übernehmen.']
    lines+=['Alte Phase-5-Messung: 2934h CP-SAT bei k=6, 1264h offen. Nur historischer Kontext: andere Personal-/Reserve-/Urlaubs-/Suchbedingungen, daher kein kontrollierter Kausaleffekt gegenüber diesen Experimenten.',
            'F. Übernahmevorschlag für den endgültigen Datensatz',
            '1. Einzelne Schulungsnachweise, zusätzliche Verfügbarkeiten und sieben Vertragsobergrenzen aus targeted_caps_personnel_changes.json individuell bestätigen; nichts davon automatisch übernehmen.',
            '2. Reservefenster vertraglich/organisatorisch bestätigen und getrennt von regulärer Deckung führen; keine zusätzlichen Personen oder IDs erforderlich.',
            '3. Engpasszeitfenster aus diagnostics/coverage zuerst mit passenden Erwachsenen und Rollen abdecken; pauschal mehr Wochenstunden reichen nicht.',
            '4. k=7/8 erst nach gemessener Produktivität als Bedarf verwenden. Die gleiche Prognose hat bei größerem k weniger Personalbedarf; das ist kein nachgewiesener Personalgewinn.',
            '5. Regelprofil ohne pauschale Startsperre nur mit geprüftem Ersatzruhetag, 11h Ruhe, 8h-Netto-/Tagesgrenzen und vollständiger Wochen-/Jahres-/Feiertags-/Vertragshistorie freigeben.',
            '6. Pflichtrollen/Mindestbesetzung in einer weiteren Experimentvariante vor reiner Mengenabdeckung priorisieren oder als harte Freigabebedingung erzwingen; der aktuelle Mengenfokus verschlechtert die Rollenlücken.',
            'ALLE PLÄNE: keine Rechtsfreigabe. Personalregelverstöße im überprüften Modell: 0. Offene Pflichtrollen/Mindestbesetzung sind separat ausgewiesene betriebliche Mängel.',
            'Originaldaten, historische Pläne, Modelle, App, produktive Solverlogik und Git-Index wurden nicht geändert.']
    text='\n'.join(lines)+'\n'
    with (folder/'ABSCHLUSSBERICHT.txt').open('x',encoding='utf-8') as f:f.write(text)
    print(text)


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
