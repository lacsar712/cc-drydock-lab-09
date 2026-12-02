"""SQLite connection and schema helpers for 坞检台."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

DATA_DIR = Path(os.environ.get("DRYDOCK_DATA", "/data"))
DB_PATH = DATA_DIR / "drydock.sqlite3"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ships (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    imo_code TEXT NOT NULL UNIQUE,
    ship_name TEXT NOT NULL,
    ship_type TEXT NOT NULL,
    gross_tonnage REAL NOT NULL,
    flag_state TEXT NOT NULL,
    dock_status TEXT NOT NULL DEFAULT '在港待坞',
    last_drydock_at TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dock_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    apply_no TEXT NOT NULL UNIQUE,
    planned_berth TEXT NOT NULL,
    planned_start TEXT NOT NULL,
    planned_end TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待排坞',
    applicant TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS thickness_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    zone_code TEXT NOT NULL,
    plate_side TEXT NOT NULL,
    reading_mm REAL NOT NULL,
    min_allow_mm REAL NOT NULL,
    gauge_serial TEXT,
    taken_at TEXT NOT NULL,
    measured_by TEXT NOT NULL,
    verdict TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS defect_grades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    defect_code TEXT NOT NULL,
    location TEXT NOT NULL,
    grade TEXT NOT NULL,
    description TEXT NOT NULL,
    linked_reading_id INTEGER REFERENCES thickness_readings(id),
    status TEXT NOT NULL DEFAULT '待复核',
    graded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS repair_work_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    wo_no TEXT NOT NULL UNIQUE,
    defect_id INTEGER REFERENCES defect_grades(id),
    trade TEXT NOT NULL,
    scope_text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待派发',
    dispatcher TEXT,
    started_at TEXT,
    closed_at TEXT
);

CREATE TABLE IF NOT EXISTS seaworth_certificates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    cert_no TEXT NOT NULL UNIQUE,
    cert_kind TEXT NOT NULL,
    issued_at TEXT,
    issued_by TEXT,
    void_reason TEXT,
    superseded_by INTEGER REFERENCES seaworth_certificates(id),
    status TEXT NOT NULL DEFAULT '草案',
    remarks TEXT
);

CREATE TABLE IF NOT EXISTS detention_vault (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    vault_tag TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    held_items TEXT NOT NULL,
    placed_at TEXT NOT NULL,
    released_at TEXT,
    status TEXT NOT NULL DEFAULT '扣留中'
);

CREATE TABLE IF NOT EXISTS exit_surveys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_no TEXT NOT NULL UNIQUE,
    checklist_json TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '待贯验',
    surveyed_by TEXT,
    surveyed_at TEXT,
    gate_clearance TEXT NOT NULL DEFAULT '未放行'
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id INTEGER,
    detail TEXT,
    created_at TEXT NOT NULL
);

-- drydock-09 主能力：贯验未过禁抬坞态闸（工程形态 A：坞检快照表闸键 + 已过可抬集合读集）
-- 骨签：drydock-09-贯验未过禁抬坞态闸
CREATE TABLE IF NOT EXISTS dock_gate_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_id INTEGER NOT NULL REFERENCES exit_surveys(id),
    survey_no TEXT NOT NULL,
    conclusion TEXT NOT NULL,
    gate_clearance TEXT NOT NULL,
    stamp_no TEXT NOT NULL,
    stamp_kind TEXT NOT NULL,
    ticket_no TEXT NOT NULL UNIQUE,
    gate_key TEXT NOT NULL UNIQUE,
    eligible INTEGER NOT NULL DEFAULT 0,
    bone_tag TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- 结论章与坞态芯片同票：每次坞态芯片签发都绑定快照票号/章号
CREATE TABLE IF NOT EXISTS dock_state_chips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_id INTEGER NOT NULL,
    ticket_no TEXT NOT NULL,
    stamp_no TEXT NOT NULL,
    chip_no TEXT NOT NULL UNIQUE,
    target_status TEXT NOT NULL,
    actor TEXT,
    issued_at TEXT NOT NULL,
    bone_tag TEXT NOT NULL
);

-- 未过偷抬的「未过旁影」：恒红审计轨，绝不作为可抬读集（旁路与快照互斥）
CREATE TABLE IF NOT EXISTS dock_gate_shadows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ship_id INTEGER NOT NULL REFERENCES ships(id),
    survey_id INTEGER,
    survey_no TEXT,
    conclusion TEXT,
    attempted_status TEXT NOT NULL,
    ticket_no TEXT,
    stamp_no TEXT,
    gate_key TEXT,
    shadow_kind TEXT NOT NULL DEFAULT '未过旁影',
    mark TEXT NOT NULL DEFAULT '红',
    fingerprint TEXT NOT NULL,
    detail TEXT,
    actor TEXT,
    created_at TEXT NOT NULL,
    bone_tag TEXT NOT NULL
);

-- 同事务双写联查影子对账-09 的对账记录
CREATE TABLE IF NOT EXISTS dock_gate_reconciliations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recon_no TEXT NOT NULL UNIQUE,
    ship_id INTEGER NOT NULL,
    joint_json TEXT NOT NULL,
    consistent INTEGER NOT NULL,
    actor TEXT,
    created_at TEXT NOT NULL,
    bone_tag TEXT NOT NULL
);

-- 快照闸键拒回刷：结论一经贯验落定，快照只追加，禁止 UPDATE/DELETE
CREATE TRIGGER IF NOT EXISTS trg_dd_f09_snapshot_no_update
BEFORE UPDATE ON dock_gate_snapshots
BEGIN
    SELECT RAISE(ABORT, 'drydock-09 坞检快照闸键拒回刷');
END;

CREATE TRIGGER IF NOT EXISTS trg_dd_f09_snapshot_no_delete
BEFORE DELETE ON dock_gate_snapshots
BEGIN
    SELECT RAISE(ABORT, 'drydock-09 坞检快照闸键拒删除');
END;

-- 旁路互斥：未过结论的红影不得被对账/旁路标成「已过绿」
CREATE TRIGGER IF NOT EXISTS trg_dd_f09_shadow_no_fake_green
BEFORE UPDATE OF mark ON dock_gate_shadows
WHEN NEW.mark = '绿' AND OLD.mark <> '绿'
BEGIN
    SELECT RAISE(ABORT, 'drydock-09 未过结论旁影不得标已过绿（旁路与快照互斥）');
END;
"""


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {k: row[k] for k in row.keys()}


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    ensure_data_dir()
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 10000")
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA_SQL)
        # 轻量幂等迁移：早期 drydock-09 中间库可能缺 dock_gate_shadows.conclusion
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(dock_gate_shadows)")}
        if cols and "conclusion" not in cols:
            conn.execute("ALTER TABLE dock_gate_shadows ADD COLUMN conclusion TEXT")


def fetch_all(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, params)
    return [row_to_dict(r) for r in cur.fetchall()]


def fetch_one(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> dict[str, Any] | None:
    cur = conn.execute(sql, params)
    row = cur.fetchone()
    return row_to_dict(row) if row else None


def execute(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> int:
    cur = conn.execute(sql, params)
    return int(cur.lastrowid or 0)