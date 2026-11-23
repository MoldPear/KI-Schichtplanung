import hashlib
import json
from pathlib import Path
import pytest
from restaurant_planning.pipeline import ROOT, run
from restaurant_planning.storage import connect


@pytest.fixture(scope='module')
def imported(tmp_path_factory):
    folder=tmp_path_factory.mktemp('integration')
    raw=ROOT/'data/raw'
    if not list(raw.rglob('*.xlsx')): pytest.skip('Echte Quelldateien nicht vorhanden')
    hashes={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in raw.rglob('*') if p.is_file()}
    summary=run(raw,folder/'planning.sqlite',folder/'reports')
    yield folder,summary,hashes


def test_real_source_counts_and_links(imported):
    folder,summary,_=imported
    with connect(folder/'planning.sqlite') as db:
        assert int(summary['counts']['employees'])==173
        assert int(summary['counts']['branches'])==4
        assert int(summary['counts']['demand'])==365*4*6
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute("SELECT COUNT(*) FROM historical_entries WHERE kind='shift' AND substr(start_local,1,10)!=substr(end_local,1,10)").fetchone()[0]>0
        assert db.execute("SELECT COUNT(*) FROM demand WHERE data_origin!='synthetic'").fetchone()[0]==0


def test_raw_unchanged(imported):
    _,_,hashes=imported
    assert all(hashlib.sha256(p.read_bytes()).hexdigest()==digest for p,digest in hashes.items())


def test_all_master_detail_sheets_accounted(imported):
    folder,_,_=imported
    with connect(folder/'planning.sqlite') as db:
        for sheet in ('Qualifikationen','Verfügbarkeit','Schulzeiten','Standortwechsel','Abwesenheiten','Schulungen','Abrufvereinbarungen','Abruf-Referenzfenster'):
            raw=db.execute('SELECT COUNT(*) FROM raw_rows r JOIN sources s ON s.id=r.source_id WHERE s.kind=\'master\' AND r.sheet=? AND row_number>1',(sheet,)).fetchone()[0]
            count=db.execute('SELECT COUNT(*) FROM employee_details WHERE category=?',(sheet,)).fetchone()[0]
            assert count==raw


def test_report_has_provenance_and_conflicts(imported):
    folder,_,_=imported
    report=json.loads((folder/'reports/validation.json').read_text(encoding='utf-8'))
    has_zip=bool(list((ROOT/'data/raw').rglob('*.zip')))
    assert len(report['sources'])==(16 if has_zip else 3)
    assert ('PDF_ZIP_MISSING' in report['issues_by_code']) != has_zip
    assert 'SHIFT_ON_LEAVE' in report['issues_by_code']
    assert all(len(s['sha256'])==64 for s in report['sources'])


def test_idempotent(imported):
    folder,first,_=imported
    second=run(ROOT/'data/raw',folder/'planning.sqlite',folder/'reports')
    assert {k:v for k,v in first['counts'].items() if k!='imported_at_utc'}=={k:v for k,v in second['counts'].items() if k!='imported_at_utc'}


def test_failed_import_preserves_database(tmp_path):
    raw=tmp_path/'raw'; raw.mkdir()
    (raw/'Personalstammdaten_corrupt.xlsx').write_bytes(b'broken')
    database=tmp_path/'existing.sqlite'; database.write_bytes(b'existing database')
    with pytest.raises(Exception): run(raw,database,tmp_path/'reports')
    assert database.read_bytes()==b'existing database'
