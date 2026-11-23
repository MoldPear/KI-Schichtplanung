import json
from datetime import date, datetime, time
from openpyxl import load_workbook


def scalar(value):
    return value.isoformat() if isinstance(value, (date, datetime, time)) else value


def read_workbook(path):
    """Alle belegten Zeilen einschließlich Formeln und zusätzlicher Spalten."""
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        return {sheet.title: [(i, [scalar(c) for c in row])
                              for i, row in enumerate(sheet.values, 1)
                              if any(c is not None for c in row)] for sheet in workbook}
    finally:
        workbook.close()


def records(rows):
    headers = rows[0][1]
    for number, values in rows[1:]:
        yield number, {str(k): v for k, v in zip(headers, values) if k is not None}


def json_text(value):
    return json.dumps(value, ensure_ascii=False, default=str)
