"""SQLite-Schema und atomarer Austausch werden zentral verwaltet."""
import sqlite3

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE sources(id INTEGER PRIMARY KEY, path TEXT UNIQUE, sha256 TEXT, kind TEXT);
CREATE TABLE raw_rows(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources(id),
 sheet TEXT, row_number INTEGER, payload TEXT NOT NULL);
CREATE TABLE issues(id INTEGER PRIMARY KEY, severity TEXT, code TEXT, source_id INTEGER,
 location TEXT, message TEXT, payload TEXT);
CREATE TABLE quarantine(id INTEGER PRIMARY KEY, source_id INTEGER, location TEXT, reason TEXT, payload TEXT);
CREATE TABLE branches(filiale_id TEXT PRIMARY KEY NOT NULL, filialname TEXT NOT NULL, attributes TEXT, source_id INTEGER);
CREATE TABLE employees(mitarbeiter_id TEXT PRIMARY KEY NOT NULL, vorname TEXT NOT NULL, nachname TEXT NOT NULL,
 stammfiliale_id TEXT REFERENCES branches(filiale_id), vertragsstunden_woche REAL CHECK(vertragsstunden_woche>=0),
 vertrag_seit TEXT, vertrag_befristet_bis TEXT, attributes TEXT NOT NULL, source_id INTEGER);
CREATE TABLE employee_details(id INTEGER PRIMARY KEY, category TEXT NOT NULL,
 mitarbeiter_id TEXT NOT NULL REFERENCES employees(mitarbeiter_id), reference_id TEXT,
 filiale_id TEXT REFERENCES branches(filiale_id), start_value TEXT, end_value TEXT,
 attributes TEXT NOT NULL, source_id INTEGER, source_row INTEGER);
CREATE TABLE reference_data(id INTEGER PRIMARY KEY, category TEXT, attributes TEXT, source_id INTEGER, source_row INTEGER);
CREATE TABLE historical_entries(id INTEGER PRIMARY KEY,
 employee_id TEXT NOT NULL REFERENCES employees(mitarbeiter_id),
 branch_id TEXT NOT NULL REFERENCES branches(filiale_id), date TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(kind IN ('shift','simulated_leave')),
 start_local TEXT, end_local TEXT, timezone TEXT DEFAULT 'Europe/Berlin', time_status TEXT,
 data_origin TEXT NOT NULL, source_id INTEGER, location TEXT, raw_value TEXT,
 CHECK(kind!='shift' OR (start_local IS NOT NULL AND end_local>start_local)),
 UNIQUE(employee_id,branch_id,date,kind,start_local,end_local));
CREATE INDEX historical_dates ON historical_entries(branch_id,date);
CREATE TABLE historical_observations(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources(id),
 location TEXT, source_kind TEXT, employee_id TEXT REFERENCES employees(mitarbeiter_id),
 branch_id TEXT REFERENCES branches(filiale_id), date TEXT, kind TEXT, start_local TEXT, end_local TEXT,
 raw_value TEXT, canonical_id INTEGER REFERENCES historical_entries(id));
CREATE TABLE pdf_pages(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES sources(id), page_number INTEGER,
 entries INTEGER, shifts INTEGER, leaves INTEGER, unresolved INTEGER);
CREATE UNIQUE INDEX historical_natural_key ON historical_entries(employee_id,branch_id,date,kind,coalesce(start_local,''),coalesce(end_local,''));
CREATE TABLE demand(id INTEGER PRIMARY KEY, branch_id TEXT NOT NULL REFERENCES branches(filiale_id),
 date TEXT NOT NULL, start_local TEXT NOT NULL, end_local TEXT NOT NULL,
 orders INTEGER NOT NULL CHECK(orders>=0), open_hours REAL,
 data_origin TEXT NOT NULL CHECK(data_origin IN ('synthetic','actual','simulated')),
 source_id INTEGER, source_row INTEGER, attributes TEXT,
 UNIQUE(branch_id,start_local,end_local,data_origin));
CREATE INDEX demand_dates ON demand(branch_id,date);
CREATE TABLE import_summary(name TEXT PRIMARY KEY, value TEXT);
"""


def connect(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db
