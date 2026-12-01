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
        db.executescript("""
        CREATE TABLE IF NOT EXISTS doctors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            specialty TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS ct_series (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
            visit_id INTEGER REFERENCES visits(id) ON DELETE SET NULL,
            study_uid TEXT NOT NULL,
            series_uid TEXT NOT NULL,
            study_date TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            slice_count INTEGER NOT NULL CHECK(slice_count>0),
            storage_key TEXT NOT NULL UNIQUE,
            imported_at TEXT NOT NULL DEFAULT (datetime('now')),
            UNIQUE(patient_id, series_uid)
        );
        CREATE INDEX IF NOT EXISTS idx_ct_series_patient ON ct_series(patient_id, imported_at);
        """)
        db.executescript("""
        CREATE TABLE IF NOT EXISTS ai_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ct_series_id INTEGER NOT NULL REFERENCES ct_series(id) ON DELETE RESTRICT,
            model TEXT NOT NULL,
            variant TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL CHECK(status IN ('queued','running','completed','failed','unavailable')),
            checkpoint TEXT NOT NULL DEFAULT '',
            result_json TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT '',
            started_at TEXT NOT NULL DEFAULT (datetime('now')),
            completed_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_ai_runs_series ON ai_runs(ct_series_id, id);
        """)
        visit_columns = {row["name"] for row in db.execute("PRAGMA table_info(visits)")}
        if "doctor_id" not in visit_columns:
            db.execute("ALTER TABLE visits ADD COLUMN doctor_id INTEGER REFERENCES doctors(id)")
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

def add_visit(patient_id, date, reason, doctor_id, notes):
    """Link visit to a registered doctor; save name snapshot for history."""
    with connect() as db:
        doctor = db.execute(
            "SELECT id, full_name FROM doctors WHERE id=? AND active=1", (doctor_id,)
        ).fetchone()
        if doctor is None:
            raise ValueError("Hãy chọn bác sĩ hợp lệ trong danh mục.")
        db.execute(
            "INSERT INTO visits (patient_id,visit_date,reason,clinician,notes,doctor_id) VALUES (?,?,?,?,?,?)",
            (patient_id, date, reason.strip(), doctor["full_name"], notes.strip(), doctor["id"]),
        )

def list_doctors(active_only=False):
    with connect() as db:
        return db.execute(
            "SELECT * FROM doctors " + ("WHERE active=1 " if active_only else "") +
            "ORDER BY full_name COLLATE NOCASE, id"
        ).fetchall()

def save_doctor(info, doctor_id=None):
    fields = ("code", "full_name", "specialty", "phone")
    values = [str(info.get(k, "")).strip() for k in fields]
    if not values[0] or not values[1]:
        raise ValueError("Mã bác sĩ và họ tên không được để trống.")
    active = int(bool(info.get("active", True)))
    with connect() as db:
        if doctor_id is None:
            cursor = db.execute(
                "INSERT INTO doctors (code,full_name,specialty,phone,active) VALUES (?,?,?,?,?)",
                (*values, active),
            )
            return cursor.lastrowid
        db.execute(
            "UPDATE doctors SET code=?,full_name=?,specialty=?,phone=?,active=? WHERE id=?",
            (*values, active, doctor_id),
        )
        return doctor_id

def patient_visits(patient_id):
    return visits_for(patient_id)

def get_patient(patient_id):
    with connect() as connection:
        return connection.execute("SELECT * FROM patients WHERE id=?", (patient_id,)).fetchone()

def list_ct_series(patient_id=None):
    sql = """SELECT s.*, p.code AS patient_code, p.full_name AS patient_name
             FROM ct_series AS s JOIN patients AS p ON p.id=s.patient_id"""
    params = []
    if patient_id is not None:
        sql += " WHERE s.patient_id=?"
        params.append(patient_id)
    sql += " ORDER BY s.imported_at DESC, s.id DESC"
    with connect() as connection:
        return connection.execute(sql, params).fetchall()

def add_ct_series(patient_id, visit_id, meta, storage_key):
    """Persist a locally copied and confirmed anonymized CT series."""
    with connect() as connection:
        patient = connection.execute(
            "SELECT id FROM patients WHERE id=?", (patient_id,)
        ).fetchone()
        if not patient:
            raise ValueError("Không tìm thấy hồ sơ bệnh nhân.")
        if visit_id is not None:
            visit = connection.execute(
                "SELECT id FROM visits WHERE id=? AND patient_id=?",
                (visit_id, patient_id),
            ).fetchone()
            if not visit:
                raise ValueError("Lần khám không thuộc bệnh nhân được chọn.")
        cursor = connection.execute(
            """INSERT INTO ct_series
               (patient_id,visit_id,study_uid,series_uid,study_date,description,
                slice_count,storage_key)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                patient_id, visit_id, meta["study_uid"], meta["series_uid"],
                meta.get("study_date", ""), meta.get("description", ""),
                meta["slice_count"], storage_key,
            ),
        )
        return cursor.lastrowid

def list_ai_runs(ct_series_id):
    with connect() as conn:
        return conn.execute(
            "SELECT * FROM ai_runs WHERE ct_series_id=? ORDER BY id DESC", (ct_series_id,)
        ).fetchall()

def create_ai_run(series_id, model, variant="", checkpoint=""):
    with connect() as conn:
        row = conn.execute("SELECT id FROM ct_series WHERE id=?", (series_id,)).fetchone()
        if row is None:
            raise ValueError("Không tìm thấy CT series.")
        cur = conn.execute(
            "INSERT INTO ai_runs(ct_series_id,model,variant,status,checkpoint) VALUES (?,?,?,?,?)",
            (series_id, model, variant, "queued", checkpoint),
        )
        return cur.lastrowid

def finish_ai_run(run_id, status, result=None, error=""):
    import json
    if status not in ("running", "completed", "failed", "unavailable"):
        raise ValueError("Trạng thái AI không hợp lệ.")
    result_json = json.dumps(result or {}, ensure_ascii=False, allow_nan=False)
    with connect() as conn:
        conn.execute(
            """UPDATE ai_runs SET status=?,result_json=?,error=?,
               completed_at=CASE WHEN ?='running' THEN '' ELSE datetime('now') END
               WHERE id=?""",
            (status, result_json, str(error)[:2000], status, run_id),
        )

def mark_interrupted_ai_run(run_id):
    """Manually mark an abandoned run as failed after verifying no process runs."""
    with connect() as conn:
        cur = conn.execute(
            """UPDATE ai_runs SET status='failed',
               error='Tác vụ được đánh dấu thất bại sau khi tiến trình không khởi động hoặc bị gián đoạn.',
               completed_at=datetime('now')
               WHERE id=? AND status IN ('queued','running')""",
            (run_id,),
        )
        return cur.rowcount > 0
