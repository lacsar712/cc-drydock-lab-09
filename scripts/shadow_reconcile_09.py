#!/usr/bin/env python3
"""shadow_reconcile_09 —— 同事务双写联查影子对账-09  artifact 脚本。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

链路（通读 exit_survey → dock_gate → detention_box 后的闸口落点）：
  1. 全新临时库 + 种子（海岚号 EX-2026-077 检查项含 thickness_ok=false/cert_ready=false）；
  2. complete_survey(EX-2026-077) → 不通过/未放行，同事务落坞检快照
     BH-F09-EX-2026-077（驳回章）+ TICKET-F09-EX-2026-077 + GATEKEY-F09-EX-2026-077，
     驳回章编号幂等写入 ships.notes；
  3. 强抬 适航 → DockGateBlocked（409 语义），落恒红未过旁影（含当时结论指纹）；
  4. 旁路攻击 try_mark_shadow_green → 服务闸拒；直接 SQL 标绿 → 触发器 ABORT；
     直接回刷快照结论 → 触发器 ABORT；
  5. reconcile_shadow_09 同事务联查 贯验单/快照/红影/芯片，双写
     dock_gate_reconciliations.joint_json（marker=影子对账-09）+ 审计，
     五检：snapshot_keys_ok / fingerprints_ok / no_fake_green /
     ticket_chip_binding_ok / track_exclusive。

运行：
  python3 scripts/shadow_reconcile_09.py
  python3 scripts/shadow_reconcile_09.py --base-url http://127.0.0.1:12928
  python3 scripts/shadow_reconcile_09.py --keep-db /path/to/db-dir

产物：/workspace/dd_f09_shadow_reconcile_report.json
退出码：0 对账一致且所有旁路攻击被拒；1 否则。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
SCRIPTS_DIR = ROOT / "scripts"
for _p in (str(BACKEND), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from dd_f09_support import (  # noqa: E402
    BONE_TAG,
    GATE_CODE,
    HAILAN_SURVEY_NO,
    TAIL_SIGN,
    LiveServer,
    login_session,
    session_cookie,
    write_json_report,
)

REPORT_PATH = ROOT / "dd_f09_shadow_reconcile_report.json"
STAMP_NO = f"BH-F09-{HAILAN_SURVEY_NO}"
TICKET_NO = f"TICKET-F09-{HAILAN_SURVEY_NO}"
GATE_KEY = f"GATEKEY-F09-{HAILAN_SURVEY_NO}"


def _step(records: list[dict[str, Any]], name: str, ok: bool, detail: Any) -> bool:
    records.append({"step": name, "ok": bool(ok), "detail": detail})
    flag = "PASS" if ok else "FAIL"
    print(f"  [{flag}] {name}: {json.dumps(detail, ensure_ascii=False)[:300]}")
    return bool(ok)


def run_inprocess(keep_db: str | None) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """服务层直跑（与 tests/test_dd_f09_a.py 同一契约），返回 report/步骤/失败。"""
    data_dir = Path(keep_db) if keep_db else Path(tempfile.mkdtemp(prefix="dd-f09-shadow-"))
    data_dir.mkdir(parents=True, exist_ok=True)
    # 必须在 import db 之前锁定数据目录
    os.environ["DRYDOCK_DATA"] = str(data_dir)

    import db  # noqa: E402
    import seed  # noqa: E402
    from services.dock_gate import (  # noqa: E402
        DockGateBlocked,
        list_gate_shadows,
        list_gate_snapshots,
        reconcile_shadow_09,
        try_mark_shadow_green,
    )
    from services.exit_survey import complete_survey  # noqa: E402
    from services.ship_registry import get_ship, update_ship_status  # noqa: E402

    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()

    steps: list[dict[str, Any]] = []
    failures: list[str] = []

    with db.connect() as conn:
        survey = db.fetch_one(
            conn, "SELECT id, ship_id FROM exit_surveys WHERE survey_no = ?",
            (HAILAN_SURVEY_NO,),
        )
    if not _step(steps, "种子海岚号贯验单 EX-2026-077 存在", survey is not None, survey):
        failures.append("缺种子贯验单")
        return {}, steps, failures

    done = complete_survey(int(survey["id"]), "shadow_reconcile_09")
    ok_reject = done["result"] == "不通过" and done["gate_clearance"] == "未放行"
    binding = done.get("dd_f09_binding") or {}
    ok_binding = binding.get("stamp_no") == STAMP_NO and binding.get("eligible") is False
    _step(steps, "完成贯验 → 不通过/未放行 + 驳回章绑定", ok_reject and ok_binding,
          {"result": done["result"], "gate": done["gate_clearance"], "binding": binding})
    if not (ok_reject and ok_binding):
        failures.append("贯验驳回/绑定不符合契约")

    ship = get_ship(1)
    notes = ship.get("notes") or ""
    ok_notes = STAMP_NO in notes and "驳回章" in notes and BONE_TAG in notes
    _step(steps, "驳回章编号写入名册备注 ships.notes", ok_notes,
          {"dock_status": ship.get("dock_status"), "notes_excerpt": notes[-260:]})
    if not ok_notes:
        failures.append("名册备注缺驳回章编号/骨签")

    block_payload: dict[str, Any] = {}
    shadow_id = None
    try:
        update_ship_status(1, "适航", "shadow_reconcile_09")
        _step(steps, "强抬适航必须被闸拒", False, "update_ship_status 未抛 DockGateBlocked")
        failures.append("强抬未被闸拒")
    except DockGateBlocked as exc:
        block_payload = exc.to_payload()
        shadow_id = exc.shadow_id
        ok_block = (
            exc.code == GATE_CODE and exc.stamp_no == STAMP_NO
            and exc.ticket_no == TICKET_NO and exc.gate_key == GATE_KEY
            and exc.attempted_status == "适航" and exc.shadow_id is not None
        )
        _step(steps, "强抬适航被闸拒 DockGateBlocked（章票键回传）", ok_block, block_payload)
        if not ok_block:
            failures.append("闸拒载荷章票键不符")

    shadows = list_gate_shadows(1)
    red_shadow = next((s for s in shadows if s.get("mark") == "红"), None)
    if red_shadow is None and shadow_id is not None:
        red_shadow = next((s for s in shadows if s["id"] == shadow_id), None)
    ok_shadow = bool(red_shadow and red_shadow["mark"] == "红"
                     and red_shadow.get("conclusion") == "不通过"
                     and red_shadow.get("fingerprint"))
    _step(steps, "未过旁影恒红且带当时结论指纹", ok_shadow,
          {"shadow": {k: red_shadow.get(k) for k in ("id", "conclusion", "mark", "stamp_no", "fingerprint")}
           if red_shadow else None})
    if not ok_shadow:
        failures.append("红影缺失或指纹上下文错误")

    # 旁路攻击 1：服务闸标绿
    green_attack: dict[str, Any] = {}
    try:
        if red_shadow is not None:
            try_mark_shadow_green(int(red_shadow["id"]), "shadow_reconcile_09")
        _step(steps, "旁路标绿攻击被服务闸拒", False, "try_mark_shadow_green 未拒绝")
        failures.append("服务层放行标绿")
    except DockGateBlocked as exc:
        green_attack = {"code": exc.code, "message": str(exc)}
        _step(steps, "旁路标绿攻击被服务闸拒", exc.code == GATE_CODE, green_attack)
        if exc.code != GATE_CODE:
            failures.append("标绿攻击闸码错误")

    # 旁路攻击 2：库触发器直接标绿
    trigger_green_blocked = False
    trigger_green_msg = ""
    if red_shadow is not None:
        try:
            with db.connect() as conn:
                conn.execute("UPDATE dock_gate_shadows SET mark = '绿' WHERE id = ?",
                             (int(red_shadow["id"]),))
        except sqlite3.Error as exc:
            trigger_green_blocked = True
            trigger_green_msg = str(exc)
    _step(steps, "库触发器拒绝红影→绿", trigger_green_blocked, {"message": trigger_green_msg[:200]})
    if not trigger_green_blocked:
        failures.append("触发器未拦截标绿")

    # 快照拒回刷
    snap = list_gate_snapshots(1)[0]
    snap_update_blocked = False
    snap_msg = ""
    try:
        with db.connect() as conn:
            conn.execute("UPDATE dock_gate_snapshots SET conclusion = '通过' WHERE id = ?",
                         (int(snap["id"]),))
    except sqlite3.Error as exc:
        snap_update_blocked = True
        snap_msg = str(exc)
    _step(steps, "快照闸键拒回刷（UPDATE conclusion 被触发器 ABORT）", snap_update_blocked,
          {"snapshot_id": snap["id"], "message": snap_msg[:200]})
    if not snap_update_blocked:
        failures.append("快照可被回刷")

    # 同事务双写联查影子对账-09
    report = reconcile_shadow_09(ship_id=1, actor="shadow_reconcile_09")
    checks = report.get("checks") or {}
    ok_recon = (
        report.get("consistent") is True
        and report.get("track") == "snapshot"
        and report.get("mutually_exclusive") is True
        and report.get("all_shadows_red") is True
        and all(checks.values())
        and report.get("bone_tag") == BONE_TAG
    )
    _step(steps, "影子对账-09 五检全过且一致", ok_recon,
          {"recon_no": report.get("recon_no"), "checks": checks,
           "all_shadows_red": report.get("all_shadows_red")})
    if not ok_recon:
        failures.append(f"对账不一致：{json.dumps(checks, ensure_ascii=False)}")

    with db.connect() as conn:
        stored = db.fetch_one(
            conn, "SELECT joint_json FROM dock_gate_reconciliations WHERE recon_no = ?",
            (report.get("recon_no"),),
        )
    joint_has_marker = bool(stored and "影子对账-09" in (stored["joint_json"] or "")
                            and BONE_TAG in (stored["joint_json"] or ""))
    _step(steps, "对账 joint_json 同事务落库且带 marker/骨签", joint_has_marker,
          {"recon_no": report.get("recon_no")})
    if not joint_has_marker:
        failures.append("joint_json 未落库或缺 marker/骨签")

    report_out = {
        "mode": "inprocess",
        "data_dir": str(data_dir),
        "scenario": "海岚号 EX-2026-077 驳回 → 强抬适航被闸 → 旁路标绿双拒 → 影子对账-09",
        "canonical": {"stamp_no": STAMP_NO, "ticket_no": TICKET_NO, "gate_key": GATE_KEY},
        "blocked_raise_payload": block_payload,
        "green_attack": green_attack,
        "trigger_green_blocked": trigger_green_blocked,
        "snapshot_no_rewrite_blocked": snap_update_blocked,
        "reconcile": report,
        "steps": steps,
    }
    return report_out, steps, failures


def run_http(base_url: str) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """对已运行服务做 HTTP 版影子对账链路（供 compose / 现网验）。"""
    sess = login_session(base_url)
    cookie = session_cookie(sess)
    steps: list[dict[str, Any]] = []
    failures: list[str] = []

    surveys = sess.get(base_url + "/api/surveys", params={"ship_id": 1}, timeout=30).json()["items"]
    target = next((s for s in surveys if s["survey_no"] == HAILAN_SURVEY_NO), None)
    if target is None:
        failures.append(f"服务上找不到 {HAILAN_SURVEY_NO}（需种子库）")
        return {"mode": "http", "base_url": base_url}, steps, failures

    comp = sess.post(base_url + f"/api/surveys/{target['id']}/complete", timeout=60)
    comp_json = comp.json()
    done = comp_json.get("item") or {}
    ok = comp.status_code == 200 and done.get("result") == "不通过"
    _step(steps, "HTTP 完成贯验 → 不通过", ok, {"http": comp.status_code, "result": done.get("result")})
    if not ok:
        failures.append("HTTP 贯验驳回失败")

    raise_resp = sess.post(base_url + "/api/ships/1/status",
                           json={"dock_status": "适航"}, timeout=60)
    raise_body = raise_resp.json()
    ok_block = raise_resp.status_code == 409 and raise_body.get("code") == GATE_CODE \
        and raise_body.get("stamp_no") == STAMP_NO
    _step(steps, "HTTP 强抬适航 → 409 闸拒 + 驳回章", ok_block,
          {"http": raise_resp.status_code, "code": raise_body.get("code"),
           "stamp_no": raise_body.get("stamp_no")})
    if not ok_block:
        failures.append("HTTP 强抬未被正确闸拒")

    shadows = sess.get(base_url + "/api/dd-f09/cut", params={"ship_name": "海岚号"},
                       timeout=30).json().get("shadows") or []
    red = next((s for s in shadows if s.get("mark") == "红"), None)
    if red is None:
        failures.append("HTTP 切口无红影")
        return {"mode": "http", "base_url": base_url, "blocked": raise_body}, steps, failures

    mark = sess.post(base_url + f"/api/dd-f09/shadows/{red['id']}/mark-green", json={}, timeout=30)
    mark_body = mark.json()
    ok_mark = mark.status_code == 409 and mark_body.get("code") == GATE_CODE
    _step(steps, "HTTP 旁路标绿 → 409", ok_mark, {"http": mark.status_code, "code": mark_body.get("code")})
    if not ok_mark:
        failures.append("HTTP 标绿攻击未被拒")

    recon = sess.post(base_url + "/api/dd-f09/reconcile", json={"ship_id": 1}, timeout=60)
    recon_report = (recon.json() or {}).get("report") or {}
    ok_recon = recon.status_code == 200 and recon_report.get("consistent") is True
    _step(steps, "HTTP 影子对账-09 consistent", ok_recon,
          {"recon_no": recon_report.get("recon_no"), "checks": recon_report.get("checks")})
    if not ok_recon:
        failures.append("HTTP 对账不一致")

    return {"mode": "http", "base_url": base_url, "blocked": raise_body,
            "green_attack": mark_body, "reconcile": recon_report}, steps, failures


def main() -> int:
    parser = argparse.ArgumentParser(description="shadow_reconcile_09 影子对账 artifact")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--keep-db", default=None, help="保留/指定数据目录（默认临时目录）")
    parser.add_argument("--out", default=str(REPORT_PATH))
    args = parser.parse_args()

    started = time.perf_counter()
    print("[shadow_reconcile_09] 同事务双写联查影子对账-09")
    print(f"[shadow_reconcile_09] 骨签 {BONE_TAG}  尾签 {TAIL_SIGN}")

    server_cm = None
    try:
        if args.base_url:
            report_out, steps, failures = run_http(args.base_url.rstrip("/"))
        else:
            report_out, steps, failures = run_inprocess(args.keep_db)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        failures = [f"脚本异常：{type(exc).__name__}: {exc}"]
        report_out = {"mode": "inprocess" if not args.base_url else "http",
                      "traceback": traceback.format_exc()}
        steps = []

    elapsed = time.perf_counter() - started
    passed = not failures
    report_out["script"] = "shadow_reconcile_09"
    report_out["bone_tag"] = BONE_TAG
    report_out["tail_sign"] = TAIL_SIGN
    report_out["steps"] = steps if "steps" not in report_out else report_out.get("steps", steps)
    report_out["passed"] = passed
    report_out["failures"] = failures
    report_out["elapsed_s"] = round(elapsed, 3)
    report_out["timing_self_check"] = "通过" if passed else "未通过"
    out_path = write_json_report(args.out, report_out)

    print("-" * 72)
    if passed:
        print("影子对账-09 PASS：快照闸键/指纹/恒红/章票同票/轨互斥五检全过，"
              "驳回章 " + STAMP_NO + " 已入名册备注")
        print(f"产物报告 {out_path}")
        print(f"耗时自检：通过（shadow_reconcile_09 耗时 {elapsed:.2f}s）")
        print(f"尾签 {TAIL_SIGN}")
        return 0
    print("影子对账-09 FAIL：")
    for f in failures:
        print("  - " + f)
    print(f"产物报告 {out_path}")
    print(f"耗时自检：未通过（{elapsed:.2f}s） 尾签 {TAIL_SIGN}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
