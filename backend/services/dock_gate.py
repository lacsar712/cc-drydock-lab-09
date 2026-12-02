"""drydock-09 主能力：贯验未过禁抬坞态闸。

工程形态择定 —— **形态 A · 坞检快照闸键轨**（与形态 B 适航旁路账册双写互斥，
本任务只挂被选边读集）：

1. 贯验结论在「贯验完成」同一事务内写入 ``dock_gate_snapshots`` 坞检快照表，
   闸键 ``gate_key`` 只追加、拒回刷（UPDATE/DELETE 由 SQLite 触发器 ABORT）；
2. 船名册坞态写口（``ship_registry.update_ship_status`` →
   :func:`apply_dock_status`）对「适航形态」抬升做 fail-closed 闸判：
   只有该船**最新贯验单**对应 ``conclusion='通过'`` 的快照才进入
   :func:`passed_raise_set`（已过可抬集合）；
3. 结论章编号（驳回章 ``BH-F09-<贯验号>`` / 放行章 ``FG-F09-<贯验号>``）
   与坞态芯片号共用同一 ``ticket_no``（结论章与坞态芯片同票）；
4. 贯验驳回章编号幂等写入 ``ships.notes``（名册备注）；
5. 未过强抬不改正名册坞态，只写 ``dock_gate_shadows`` 未过旁影（恒红），
   影子对账 :func:`reconcile_shadow_09` 同事务双写对账记录并联查；
   旁路影子仅审计，**绝不**作为可抬读集（旁路与快照互斥）。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one

BONE_TAG = "drydock-09-贯验未过禁抬坞态闸"
TAIL_SIGN = "drydock-09"
GATE_CODE = "DD_F09_GATE_BLOCKED"

# drydock-09 抢锁（race_dd_survey_state_09）：贯验驳回事务与坞态抬升闸事务
# 在同一进程内串行化，杜绝「驳回与抬态同刻双成 / 互盖名册」；
# 跨进程并发另由 SQLite BEGIN IMMEDIATE + busy_timeout 兜底。
DD_F09_GATE_LOCK = threading.Lock()

# 择定读轨：快照闸键轨（形态 A）。形态 B（适航旁路账册指纹集）不启用、不挂读。
TRACK_SNAPSHOT = "snapshot"
TRACK_BYPASS_LEDGER = "bypass_ledger"
ACTIVE_TRACK = TRACK_SNAPSHOT
TRACK_FORM = "形态A：坞检快照表闸键 + 已过可抬集合读集（旁路影子仅审计，与快照互斥）"

HAILAN_SHIP_NAME = "海岚号"
SEAWORTHY_TOKEN = "适航"
PASS_CONCLUSION = "通过"
REJECT_CONCLUSION = "不通过"
PENDING_RESULT = "待贯验"


class DockGateBlocked(ValueError):
    """贯验闸拒绝坞态抬升（HTTP 映射 409 + DD_F09_GATE_BLOCKED）。"""

    def __init__(self, message: str, *, code: str = GATE_CODE, **fields: Any) -> None:
        super().__init__(message)
        self.code = code
        self.ship_id = fields.get("ship_id")
        self.survey_id = fields.get("survey_id")
        self.survey_no = fields.get("survey_no")
        self.stamp_no = fields.get("stamp_no")
        self.stamp_kind = fields.get("stamp_kind")
        self.ticket_no = fields.get("ticket_no")
        self.gate_key = fields.get("gate_key")
        self.attempted_status = fields.get("attempted_status")
        self.shadow_id = fields.get("shadow_id")

    def to_payload(self) -> dict[str, Any]:
        return {
            "ok": False,
            "error": str(self),
            "code": self.code,
            "bone_tag": BONE_TAG,
            "tail_sign": TAIL_SIGN,
            "ship_id": self.ship_id,
            "survey_id": self.survey_id,
            "survey_no": self.survey_no,
            "stamp_no": self.stamp_no,
            "stamp_kind": self.stamp_kind,
            "ticket_no": self.ticket_no,
            "gate_key": self.gate_key,
            "attempted_status": self.attempted_status,
        }


# ---------------------------------------------------------------------------
# 编号 / 指纹
# ---------------------------------------------------------------------------

def now_ts() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def is_seaworthy_form(dock_status: str | None) -> bool:
    """目标坞态是否属于「适航形态」（含 适航 / 适航放行 / 适航待证 等写法）。"""
    return bool(dock_status) and SEAWORTHY_TOKEN in str(dock_status)


def rejection_stamp_no(survey_no: str) -> str:
    """驳回章编号（落名册备注、写快照、关联红影）。"""
    return f"BH-F09-{survey_no}"


def approval_stamp_no(survey_no: str) -> str:
    """放行章编号。"""
    return f"FG-F09-{survey_no}"


def ticket_no_for(survey_no: str) -> str:
    """结论章 ↔ 坞态芯片同票票号。"""
    return f"TICKET-F09-{survey_no}"


def gate_key_for(survey_no: str) -> str:
    """贯验结论闸键（写入坞检快照表，拒回刷）。"""
    return f"GATEKEY-F09-{survey_no}"


def conclusion_stamp_no(survey_no: str, conclusion: str) -> str:
    return approval_stamp_no(survey_no) if conclusion == PASS_CONCLUSION else rejection_stamp_no(survey_no)


def shadow_fingerprint(
    *, ship_id: int, survey_id: int, survey_no: str, conclusion: str, stamp_no: str | None
) -> str:
    raw = "|".join(
        [BONE_TAG, str(ship_id), str(survey_id), survey_no, conclusion, stamp_no or ""]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


# ---------------------------------------------------------------------------
# 只读查询
# ---------------------------------------------------------------------------

def _latest_survey(conn: Any, ship_id: int) -> dict[str, Any] | None:
    return fetch_one(
        conn,
        "SELECT * FROM exit_surveys WHERE ship_id = ? ORDER BY id DESC LIMIT 1",
        (ship_id,),
    )


def _snapshot_for_survey(conn: Any, survey_id: int) -> dict[str, Any] | None:
    return fetch_one(
        conn, "SELECT * FROM dock_gate_snapshots WHERE survey_id = ?", (survey_id,)
    )


def list_gate_snapshots(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
            SELECT g.*, s.ship_name
            FROM dock_gate_snapshots g
            JOIN ships s ON s.id = g.ship_id
        """
        if ship_id is not None:
            return fetch_all(conn, sql + " WHERE g.ship_id = ? ORDER BY g.id", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY g.id")


def list_gate_shadows(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = "SELECT * FROM dock_gate_shadows"
        if ship_id is not None:
            return fetch_all(
                conn, sql + " WHERE ship_id = ? ORDER BY id", (ship_id,)
            )
        return fetch_all(conn, sql + " ORDER BY id")


def list_gate_chips(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = "SELECT * FROM dock_state_chips"
        if ship_id is not None:
            return fetch_all(conn, sql + " WHERE ship_id = ? ORDER BY id", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY id")


def passed_raise_set() -> list[dict[str, Any]]:
    """形态 A 选定读集：每船「最新贯验单」结论为通过的快照集合（已过可抬）。

    名册坞态的适航芯片只挂这个读集；未过/待贯验/无贯验的船均不在集内。
    """
    with connect() as conn:
        return fetch_all(
            conn,
            """
            SELECT s.id AS ship_id, s.ship_name, s.imo_code, s.dock_status,
                   e.id AS survey_id, e.survey_no, e.result AS survey_result,
                   g.id AS snapshot_id, g.conclusion, g.stamp_no, g.stamp_kind,
                   g.ticket_no, g.gate_key, g.eligible
            FROM ships s
            JOIN exit_surveys e
              ON e.id = (SELECT MAX(id) FROM exit_surveys WHERE ship_id = s.id)
            JOIN dock_gate_snapshots g ON g.survey_id = e.id
            WHERE g.conclusion = ? AND g.eligible = 1
            ORDER BY s.id
            """,
            (PASS_CONCLUSION,),
        )


# ---------------------------------------------------------------------------
# 贯验结论绑定（与 complete_survey 同事务）
# ---------------------------------------------------------------------------

def _append_roster_remark(conn: Any, ship_id: int, line: str, stamp_no: str) -> bool:
    """把章编号行幂等追加进 ships.notes（名册备注）。返回是否新追加。"""
    ship = fetch_one(conn, "SELECT notes FROM ships WHERE id = ?", (ship_id,))
    notes = (ship or {}).get("notes") or ""
    if stamp_no in notes:
        return False
    separator = ""
    if notes and not notes.endswith(("；", ";", "\n", "。")):
        separator = "；"
    execute(
        conn,
        "UPDATE ships SET notes = ? WHERE id = ?",
        (notes + separator + line, ship_id),
    )
    return True


def bind_survey_conclusion(
    conn: Any,
    *,
    ship_id: int,
    survey_row: dict[str, Any],
    actor: str,
    now: str | None = None,
) -> dict[str, Any]:
    """在贯验完成的同一事务内落快照闸键、写名册备注、发同票芯片。

    快照只追加：同一贯验单重放完成时复用既有快照（章票不变，拒回刷）。
    """
    ts = now or now_ts()
    survey_id = int(survey_row["id"])
    survey_no = survey_row["survey_no"]
    result = survey_row["result"]
    gate_clearance = survey_row["gate_clearance"]
    passed = result == PASS_CONCLUSION

    stamp_no = conclusion_stamp_no(survey_no, result)
    stamp_kind = "放行章" if passed else "驳回章"
    ticket = ticket_no_for(survey_no)
    gate_key = gate_key_for(survey_no)

    snap = _snapshot_for_survey(conn, survey_id)
    if snap is None:
        snapshot_id = execute(
            conn,
            """
            INSERT INTO dock_gate_snapshots
                (ship_id, survey_id, survey_no, conclusion, gate_clearance,
                 stamp_no, stamp_kind, ticket_no, gate_key, eligible, bone_tag, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ship_id, survey_id, survey_no, result, gate_clearance,
                stamp_no, stamp_kind, ticket, gate_key, 1 if passed else 0,
                BONE_TAG, ts,
            ),
        )
        snap = fetch_one(conn, "SELECT * FROM dock_gate_snapshots WHERE id = ?", (snapshot_id,))

    if passed:
        remark = (
            f"【{BONE_TAG}】贯验放行章编号 {stamp_no}：贯验单 {survey_no} "
            f"结论{result}/{gate_clearance}，结论章与坞态芯片同票 {ticket}，"
            f"闸键 {gate_key}；已入已过可抬集合，准抬适航形态。落册 {ts}"
        )
    else:
        remark = (
            f"【{BONE_TAG}】贯验驳回章编号 {stamp_no}：贯验单 {survey_no} "
            f"结论{result}/{gate_clearance}，结论章与坞态芯片同票 {ticket}，"
            f"闸键 {gate_key}；贯验未过禁抬适航形态。落册 {ts}"
        )
    notes_appended = _append_roster_remark(conn, ship_id, remark, stamp_no)

    # 结论章与坞态芯片同票：结论落定即发结论芯片（按贯验单幂等）
    chip_no = f"CHIP-F09-S{ship_id}-E{survey_id}-OUT"
    existing_chip = fetch_one(
        conn, "SELECT id FROM dock_state_chips WHERE chip_no = ?", (chip_no,)
    )
    if passed and existing_chip is None:
        execute(
            conn,
            """
            INSERT INTO dock_state_chips
                (ship_id, survey_id, ticket_no, stamp_no, chip_no, target_status,
                 actor, issued_at, bone_tag)
            VALUES (?, ?, ?, ?, ?, '已出坞', ?, ?, ?)
            """,
            (ship_id, survey_id, ticket, stamp_no, chip_no, actor, ts, BONE_TAG),
        )
        execute(
            conn,
            "UPDATE ships SET dock_status = '已出坞' WHERE id = ?",
            (ship_id,),
        )

    execute(
        conn,
        """
        INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            actor,
            "dd_f09_bind_conclusion",
            "dock_gate_snapshots",
            int(snap["id"]),
            json.dumps(
                {
                    "bone_tag": BONE_TAG,
                    "survey_no": survey_no,
                    "conclusion": result,
                    "stamp_no": stamp_no,
                    "stamp_kind": stamp_kind,
                    "ticket_no": ticket,
                    "gate_key": gate_key,
                    "notes_appended": notes_appended,
                },
                ensure_ascii=False,
            ),
            ts,
        ),
    )
    return {
        "snapshot": snap,
        "stamp_no": stamp_no,
        "stamp_kind": stamp_kind,
        "ticket_no": ticket,
        "gate_key": gate_key,
        "chip_no": chip_no,
        "eligible": passed,
        "notes_appended": notes_appended,
    }


# ---------------------------------------------------------------------------
# 坞态写口闸（ship_registry.update_ship_status 的唯一闸口）
# ---------------------------------------------------------------------------

def _write_red_shadow(
    conn: Any,
    *,
    ship_id: int,
    survey: dict[str, Any] | None,
    snap: dict[str, Any] | None,
    attempted_status: str,
    actor: str,
    detail: str,
    ts: str,
) -> int:
    survey_id = int(survey["id"]) if survey else None
    survey_no = survey["survey_no"] if survey else None
    # 红影存证的是闸判当时的结论上下文（竞速时可能先于驳回提交为「待贯验」）
    conclusion = snap["conclusion"] if snap else (
        survey["result"] if survey else "无贯验结论"
    )
    stamp_no = snap["stamp_no"] if snap else (
        rejection_stamp_no(survey_no) if survey and survey["result"] == REJECT_CONCLUSION else None
    )
    ticket = snap["ticket_no"] if snap else (ticket_no_for(survey_no) if survey_no else None)
    gkey = snap["gate_key"] if snap else (gate_key_for(survey_no) if survey_no else None)
    fp = shadow_fingerprint(
        ship_id=ship_id,
        survey_id=survey_id or 0,
        survey_no=survey_no or "",
        conclusion=conclusion or PENDING_RESULT,
        stamp_no=stamp_no,
    )
    return execute(
        conn,
        """
        INSERT INTO dock_gate_shadows
            (ship_id, survey_id, survey_no, conclusion, attempted_status, ticket_no,
             stamp_no, gate_key, shadow_kind, mark, fingerprint, detail, actor,
             created_at, bone_tag)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, '未过旁影', '红', ?, ?, ?, ?, ?)
        """,
        (
            ship_id, survey_id, survey_no, conclusion, attempted_status, ticket,
            stamp_no, gkey, fp, detail, actor, ts, BONE_TAG,
        ),
    )


def apply_dock_status(
    ship_id: int, dock_status: str, actor: str, *, source: str = "roster-write-port"
) -> dict[str, Any] | None:
    """坞态写口抢锁入口：与贯验完成事务共用 ``DD_F09_GATE_LOCK`` 串行。"""
    with DD_F09_GATE_LOCK:
        return _apply_dock_status_unlocked(
            ship_id, dock_status, actor, source=source
        )


def _apply_dock_status_unlocked(
    ship_id: int, dock_status: str, actor: str, *, source: str = "roster-write-port"
) -> dict[str, Any] | None:
    """船名册坞态写口。适航形态抬升必须命中最新贯验的「通过」快照，否则闸拒并留红影。

    非适航形态的常规流转（进坞/扣留/待坞等）保持原写口语义。
    闸拒时红影与审计在同一串行写事务内落账并先提交，再抛 :class:`DockGateBlocked`，
    保证失败测甲/争用测都能联查到未过旁影。
    """
    ts = now_ts()
    target = (dock_status or "").strip()
    if not target:
        raise ValueError("dock_status 不能为空")

    with connect() as conn:
        # 立即取写锁：与贯验驳回事务串行化，争用同刻不双成（race_dd_survey_state_09 抢锁）
        conn.execute("BEGIN IMMEDIATE")
        ship = fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))
        if not ship:
            return None

        if not is_seaworthy_form(target):
            execute(
                conn,
                "UPDATE ships SET dock_status = ? WHERE id = ?",
                (target, ship_id),
            )
            execute(
                conn,
                """
                INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (actor, "status", "ships", ship_id, f"{target} via {source}", ts),
            )
            return fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))

        # —— 适航形态抬升：读集闸判（fail-closed）——
        latest = _latest_survey(conn, ship_id)
        snap = _snapshot_for_survey(conn, int(latest["id"])) if latest else None
        eligible = bool(
            snap
            and snap["conclusion"] == PASS_CONCLUSION
            and int(snap["eligible"]) == 1
        )

        if not eligible:
            if snap:
                reason = (
                    f"最新贯验单 {latest['survey_no']} 结论为{snap['conclusion']}"
                    f"/{snap['gate_clearance']}，驳回章 {snap['stamp_no']} 已落名册备注"
                )
                stamp_no = snap["stamp_no"]
                ticket = snap["ticket_no"]
                gkey = snap["gate_key"]
                survey_no = latest["survey_no"]
                survey_id = int(latest["id"])
            elif latest is not None:
                reason = (
                    f"最新贯验单 {latest['survey_no']} 尚无通过快照"
                    f"（result={latest['result']}/{latest['gate_clearance']}），按未过处理"
                )
                stamp_no = (
                    rejection_stamp_no(latest["survey_no"])
                    if latest["result"] == REJECT_CONCLUSION
                    else None
                )
                ticket = ticket_no_for(latest["survey_no"])
                gkey = gate_key_for(latest["survey_no"])
                survey_no = latest["survey_no"]
                survey_id = int(latest["id"])
            else:
                reason = "该船无出坞贯验单，无贯验结论闸键"
                stamp_no = ticket = gkey = survey_no = None
                survey_id = None

            detail = (
                f"{BONE_TAG}；坞态写口 source={source} 尝试把 {ship['ship_name']}"
                f"(id={ship_id}) 抬为适航形态 {target!r}；闸判：{reason}；"
                f"结论章与坞态芯片同票票号={ticket}"
            )
            shadow_id = _write_red_shadow(
                conn,
                ship_id=ship_id,
                survey=latest,
                snap=snap,
                attempted_status=target,
                actor=actor,
                detail=detail,
                ts=ts,
            )
            execute(
                conn,
                """
                INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (actor, "dd_f09_gate_block", "ships", ship_id,
                 json.dumps({"target": target, "shadow_id": shadow_id,
                              "survey_no": survey_no, "stamp_no": stamp_no,
                              "ticket_no": ticket, "gate_key": gkey,
                              "bone_tag": BONE_TAG}, ensure_ascii=False), ts),
            )
            # 先持久化红影/审计，再抛出闸拒（connect 上下文的 rollback 不会吞掉已提交账）
            conn.commit()
            raise DockGateBlocked(
                f"贯验未过禁抬坞态闸：{ship['ship_name']} {reason}；"
                f"禁止抬升适航形态 {target}（驳回章编号 {stamp_no or '未盖'}）。",
                ship_id=ship_id,
                survey_id=survey_id,
                survey_no=survey_no,
                stamp_no=stamp_no,
                stamp_kind="驳回章" if stamp_no else None,
                ticket_no=ticket,
                gate_key=gkey,
                attempted_status=target,
                shadow_id=shadow_id,
            )

        # —— 命中已过可抬集合：同票发坞态芯片并抬坞态 ——
        chip_no = f"CHIP-F09-S{ship_id}-E{int(snap['survey_id'])}-RAISE-{uuid.uuid4().hex[:10]}"
        execute(
            conn,
            """
            INSERT INTO dock_state_chips
                (ship_id, survey_id, ticket_no, stamp_no, chip_no, target_status,
                 actor, issued_at, bone_tag)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (ship_id, int(snap["survey_id"]), snap["ticket_no"], snap["stamp_no"],
             chip_no, target, actor, ts, BONE_TAG),
        )
        execute(
            conn,
            "UPDATE ships SET dock_status = ? WHERE id = ?",
            (target, ship_id),
        )
        execute(
            conn,
            """
            INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (actor, "dd_f09_gate_allow", "ships", ship_id,
             json.dumps({"target": target, "chip_no": chip_no,
                          "ticket_no": snap["ticket_no"], "stamp_no": snap["stamp_no"],
                          "bone_tag": BONE_TAG}, ensure_ascii=False), ts),
        )

    return get_ship_safe(ship_id)


def get_ship_safe(ship_id: int) -> dict[str, Any] | None:
    from services.ship_registry import get_ship

    return get_ship(ship_id)


# ---------------------------------------------------------------------------
# 旁路攻：红影标绿 → 拒（服务闸 + 库触发器双保险）
# ---------------------------------------------------------------------------

def try_mark_shadow_green(shadow_id: int, actor: str) -> dict[str, Any]:
    with DD_F09_GATE_LOCK:
        return _try_mark_shadow_green_unlocked(shadow_id, actor)


def _try_mark_shadow_green_unlocked(shadow_id: int, actor: str) -> dict[str, Any]:
    with connect() as conn:
        shadow = fetch_one(
            conn, "SELECT * FROM dock_gate_shadows WHERE id = ?", (shadow_id,)
        )
        if not shadow:
            raise DockGateBlocked(f"未过旁影不存在：id={shadow_id}", shadow_id=shadow_id)
        bound_snap = None
        if shadow.get("gate_key"):
            bound_snap = fetch_one(
                conn,
                "SELECT * FROM dock_gate_snapshots WHERE gate_key = ?",
                (shadow["gate_key"],),
            )
        if bound_snap and bound_snap["conclusion"] == REJECT_CONCLUSION:
            raise DockGateBlocked(
                f"旁路互斥：旁影 {shadow_id} 绑定贯验驳回章 {bound_snap['stamp_no']}"
                f"（{bound_snap['survey_no']} 结论不通过），不得对账标为已过绿。",
                shadow_id=shadow_id,
                survey_no=bound_snap["survey_no"],
                stamp_no=bound_snap["stamp_no"],
                ticket_no=bound_snap["ticket_no"],
                gate_key=bound_snap["gate_key"],
            )
        if shadow["mark"] == "红":
            try:
                execute(
                    conn,
                    "UPDATE dock_gate_shadows SET mark = '绿' WHERE id = ?",
                    (shadow_id,),
                )
            except sqlite3.Error as exc:  # 触发器 ABORT 兜底
                raise DockGateBlocked(
                    f"旁路互斥：库层触发器拒绝把未过旁影 {shadow_id} 标绿（{exc}）。",
                    shadow_id=shadow_id,
                ) from exc
        return fetch_one(conn, "SELECT * FROM dock_gate_shadows WHERE id = ?", (shadow_id,))


# ---------------------------------------------------------------------------
# 同事务双写联查影子对账-09
# ---------------------------------------------------------------------------

def reconcile_shadow_09(ship_id: int = 1, actor: str = "system") -> dict[str, Any]:
    """同事务：联查 贯验单/快照/旁影/芯片，并双写对账记录 + 审计（抢锁串行）。"""
    with DD_F09_GATE_LOCK:
        return _reconcile_shadow_09_unlocked(ship_id, actor)


def _reconcile_shadow_09_unlocked(ship_id: int = 1, actor: str = "system") -> dict[str, Any]:
    """同事务：联查 贯验单/快照/旁影/芯片，并双写对账记录 + 审计。

    返回对账报告；``consistent=True`` 当且仅当闸键、指纹、红绿标记、章票绑定
    与读轨互斥全部成立。
    """
    ts = now_ts()
    recon_no = (
        f"RECON-F09-S{ship_id}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-"
        f"{uuid.uuid4().hex[:6]}"
    )
    with connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        ship = fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))
        if not ship:
            raise ValueError(f"船舶不存在：id={ship_id}")

        surveys = fetch_all(
            conn, "SELECT * FROM exit_surveys WHERE ship_id = ? ORDER BY id", (ship_id,)
        )
        snapshots = fetch_all(
            conn, "SELECT * FROM dock_gate_snapshots WHERE ship_id = ? ORDER BY id",
            (ship_id,),
        )
        shadows = fetch_all(
            conn, "SELECT * FROM dock_gate_shadows WHERE ship_id = ? ORDER BY id",
            (ship_id,),
        )
        chips = fetch_all(
            conn, "SELECT * FROM dock_state_chips WHERE ship_id = ? ORDER BY id",
            (ship_id,),
        )
        snap_by_survey = {int(s["survey_id"]): s for s in snapshots}

        checks = {
            "snapshot_keys_ok": True,
            "fingerprints_ok": True,
            "no_fake_green": True,
            "ticket_chip_binding_ok": True,
            "track_exclusive": ACTIVE_TRACK == TRACK_SNAPSHOT,
        }
        rows: list[dict[str, Any]] = []

        for survey in surveys:
            sid = int(survey["id"])
            snap = snap_by_survey.get(sid)
            row: dict[str, Any] = {
                "survey_id": sid,
                "survey_no": survey["survey_no"],
                "survey_result": survey["result"],
                "gate_clearance": survey["gate_clearance"],
                "snapshot": None,
                "shadows": [],
                "chips": [],
            }
            if snap is not None:
                expect_key = gate_key_for(survey["survey_no"])
                expect_stamp = conclusion_stamp_no(survey["survey_no"], survey["result"])
                if (
                    snap["gate_key"] != expect_key
                    or snap["stamp_no"] != expect_stamp
                    or snap["conclusion"] != survey["result"]
                    or snap["ticket_no"] != ticket_no_for(survey["survey_no"])
                ):
                    checks["snapshot_keys_ok"] = False
                row["snapshot"] = {
                    k: snap[k]
                    for k in (
                        "id", "conclusion", "gate_clearance", "stamp_no",
                        "stamp_kind", "ticket_no", "gate_key", "eligible",
                    )
                }

            for sh in shadows:
                if sh.get("survey_id") not in (None, sid) and sh.get("survey_no") != survey["survey_no"]:
                    continue
                fp_ok = True
                bound = snap_by_survey.get(int(sh["survey_id"])) if sh.get("survey_id") else None
                # 指纹按红影自身存证的结论/章号重算（防篡改）；
                # 与最终快照的一致性另由闸键绑定与 no_fake_green 校验。
                shadow_conclusion = sh.get("conclusion") or (
                    bound["conclusion"] if bound is not None else PENDING_RESULT
                )
                expect_fp = shadow_fingerprint(
                    ship_id=ship_id,
                    survey_id=int(sh["survey_id"] or 0),
                    survey_no=sh.get("survey_no") or "",
                    conclusion=shadow_conclusion,
                    stamp_no=sh.get("stamp_no"),
                )
                fp_ok = sh["fingerprint"] == expect_fp
                if not fp_ok:
                    checks["fingerprints_ok"] = False
                if bound is not None and sh["mark"] == "绿" and bound["conclusion"] == REJECT_CONCLUSION:
                    checks["no_fake_green"] = False
                if sh["mark"] == "绿":
                    checks["no_fake_green"] = False
                row["shadows"].append(
                    {
                        "id": sh["id"],
                        "attempted_status": sh["attempted_status"],
                        "conclusion": sh.get("conclusion"),
                        "mark": sh["mark"],
                        "fingerprint": sh["fingerprint"],
                        "fingerprint_ok": fp_ok,
                        "stamp_no": sh.get("stamp_no"),
                        "ticket_no": sh.get("ticket_no"),
                        "gate_key": sh.get("gate_key"),
                    }
                )

            for chip in chips:
                if int(chip["survey_id"]) != sid:
                    continue
                same_ticket = bool(
                    snap
                    and chip["ticket_no"] == snap["ticket_no"]
                    and chip["stamp_no"] == snap["stamp_no"]
                )
                if snap is not None and not same_ticket:
                    checks["ticket_chip_binding_ok"] = False
                row["chips"].append(
                    {
                        "id": chip["id"],
                        "chip_no": chip["chip_no"],
                        "ticket_no": chip["ticket_no"],
                        "stamp_no": chip["stamp_no"],
                        "target_status": chip["target_status"],
                        "same_ticket_as_conclusion": same_ticket,
                    }
                )
            rows.append(row)

        # 互斥红线：所有旁影必须恒红；活跃读轨只能是快照轨
        all_shadows_red = all(s["mark"] == "红" for s in shadows)
        consistent = all(checks.values()) and all_shadows_red

        joint = {
            "bone_tag": BONE_TAG,
            "tail_sign": TAIL_SIGN,
            "marker": "影子对账-09",
            "ship": {
                "id": ship_id,
                "ship_name": ship["ship_name"],
                "dock_status": ship["dock_status"],
                "notes": ship.get("notes"),
            },
            "track": ACTIVE_TRACK,
            "track_form": TRACK_FORM,
            "mutually_exclusive": True,
            "checks": checks,
            "all_shadows_red": all_shadows_red,
            "rows": rows,
        }
        joint_json = json.dumps(joint, ensure_ascii=False)
        recon_id = execute(
            conn,
            """
            INSERT INTO dock_gate_reconciliations
                (recon_no, ship_id, joint_json, consistent, actor, created_at, bone_tag)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (recon_no, ship_id, joint_json, 1 if consistent else 0, actor, ts, BONE_TAG),
        )
        execute(
            conn,
            """
            INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                actor,
                "dd_f09_shadow_reconcile",
                "dock_gate_reconciliations",
                recon_id,
                f"影子对账-09 {recon_no} consistent={consistent} checks={json.dumps(checks, ensure_ascii=False)}",
                ts,
            ),
        )
        conn.commit()

    return {
        "recon_no": recon_no,
        "consistent": consistent,
        "track": ACTIVE_TRACK,
        "track_form": TRACK_FORM,
        "mutually_exclusive": True,
        "checks": checks,
        "all_shadows_red": all_shadows_red,
        "rows": rows,
        "ship_id": ship_id,
        "bone_tag": BONE_TAG,
        "tail_sign": TAIL_SIGN,
    }


