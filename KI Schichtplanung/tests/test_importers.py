from zipfile import ZipFile
import pytest
import pymupdf
from openpyxl import Workbook
from restaurant_planning.importers.excel import read_workbook
from restaurant_planning.importers.pdf import extract_zip, parse_page


def test_excel_all_sheets_formulas_extra_cells(tmp_path):
    path = tmp_path/'source.xlsx'
    w = Workbook()
    w.active.append(['id',None])
    w.active.append(['M0001','=1+1','Zusatzinformation'])
    w.create_sheet('Weitere Angaben').append(['Hinweis'])
    w.save(path)
    result = read_workbook(path)
    assert len(result) == 2
    assert result['Sheet'][1] == (2,['M0001','=1+1','Zusatzinformation'])


@pytest.mark.parametrize('name',['../outside.pdf','/outside.pdf','C:/outside.pdf','..\\outside.pdf'])
def test_zip_traversal(tmp_path,name):
    path = tmp_path/'archive.zip'
    with ZipFile(path,'w') as z: z.writestr(name,b'test')
    with pytest.raises(ValueError): extract_zip(path,tmp_path/'extract')
    assert not (tmp_path/'outside.pdf').exists()


def test_pdf_explicit_line_and_unknown(tmp_path):
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((40,40),'01.11.2025 F01 M0001 19:00 - 02:00')
        page.insert_text((40,65),'M9999 unlesbar 25:99')
        candidates, unresolved, text = parse_page(page)
    assert candidates[0]['employee'] == 'M0001'
    assert candidates[0]['end'] == '02:00'
    assert unresolved and 'M9999' in text


def test_pdf_blank_page_requires_review():
    with pymupdf.open() as doc:
        candidates, _, text = parse_page(doc.new_page())
    assert not candidates and not text


def test_zip_extract_only_pdf(tmp_path):
    path=tmp_path/'archive.zip'
    with ZipFile(path,'w') as z:
        z.writestr('nested/one.pdf',b'pdf')
        z.writestr('notes.txt',b'notes')
    files=extract_zip(path,tmp_path/'extract')
    assert len(files)==1 and files[0].read_bytes()==b'pdf'


def test_pdf_matrix_coordinates():
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_text((20,30),'F01')
        page.insert_text((150,60),'01.11.2025')
        page.insert_text((20,100),'M0001')
        page.insert_text((165,100),'19:00')
        page.insert_text((165,114),'02:00')
        candidates, unresolved, _ = parse_page(page)
    assert candidates and candidates[0]['date']=='01.11.2025'
    assert candidates[0]['start']=='19:00' and candidates[0]['end']=='02:00'
    assert unresolved  # Matrix bleibt trotz Kandidaten manuell prüfpflichtig.


def test_pdf_zip_pipeline(importer,tmp_path):
    archive=tmp_path/'plans.zip'
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_text((40,40),'01.11.2025 F01 M0001 19:00 - 02:00')
        content=doc.tobytes()
    with ZipFile(archive,'w') as z: z.writestr('one.pdf',content)
    importer.pdf_zip(archive,tmp_path/'interim')
    row=importer.db.execute('SELECT * FROM historical_entries').fetchone()
    assert row['end_local']=='2025-11-02T02:00:00'
    assert row['data_origin']=='unknown'
    assert importer.db.execute("SELECT COUNT(*) FROM issues WHERE code='PDF_COUNT'").fetchone()[0]==1


def test_shift_link_and_overnight(importer):
    importer.historical(1,'test','M0001','F01','2025-11-01','19:00\n02:00')
    row = importer.db.execute('SELECT * FROM historical_entries').fetchone()
    assert row['employee_id']=='M0001'
    assert row['end_local']=='2025-11-02T02:00:00'


@pytest.mark.parametrize('employee,branch,value', [('M9999','F01','06:00\n14:00'),('M0001','F99','06:00\n14:00'),('M0001','F01','26:00\n14:00'),('M0001','F01','unklar')])
def test_invalid_rows_quarantined(importer,employee,branch,value):
    importer.historical(1,'test',employee,branch,'2025-11-01',value)
    assert importer.db.execute('SELECT COUNT(*) FROM historical_entries').fetchone()[0]==0
    assert importer.db.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0]==1


def test_duplicate_not_silently_imported(importer):
    for _ in range(2): importer.historical(1,'test','M0001','F01','2025-11-01','06:00\n14:00')
    assert importer.db.execute('SELECT COUNT(*) FROM historical_entries').fetchone()[0]==1
    assert importer.db.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0]==1


def test_leave_not_shift(importer):
    importer.historical(1,'test','M0001','F01','2025-11-01','U')
    row=importer.db.execute('SELECT * FROM historical_entries').fetchone()
    assert row['kind']=='simulated_leave' and row['start_local'] is None


def test_duplicate_leave_quarantined(importer):
    for _ in range(2): importer.historical(1,'test','M0001','F01','2025-11-01','U')
    assert importer.db.execute('SELECT COUNT(*) FROM historical_entries').fetchone()[0]==1
    assert importer.db.execute('SELECT COUNT(*) FROM quarantine').fetchone()[0]==1


def test_name_mismatch_explicit(importer):
    importer.historical(1,'test','M0001','F01','2025-11-01','06:00\n14:00',name='Anderer Name')
    assert importer.db.execute("SELECT COUNT(*) FROM issues WHERE code='NAME_MISMATCH'").fetchone()[0]==1
