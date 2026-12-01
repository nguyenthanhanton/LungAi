"""Local research database. Not approved for storing identifiable clinical data."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

def database_path():
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    folder = base / "LungAI"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "lungai.sqlite3"

@contextmanager
def connect():
    """Commit or roll back a transaction, then always close the SQLite file.

    sqlite3.Connection.__exit__ alone does not close the file on Windows.
    """
    connection = sqlite3.connect(database_path(), timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            yield connection
    finally:
        connection.close()

def initialize():
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS patients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            birth_date TEXT NOT NULL DEFAULT '',
            sex TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            smoking_history TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS visits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
            visit_date TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            clinician TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_visits_patient ON visits(patient_id, visit_date);
        """)
        # Safe additive migration for databases created by earlier LungAI versions.
        columns = {row["name"] for row in db.execute("PRAGMA table_info(patients)")}
        for name in (
            "smoking_status", "smoking_years", "smoking_frequency",
            "cigarettes_per_day", "years_since_quit"
        ):
            if name not in columns:
                db.execute(f"ALTER TABLE patients ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")

def list_patients(query=""):
    q = "%" + query.strip().replace("%", r"\%").replace("_", r"\_") + "%"
    with connect() as db:
        return db.execute(
            "SELECT * FROM patients WHERE code LIKE ? ESCAPE '\\' OR full_name LIKE ? ESCAPE '\\' OR phone LIKE ? ESCAPE '\\' ORDER BY id DESC",
            (q, q, q),
        ).fetchall()

def save_patient(info, patient_id=None):
    fields = ("code", "full_name", "birth_date", "sex", "phone", "smoking_history", "notes", "smoking_status", "smoking_years", "smoking_frequency", "cigarettes_per_day", "years_since_quit")
    values = [str(info.get(k, "")).strip() for k in fields]
    if not values[0] or not values[1]:
        raise ValueError("Mã bệnh nhân và họ tên không được để trống.")
    with connect() as db:
        if patient_id is None:
            cursor = db.execute(
                f"INSERT INTO patients ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})",
                values,
            )
            return cursor.lastrowid
        db.execute(
            "UPDATE patients SET " + ",".join(f"{k}=?" for k in fields) +
            ", updated_at=datetime('now') WHERE id=?",
            (*values, patient_id),
        )
        return patient_id

def visits_for(patient_id):
    with connect() as db:
        return db.execute(
            "SELECT * FROM visits WHERE patient_id=? ORDER BY visit_date DESC, id DESC",
            (patient_id,),
        ).fetchall()

def add_visit(patient_id, date, reason, clinician, notes):
    with connect() as db:
        db.execute(
            "INSERT INTO visits (patient_id,visit_date,reason,clinician,notes) VALUES (?,?,?,?,?)",
            (patient_id, date, reason.strip(), clinician.strip(), notes.strip()),
        )
