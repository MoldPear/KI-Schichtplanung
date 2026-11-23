"""Quellenabgleich ohne Vereinigung widersprüchlicher Planstände."""
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from .models.time import utc_candidates


def write_csv(path, rows, fields):
    with path.open('w',encoding='utf-8-sig',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def key(row):
    return tuple(row[k] for k in ('employee_id','branch_id','date','kind','start_local','end_local'))


def reconcile(importer, directory):
    db=importer.db
    excel=[dict(r) for r in db.execute("SELECT * FROM historical_observations WHERE source_kind='historical_excel'")]
    pdf=[dict(r) for r in db.execute("SELECT * FROM historical_observations WHERE source_kind='historical_pdf'")]
    a,b={key(r) for r in excel},{key(r) for r in pdf}
    duplicates={kind:sum(n-1 for n in Counter(key(r) for r in rows).values() if n>1)
                for kind,rows in [('excel',excel),('pdf',pdf)]}
    differences=[]
    for side, own, other in [('excel_only',a,b),('pdf_only',b,a)]:
        for k in sorted(own-other,key=str):
            row=dict(zip(('employee_id','branch_id','date','kind','start_local','end_local'),k))
            row['side']=side
            candidates=[]
            # Dimensionen werden einzeln auf mögliche Abweichungen geprüft; keine vermutete Korrektur.
            for field, index in [('employee',0),('branch',1),('day',2)]:
                if index==2:
                    def day_shape(record):
                        return record[:2]+(record[3],)+tuple((v[11:] if v else None) for v in record[4:])
                    if any(k[2]!=o[2] and day_shape(k)==day_shape(o) for o in other): candidates.append(field)
                elif any(all(k[j]==o[j] for j in range(6) if j!=index) for o in other): candidates.append(field)
            if any(k[:4]==o[:4] and k[4:]!=o[4:] for o in other): candidates.append('time')
            row['possible_difference']=','.join(candidates) or 'unmatched'
            differences.append(row)
    monthly=[]
    for month,branch in sorted({(k[2][:7],k[1]) for k in a|b}):
        ea={k for k in a if k[2][:7]==month and k[1]==branch}
        pb={k for k in b if k[2][:7]==month and k[1]==branch}
        monthly.append(dict(month=month,branch=branch,excel_shifts=sum(k[3]=='shift' for k in ea),
            pdf_shifts=sum(k[3]=='shift' for k in pb),matched_shifts=sum(k[3]=='shift' for k in ea&pb),
            excel_leave=sum(k[3]=='simulated_leave' for k in ea),pdf_leave=sum(k[3]=='simulated_leave' for k in pb),
            excel_only=len(ea-pb),pdf_only=len(pb-ea)))
    dimensions={}
    for label,index in [('employees',0),('branches',1),('days',2)]:
        dimensions[label]=dict(excel_only=sorted({k[index] for k in a}-{k[index] for k in b}),
                               pdf_only=sorted({k[index] for k in b}-{k[index] for k in a}))
    pages=[dict(r) for r in db.execute('SELECT s.path,p.* FROM pdf_pages p JOIN sources s ON s.id=p.source_id ORDER BY s.path,p.page_number')]
    result=dict(authoritative_source='historical_excel' if excel else 'historical_pdf',
        policy='Excel ist der strukturierte maßgebliche Planstand; PDFs sind zusätzliche Kontrollnachweise desselben synthetischen Planbestands. PDF-only-Abweichungen bleiben ausschließlich im Beobachtungsbestand und werden nicht automatisch in den Plan übernommen.',
        pdf_files=db.execute("SELECT COUNT(*) FROM sources WHERE kind='historical_pdf'").fetchone()[0],
        pdf_pages=len(pages),pdf_unresolved=sum(r['unresolved'] for r in pages),
        excel_shifts=sum(k[3]=='shift' for k in a),pdf_shifts=sum(k[3]=='shift' for k in b),
        matched_shifts=sum(k[3]=='shift' for k in a&b),matched_leave=sum(k[3]=='simulated_leave' for k in a&b),
        excel_only=len(a-b),pdf_only=len(b-a),duplicate_observations=duplicates,dimensions=dimensions,
        monthly=monthly,differences=differences)
    (directory/'reconciliation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    write_csv(directory/'reconciliation_monthly.csv',monthly,list(monthly[0]) if monthly else ['month','branch'])
    write_csv(directory/'reconciliation_differences.csv',differences,['employee_id','branch_id','date','kind','start_local','end_local','side','possible_difference'])
    write_csv(directory/'pdf_pages.csv',pages,['path','id','source_id','page_number','entries','shifts','leaves','unresolved'])
    db.execute('INSERT INTO import_summary VALUES(?,?)',('historical_authority',result['authoritative_source']))
    if pdf:
        importer.issue('HISTORY_RECONCILIATION',f"{result['matched_shifts']} identische Schichten; {result['excel_only']} nur Excel / {result['pdf_only']} nur PDF (inkl. U). Maßgeblich: {result['authoritative_source']}.",
                       payload={k:v for k,v in result.items() if k not in ('monthly','differences')},severity='error' if a!=b else 'info')
    return result


def investigate(importer,directory):
    db=importer.db
    findings=[]
    def proofs(entry_id):
        return [dict(r) for r in db.execute('SELECT source_id,location FROM historical_observations WHERE canonical_id=?',(entry_id,))]
    for r in db.execute("SELECT * FROM issues WHERE code IN ('SHIFT_ON_LEAVE','DST_UNRESOLVED','OVERLAPPING_ABSENCE')").fetchall():
        p=json.loads(r['payload'])
        finding=dict(issue_id=r['id'],code=r['code'],location=r['location'],source_id=r['source_id'])
        if r['code']=='SHIFT_ON_LEAVE':
            entry=db.execute('SELECT * FROM historical_entries WHERE id=?',(p['id'],)).fetchone()
            leaves=[dict(l) for l in db.execute("SELECT * FROM historical_entries WHERE employee_id=? AND kind='simulated_leave' AND date BETWEEN ? AND ?",
                        (entry['employee_id'],entry['start_local'][:10],entry['end_local'][:10]))]
            seconds=(datetime.fromisoformat(entry['end_local'])-datetime.fromisoformat(entry['end_local'][:10])).total_seconds()
            finding.update(employee_id=entry['employee_id'],date=entry['date'],classification='overnight_into_leave',
                conclusion=f'Nachtschicht endet am modellierten U-Tag; Überlappung ab 00:00: {seconds/3600:g} lokale Stunden. Kein Importfehler, keine automatische Verschiebung oder Löschung.',
                evidence=dict(shift=dict(entry),leave=leaves,shift_sources=proofs(entry['id']),
                              leave_sources=[proofs(l['id']) for l in leaves]))
        elif r['code']=='DST_UNRESOLVED':
            entry=db.execute("SELECT * FROM historical_entries WHERE employee_id=? AND branch_id=? AND date=? AND kind='shift'",(p['employee'],p['branch'],p['date'])).fetchone()
            begin,end=datetime.fromisoformat(entry['start_local']),datetime.fromisoformat(entry['end_local'])
            candidates=sorted(t.isoformat() for t in utc_candidates(end))
            classification='nonexistent_end' if not candidates else 'ambiguous_end'
            finding.update(employee_id=entry['employee_id'],date=entry['date'],classification=classification,
                conclusion=f"Ende {end.isoformat()} liegt in der übersprungenen Stunde der Sommerzeitumstellung; kein gültiger UTC-Zeitpunkt." if not candidates else f"Ende {end.isoformat()} liegt in der doppelt vorkommenden Stunde der Winterzeitumstellung; zwei UTC-Zeitpunkte möglich.",
                evidence=dict(shift=dict(entry),end_utc_candidates=candidates,source_proofs=proofs(entry['id'])),
                decision='Lokale Originalzeit erhalten; bis zur fachlichen Klärung nicht für Dauer-/Arbeitszeitlabels freigeben.')
        else:
            rows=[dict(row) for row in db.execute("SELECT * FROM employee_details WHERE category='Abwesenheiten' AND reference_id IN (?,?)",(p['previous'],p['current']))]
            a,b=[json.loads(row['attributes']) for row in rows]
            finding.update(employee_id=a['mitarbeiter_id'],date=max(a['von'],b['von'])[:10],classification='overlapping_absence_records',
                conclusion=f"{a['eintrag_id']} ({a['typ']}, {a['status']}) und {b['eintrag_id']} ({b['typ']}, {b['status']}) überlappen von {max(a['von'],b['von'])[:10]} bis {min(a['bis'],b['bis'])[:10]} einschließlich. Verschiedene Einträge, keine identischen Dubletten; außerhalb der Historie bis Oktober 2026.",
                evidence=rows,decision='Status und Priorität fachlich klären. Beantragt ist keine bestätigte Sperre; bestätigte Sperrintervalle künftig als Vereinigungsmenge statt doppelt zählen.')
        findings.append(finding)
    (directory/'investigation.json').write_text(json.dumps(findings,ensure_ascii=False,indent=2),encoding='utf-8')
    flat=[{k:(json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v) for k,v in row.items()} for row in findings]
    fields=['issue_id','code','location','source_id','employee_id','date','classification','conclusion','decision','evidence']
    write_csv(directory/'investigation.csv',flat,fields)
    counts=Counter(f['classification'] for f in findings)
    lines=['# Untersuchung der Qualitätsbefunde','', '| Klassifikation | Anzahl |','|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in counts.items()]
    lines += ['', '## Einzelbefunde', '']
    lines += [f"- {f['code']} · {f['employee_id']} · {f['date']}: {f['conclusion']}" for f in findings]
    lines += ['', 'Vollständige Quellnachweise und Statusangaben stehen in investigation.json und investigation.csv. Es wurden keine Rohdaten oder Quellzeiten korrigiert.',
              '', '## Trainingseignung', '',
              'Für einen technischen Random-Forest-Demonstrator mit synthetischen Nachfragezielwerten bedingt geeignet, sofern zeitliche Validierung und ausschließlich zum Prognosezeitpunkt bekannte Merkmale verwendet werden.',
              'Für das Training eines Modells des notwendigen bzw. optimalen Personalbestands noch nicht geeignet: bestätigte Personalbedarfslabels, Serviceziele und historische Gültigkeiten fehlen. Planbesetzung darf nur als Planbesetzung modelliert werden.',
              'Die 19 ungeklärten Zeitpunkte sind für genaue Dauerlabels nicht freigegeben; die 15 Schicht/U-Konflikte sind keine freigegebenen Trainingslabels. Es existiert noch kein Trainingsdatenexport. Eine Nachfrageprognose benötigt diese Personaldaten nicht als Ziel.',
              'Synthetische Bestellungen des vorherzusagenden Zeitfensters sind keine vorab bekannten Eingaben. Keine Aussage zur Leistung auf realen Restaurantdaten möglich.']
    (directory/'investigation.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return counts
