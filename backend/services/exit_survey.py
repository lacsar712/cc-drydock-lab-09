"""出坞贯验 service."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one
from services.dock_gate import DD_F09_GATE_LOCK, bind_survey_conclusion
from services.hull_thickness import list_readings
from services.repair_ticket import list_work_orders
from services.seaworth_cert import list_certificates


def list_surveys(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT e.*, s.ship_name, s.imo_code,
               g.stamp_no AS stamp_no, g.stamp_kind AS stamp_kind,
               g.ticket_no AS gate_ticket_no, g.gate_key AS gate_key,
               g.conclusion AS snapshot_conclusion, g.eligible AS gate_eligible
        FROM exit_surveys e
        JOIN ships s ON s.id = e.ship_id
        LEFT JOIN dock_gate_snapshots g ON g.survey_id = e.id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE e.ship_id = ? ORDER BY e.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY e.id DESC")


def build_checklist(ship_id: int) -> dict[str, bool]:
    readings = list_readings(ship_id)
    thickness_ok = all(r.get("verdict") != "不合格" for r in readings)
    open_wo = [w for w in list_work_orders(ship_id) if w.get("status") != "已关闭"]
    hull_ok = len(open_wo) == 0
    certs = list_certificates(ship_id)
    cert_ready = any(c.get("status") == "正式" for c in certs)
    return {
        "hull_repair": hull_ok,
        "thickness_ok": thickness_ok,
        "cert_ready": cert_ready,
    }


def create_survey(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    ship_id = int(payload["ship_id"])
    checklist = build_checklist(ship_id)
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        sid = execute(
            conn,
            """
            INSERT INTO exit_surveys
            (ship_id, survey_no, checklist_json, result, surveyed_by, surveyed_at, gate_clearance)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id,
                payload["survey_no"],
                json.dumps(checklist, ensure_ascii=False),
                "待贯验",
                None,
                None,
                "未放行",
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "create", "exit_surveys", sid, payload["survey_no"], now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (sid,)) or {}


def complete_survey(survey_id: int, actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    binding: dict[str, Any] = {}
    # drydock-09 抢锁：与坞态抬升写口共用 DD_F09_GATE_LOCK，同刻不双成
    with DD_F09_GATE_LOCK, connect() as conn:
        row = fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (survey_id,))
        if not row:
            raise ValueError("贯验单不存在")
        checklist = json.loads(row["checklist_json"])
        all_ok = all(checklist.values())
        result = "通过" if all_ok else "不通过"
        gate = "已放行" if all_ok else "未放行"
        execute(
            conn,
            """
            UPDATE exit_surveys
            SET result = ?, surveyed_by = ?, surveyed_at = ?, gate_clearance = ?
            WHERE id = ?
            """,
            (result, actor, now, gate, survey_id),
        )
        updated = fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (survey_id,))
        # drydock-09：结论章闸键与名册坞态在同一事务绑票——
        # 快照拒回刷、驳回章编号写入名册备注、结论章与坞态芯片同票；
        # 通过时由闸绑定置「已出坞」，不通过时名册不得抬适航。
        binding = bind_survey_conclusion(
            conn,
            ship_id=int(updated["ship_id"]),
            survey_row=updated,
            actor=actor,
            now=now,
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "complete", "exit_surveys", survey_id, result, now),
        )
    with connect() as conn:
        result_row = fetch_one(conn, "SELECT * FROM exit_surveys WHERE id = ?", (survey_id,)) or {}
    result_row["dd_f09_binding"] = {
        k: binding.get(k) for k in ("stamp_no", "stamp_kind", "ticket_no", "gate_key", "eligible")
    }
    return result_row