import json
from pathlib import Path
import pytest
import pymupdf
from restaurant_planning.pipeline import ROOT
from restaurant_planning.importers.pdf import parse_original_matrix
from restaurant_planning.reconciliation import reconcile
from restaurant_planning.storage import connect


def test_identical_pdf_retains_single_canonical(importer,tmp_path):
    importer.db.execute("UPDATE sources SET kind='historical_excel' WHERE id=1")
    importer.db.execute("INSERT INTO sources VALUES(2,'pdf','test','historical_pdf')")
    importer.historical(1,'excel','M0001','F01','2025-11-01','19:00\n02:00')
    importer.historical(2,'pdf','M0001','F01','2025-11-01','19:00\n02:00')
    result=reconcile(importer,tmp_path)
    assert result['matched_shifts']==1 and result['pdf_only']==0
    assert importer.db.execute('SELECT COUNT(*) FROM historical_entries').fetchone()[0]==1
    assert importer.db.execute('SELECT COUNT(*) FROM historical_observations').fetchone()[0]==2
    assert importer.db.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0]==0


@pytest.mark.parametrize('changed,expected',[
    ({'value':'19:30\n02:00'},'time'),
    ({'day':'2025-11-02'},'day'),
    ({'branch':'F02'},'branch'),
    ({'employee':'M0002'},'employee')])
def test_differences_staged_without_changing_authority(importer,tmp_path,changed,expected):
    importer.db.execute("UPDATE sources SET kind='historical_excel' WHERE id=1")
    importer.db.execute("INSERT INTO sources VALUES(2,'pdf','test','historical_pdf')")
    importer.db.execute("INSERT INTO branches VALUES('F02','Andere Filiale','{}',1)")
    importer.db.execute("INSERT INTO employees VALUES('M0002','Berta','Test','F01',20,NULL,NULL,'{}',1)")
    args=dict(source=1,location='excel',employee='M0001',branch='F01',day='2025-11-01',value='19:00\n02:00')
    importer.historical(**args)
    importer.historical(**(args|dict(source=2,location='pdf')|changed))
    result=reconcile(importer,tmp_path)
    assert result['matched_shifts']==0 and result['pdf_only']==1 and result['excel_only']==1
    assert all(expected in r['possible_difference'] for r in result['differences'])
    assert importer.db.execute('SELECT COUNT(*) FROM historical_entries').fetchone()[0]==1
    assert importer.db.execute('SELECT COUNT(*) FROM historical_observations WHERE canonical_id IS NULL').fetchone()[0]==1


def test_actual_pdf_full_reconciliation():
    database=ROOT/'data/processed/planning.sqlite'
    if not list((ROOT/'data/raw').glob('*.zip')): pytest.skip('Original-PDF-ZIP fehlt')
    report=json.loads((ROOT/'reports/reconciliation.json').read_text(encoding='utf-8'))
    assert (report['pdf_files'],report['pdf_pages'],report['pdf_unresolved'])==(12,95,0)
    assert report['excel_shifts']==report['pdf_shifts']==report['matched_shifts']==24714
    assert report['matched_leave']==1233 and report['excel_only']==report['pdf_only']==0
    assert len(report['monthly'])==48
    with connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM historical_entries WHERE kind='shift'").fetchone()[0]==24714
        assert db.execute('SELECT COUNT(*) FROM historical_observations WHERE canonical_id IS NULL').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM historical_observations').fetchone()[0]==51894
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_actual_investigation():
    findings=json.loads((ROOT/'reports/investigation.json').read_text(encoding='utf-8'))
    from collections import Counter
    counts=Counter(f['classification'] for f in findings)
    assert counts==dict(nonexistent_end=9,ambiguous_end=10,overnight_into_leave=15,overlapping_absence_records=3)
    for f in findings:
        if f['code']=='SHIFT_ON_LEAVE':
            assert len(f['evidence']['shift_sources'])==2
            assert all(len(proofs)==2 for proofs in f['evidence']['leave_sources'])
        if f['classification']=='ambiguous_end': assert len(f['evidence']['end_utc_candidates'])==2
        if f['classification']=='nonexistent_end': assert not f['evidence']['end_utc_candidates']


def test_actual_matrix_detects_unknown_cell(tmp_path):
    files=list((ROOT/'data/interim').rglob('Schichtplan_2025-11.pdf'))
    if not files: pytest.skip('Original-PDF noch nicht entpackt')
    with pymupdf.open(files[0]) as doc:
        page=doc[0]
        headers=[w for w in page.get_text('words') if w[4]=='01.11.' and w[1]>70]
        page.insert_text((headers[0][0],129),'X',fontsize=5)
        _,errors,_=parse_original_matrix(page)
    assert errors