# ---------------------------------------------------------------------------
# 五页 09 切口读模型
# ---------------------------------------------------------------------------

def gate_cut_view(ship_id: int | None = None, ship_name: str = HAILAN_SHIP_NAME) -> dict[str, Any]:
    with connect() as conn:
        if ship_id is None:
            ship = fetch_one(conn, "SELECT * FROM ships WHERE ship_name = ?", (ship_name,))
        else:
            ship = fetch_one(conn, "SELECT * FROM ships WHERE id = ?", (ship_id,))
        if not ship:
            return {"found": False, "bone_tag": BONE_TAG, "tail_sign": TAIL_SIGN}
        sid = int(ship["id"])
        latest = _latest_survey(conn, sid)
        snap = _snapshot_for_survey(conn, int(latest["id"])) if latest else None
        shadows = fetch_all(
            conn,
            "SELECT * FROM dock_gate_shadows WHERE ship_id = ? ORDER BY id DESC LIMIT 30",
            (sid,),
        )
        chips = fetch_all(
            conn,
            "SELECT * FROM dock_state_chips WHERE ship_id = ? ORDER BY id DESC LIMIT 30",
            (sid,),
        )
        certificates = fetch_all(
            conn,
            "SELECT cert_no, cert_kind, status, issued_at, remarks "
            "FROM seaworth_certificates WHERE ship_id = ? ORDER BY id DESC LIMIT 10",
            (sid,),
        )
        vault = fetch_all(
            conn,
            "SELECT vault_tag, reason, status, placed_at "
            "FROM detention_vault WHERE ship_id = ? ORDER BY id DESC LIMIT 10",
            (sid,),
        )
        applications = fetch_all(
            conn,
            "SELECT apply_no, planned_berth, status, priority "
            "FROM dock_applications WHERE ship_id = ? ORDER BY id DESC LIMIT 10",
            (sid,),
        )

    eligible = bool(
        snap
        and latest
        and snap["survey_id"] == latest["id"]
        and snap["conclusion"] == PASS_CONCLUSION
        and int(snap["eligible"]) == 1
    )
    if eligible:
        lamp = "绿"
        decision = "贯验通过：已入「已过可抬集合」，结论章与坞态芯片同票，准抬适航形态"
    elif snap and snap["conclusion"] == REJECT_CONCLUSION:
        lamp = "红"
        decision = (
            f"贯验未过（驳回章 {snap['stamp_no']} 已入名册备注）：禁抬适航形态，写口闸拒"
        )
    elif latest and latest["result"] == PENDING_RESULT:
        lamp = "灰"
        decision = "贯验待结论：按未过 fail-closed 处理，禁抬适航形态"
    else:
        lamp = "灰"
        decision = "无贯验结论闸键：禁抬适航形态"

    read_set = passed_raise_set()
    return {
        "found": True,
        "bone_tag": BONE_TAG,
        "tail_sign": TAIL_SIGN,
        "marker": "drydock-09-贯验未过禁抬坞态闸",
        "track": ACTIVE_TRACK,
        "track_form": TRACK_FORM,
        "mutually_exclusive": True,
        "ship": ship,
        "survey": latest,
        "snapshot": snap,
        "gate": {
            "eligible_to_raise_seaworthy": eligible,
            "lamp": lamp,
            "decision": decision,
            "code": None if eligible else GATE_CODE,
        },
        "shadows": shadows,
        "chips": chips,
        "certificates": certificates,
        "vault": vault,
        "applications": applications,
        "passed_raise_set_ids": [r["ship_id"] for r in read_set],
    }
