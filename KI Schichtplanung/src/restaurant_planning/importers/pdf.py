"""Konservativer PDF-Importer: Zeilenformat + geometrische Monatsmatrix.

Unbekannte Layouts bleiben zur manuellen Prüfung erhalten. Kein Namens-Fuzzy-Match.
"""
import re
from datetime import date
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import pymupdf as fitz


def extract_zip(archive, destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    result = []
    with ZipFile(archive) as z:
        if sum(i.file_size for i in z.infolist()) > 512 * 1024 * 1024:
            raise ValueError("ZIP überschreitet 512 MiB Entpacklimit")
        for member in z.infolist():
            name = member.filename.replace("\\", "/")
            p = PurePosixPath(name)
            if p.is_absolute() or ".." in p.parts or ":" in name:
                raise ValueError(f"Unsicherer ZIP-Pfad: {name}")
            if member.is_dir() or p.suffix.lower() != ".pdf":
                continue
            target = destination.joinpath(*p.parts).resolve()
            if not target.is_relative_to(destination):
                raise ValueError("ZIP-Pfad außerhalb des Zielordners")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(member))
            result.append(target)
    return result


def parse_page(page):
    """Liefert Kandidaten und ungeklärte Textstellen; Datum/ID stets explizit."""
    text = page.get_text("text", sort=True)
    candidates, unresolved = [], []
    # Sicher lesbare vollständige Zeile, unabhängig von Zeilenumbruch im PDF.
    pattern = re.compile(r"(?P<date>\d{2}\.\d{2}\.\d{4}|\d{4}-\d{2}-\d{2})\s+"
                         r"(?P<branch>F\d{2})\s+(?P<employee>M\d{4})\s+"
                         r"(?P<start>\d{1,2}:\d{2})\s*[-–\s]\s*(?P<end>\d{1,2}:\d{2})")
    for line in text.splitlines():
        m = pattern.fullmatch(line.strip())
        if m:
            candidates.append(m.groupdict())
        elif re.search(r"M\d{4}|\d{1,2}:\d{2}", line):
            unresolved.append(line)
    # Monatsmatrix: Datumsspalten, ID-Zeilen und zwei übereinanderstehende Zeiten.
    if not candidates:
        words = page.get_text("words", sort=True)
        dates = [(w, re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", w[4])) for w in words]
        dates = [w for w, m in dates if m]
        ids = [w for w in words if re.fullmatch(r"M\d{4}", w[4])]
        branches = set(re.findall(r"\bF\d{2}\b", text))
        if dates and ids and len(branches) == 1:
            for idx, emp in enumerate(ids):
                bottom = ids[idx + 1][1] if idx + 1 < len(ids) else page.rect.height
                for dw in dates:
                    times = [w for w in words if emp[1] - 1 <= w[1] < bottom - 1
                             and abs((w[0]+w[2]-dw[0]-dw[2])/2) < 12
                             and re.fullmatch(r"\d{1,2}:\d{2}", w[4])]
                    if len(times) == 2:
                        candidates.append(dict(date=dw[4], branch=next(iter(branches)),
                                               employee=emp[4], start=times[0][4], end=times[1][4]))
            # Retain the full page for review even when geometry found candidates.
    return candidates, unresolved, text


def parse_original_matrix(page):
    """Geliefertes Monatslayout: vollständiger Zeitraum, Kurzdaten und Namenszeilen.

    Kein Excel-Inhalt fließt in die Erkennung ein. Jede belegte Matrixzelle wird
    vollständig geprüft; Namen werden erst anschließend über Stammdaten aufgelöst.
    """
    text = page.get_text('text', sort=True)
    period = re.search(r'Dienstplan vom (\d{2})\.(\d{2})\. bis (\d{2})\.(\d{2})\.(\d{4})', text)
    branches = set(re.findall(r'\bF\d{2}\b', text))
    if not period or len(branches) != 1:
        return None
    words = page.get_text('words')
    year = int(period[5])
    headers = sorted([w for w in words if re.fullmatch(r'\d{2}\.\d{2}\.', w[4]) and w[1]>70], key=lambda w:w[0])
    errors, entries = [], []
    if len(headers)<28 or len({round(w[1]) for w in headers})!=1:
        return [], ['Datumskopf unvollständig oder mehrdeutig'], text
    centers = [(w[0]+w[2])/2 for w in headers]
    spacing = min(b-a for a,b in zip(centers,centers[1:]))
    left = centers[0]-spacing/2
    names = {}
    for w in words:
        if w[0]<left and w[1]>headers[0][3]:
            names.setdefault(round(w[1],1),[]).append(w)
    rows = []
    for _, ws in sorted(names.items()):
        name = ' '.join(w[4] for w in sorted(ws,key=lambda w:w[0]))
        if ',' in name and not name.startswith('U ='):
            rows.append((sum((w[1]+w[3])/2 for w in ws)/len(ws),name))
    if not rows:
        return [], ['Keine Namenszeilen erkannt'], text
    row_step = min(b[0]-a[0] for a,b in zip(rows,rows[1:])) if len(rows)>1 else 17.3
    cells = {}
    for w in words:
        x,y=(w[0]+w[2])/2,(w[1]+w[3])/2
        if x<left or y<=headers[0][3] or y>rows[-1][0]+row_step/2:
            continue
        if y<rows[0][0]-row_step/2: continue
        ri=min(range(len(rows)), key=lambda i:abs(rows[i][0]-y))
        ci=min(range(len(centers)), key=lambda i:abs(centers[i]-x))
        if abs(centers[ci]-x)>spacing/2 or abs(rows[ri][0]-y)>row_step/2:
            errors.append(f'Token außerhalb Zellraster: {w[4]}')
            continue
        cells.setdefault((ri,ci),[]).append(w)
    for (ri,ci), ws in sorted(cells.items()):
        tokens=[w[4] for w in sorted(ws,key=lambda w:(w[1],w[0]))]
        day,month=map(int,headers[ci][4].strip('.').split('.'))
        try:
            when=date(year,month,day).isoformat()
        except ValueError:
            errors.append(f'Ungültiges Kopfdatum: {headers[ci][4]}'); continue
        location=f'{rows[ri][1]}:{when}'
        if tokens==['U']:
            value='U'
        elif len(tokens)==2 and all(re.fullmatch(r'\d{2}:\d{2}', t) for t in tokens):
            value='\n'.join(tokens)
        else:
            errors.append(f'{location}: unerwartete Zelle {tokens}'); continue
        entries.append(dict(date=when,branch=next(iter(branches)),name=rows[ri][1],value=value,cell=location))
    return entries, errors, text
