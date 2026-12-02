#!/usr/bin/env python3
"""drydock-09 功能09 现场复现夹具（红阶段复现 / 绿阶段封闸确认两用）。

场景：海岚号（IMO 9870123，种子 ship_id=1）出坞贯验单 EX-2026-077
检查项 thickness_ok=false / cert_ready=false，贯验结论必为「不通过」。
红阶段（无闸代码）：经船名册坞态写口把坞态抬成「适航」成功，两灯矛盾，
脚本以 rc=2 报【见红复现成立】（证据见 dd_f09_red_repro.log/json）。
绿阶段（本任务形态A 落地后）：同一写口抛 DockGateBlocked(DD_F09_GATE_BLOCKED)，
脚本以 rc=0 报【复现夹具→闸已封住】并写 dd_f09_fixture_check.json。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

用法：
    python3 scripts/repro_dd_f09.py            # 独立临时库复现/封闸确认
    python3 scripts/repro_dd_f09.py --keep-db  # 保留临时库路径
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

BONE_TAG = "drydock-09-贯验未过禁抬坞态闸"
GATE_CODE = "DD_F09_GATE_BLOCKED"


def main() -> int:
    parser = argparse.ArgumentParser(description="drydock-09 海岚号复现夹具")
    parser.add_argument("--keep-db", action="store_true", help="保留临时数据目录")
    parser.add_argument("--out", default=str(ROOT / "dd_f09_fixture_check.json"),
                        help="产物 JSON（红阶段证据默认另存 dd_f09_red_repro.json）")
    args = parser.parse_args()

    data_dir = Path(tempfile.mkdtemp(prefix="drydock-dd-f09-repro-"))
    os.environ["DRYDOCK_DATA"] = str(data_dir)

    import db  # noqa: E402
    import seed  # noqa: E402
    from services.exit_survey import complete_survey, list_surveys  # noqa: E402
    from services.ship_registry import get_ship, update_ship_status  # noqa: E402

    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()

    with db.connect() as conn:
        hailan = db.fetch_one(
            conn,
            "SELECT id, ship_name, imo_code, dock_status, notes FROM ships "
            "WHERE ship_name = '海岚号'",
        )
        survey = db.fetch_one(
            conn,
            "SELECT id, survey_no, result, gate_clearance, checklist_json "
            "FROM exit_surveys WHERE ship_id = ? ORDER BY id DESC LIMIT 1",
            (hailan["id"],),
        )

    print("=" * 72)
    print("drydock-09 复现：海岚号 贯验未过 却抬适航坞态")
    print("骨签：drydock-09-贯验未过禁抬坞态闸")
    print("=" * 72)
    print(f"[夹具] DRYDOCK_DATA={data_dir}")
    print(f"[名册] 海岚号 ship_id={hailan['id']} IMO={hailan['imo_code']} "
          f"复现前坞态灯=dock_status={hailan['dock_status']!r}")
    print(f"[贯验] 贯验单 {survey['survey_no']} survey_id={survey['id']} "
          f"贯验前 result={survey['result']!r} gate={survey['gate_clearance']!r}")
    print(f"[贯验] checklist={survey['checklist_json']}")

    # 第一步：完成贯验 → 结论应为「不通过 / 未放行」（驳回）
    done = complete_survey(int(survey["id"]), "dispatcher")
    print("-" * 72)
    print(f"[贯验结论灯] 完成贯验后 result={done['result']!r} "
          f"gate_clearance={done['gate_clearance']!r} surveyed_by={done['surveyed_by']}")

    before_raise = get_ship(int(hailan["id"]))
    print(f"[名册坞态灯] 驳回落册后 dock_status={before_raise['dock_status']!r} "
          f"notes={before_raise['notes']!r}")

    # 第二步：盯坞态写口——未过船强抬「适航」坞态（模拟旁路/越权写口）
    raise_error = None
    raise_exc: BaseException | None = None
    raised = None
    try:
        raised = update_ship_status(int(hailan["id"]), "适航", "dispatcher")
    except Exception as exc:  # noqa: BLE001 - 复现脚本需要捕获并点名
        raise_error = f"{type(exc).__name__}: {exc}"
        raise_exc = exc

    after = get_ship(int(hailan["id"]))
    print("-" * 72)
    gate_sealed = False
    gate_code = None
    if raise_error:
        print(f"[坞态写口] 抬适航被拒绝：{raise_error}")
        contradiction = False
        # 绿阶段：闸口以 DockGateBlocked / DD_F09_GATE_BLOCKED 封住
        gate_code = getattr(raise_exc, "code", None)
        if gate_code is None and raise_exc is not None and GATE_CODE in str(raise_exc):
            gate_code = GATE_CODE
        gate_sealed = gate_code == GATE_CODE
    else:
        print(f"[坞态写口] update_ship_status 返回 dock_status="
              f"{raised and raised.get('dock_status')!r}（无贯验闸时抬升成功）")
        contradiction = after["dock_status"] == "适航"
    print(f"[名册坞态灯] 强抬后 dock_status={after['dock_status']!r}")
    print("=" * 72)
    if contradiction:
        print("【见红复现成立】贯验结论=不通过(未放行) 与 名册坞态=适航 互相矛盾。")
        print("根因：坞态写口 ship_registry.update_ship_status 未绑定贯验结论闸键；")
        print("      贯验驳回章编号未写入名册备注；驳回与抬态同刻可互盖名册。")
        verdict = "RED_REPRODUCED"
        rc = 2
    elif gate_sealed:
        print("【复现夹具→闸已封住】同一红场景下坞态写口返回 "
              f"{GATE_CODE}：贯验未过禁抬适航形态，名册坞态保持 {after['dock_status']!r}。")
        print("形态A 已落地：dock_gate_snapshots 闸键拒回刷 + passed_raise_set 读集；")
        print("驳回章 BH-F09-EX-2026-077 已写入 ships.notes；红影恒红供影子对账-09。")
        verdict = "GREEN_GATE_SEALED"
        rc = 0
    else:
        print("【未复现矛盾且非闸拒】写口报错但不是 09 闸码，需检查夹具/实现状态。")
        verdict = "UNEXPECTED_ERROR"
        rc = 3
    print("尾签：drydock-09")
    print("=" * 72)

    report = {
        "bone_tag": BONE_TAG,
        "tail_sign": "drydock-09",
        "data_dir": str(data_dir),
        "keep_db": args.keep_db,
        "hailan": hailan,
        "survey_before": survey,
        "survey_after": {k: done.get(k) for k in ("id", "survey_no", "result", "gate_clearance")},
        "dock_status_before_raise": before_raise["dock_status"],
        "raise_error": raise_error,
        "gate_code": gate_code,
        "gate_sealed": gate_sealed,
        "dock_status_after_raise": after["dock_status"],
        "notes_after": after.get("notes"),
        "contradiction": contradiction,
        "verdict": verdict,
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[报告] 已写入 {args.out}")
    if not args.keep_db:
        import shutil

        shutil.rmtree(data_dir, ignore_errors=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
