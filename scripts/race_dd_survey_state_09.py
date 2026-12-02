#!/usr/bin/env python3
"""race_dd_survey_state_09 —— drydock-09 并发双请求抢锁脚本。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

场景（功能09 争用红线）：
  海岚号（ship_id=1）贯验驳回（EX-RACE-F09-* 检查项全 false → 不通过）
  与「POST /api/ships/1/status {dock_status:"适航"}」同刻并发；
  两请求在服务端共用 DD_F09_GATE_LOCK 抢锁串行，SQLite BEGIN IMMEDIATE
  + busy_timeout 跨连接兜底 —— 驳回与抬态不得双成，抬态必须全部 409
  DD_F09_GATE_BLOCKED（且回传驳回章编号 BH-F09-<贯验号>）。

P6 压迫波：--wave 128（> 110，工令两次钉死），128 个抬态请求同刻抢写口锁。

运行：
  python3 scripts/race_dd_survey_state_09.py                 # 自起临时库 uvicorn
  python3 scripts/race_dd_survey_state_09.py --base-url http://127.0.0.1:12928
  python3 scripts/race_dd_survey_state_09.py --rounds 24 --wave 128

产物：/workspace/dd_f09_race_report.json
退出码：0 全部闸拒且对账一致；1 出现双成/5xx/不一致。
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import requests

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dd_f09_support import (  # noqa: E402
    BONE_TAG,
    GATE_CODE,
    TAIL_SIGN,
    LiveServer,
    login_session,
    session_cookie,
    write_json_report,
)

REPORT_PATH = Path("/workspace/dd_f09_race_report.json")


def _post(base_url: str, path: str, cookie: str | None, body: dict[str, Any],
          timeout: float = 60.0) -> tuple[int, dict[str, Any], float]:
    started = time.perf_counter()
    resp = requests.post(
        base_url + path,
        json=body,
        cookies={"session": cookie} if cookie else None,
        timeout=timeout,
    )
    elapsed = time.perf_counter() - started
    try:
        data = resp.json()
    except (ValueError, json.JSONDecodeError):
        data = {"_raw": resp.text[:300]}
    return resp.status_code, data, elapsed


def run_round(base_url: str, cookie: str, run_id: str, i: int) -> dict[str, Any]:
    survey_no = f"EX-RACE-F09-{run_id}-{i:04d}"
    create = requests.post(
        base_url + "/api/surveys",
        json={"ship_id": 1, "survey_no": survey_no},
        cookies={"session": cookie},
        timeout=30,
    )
    if create.status_code != 201:
        return {
            "round": i, "survey_no": survey_no,
            "fatal": f"创建竞速贯验单失败 HTTP {create.status_code}: {create.text[:200]}",
        }
    survey_id = int(create.json()["item"]["id"])

    barrier = threading.Barrier(2)
    box: dict[str, Any] = {}
    box_lock = threading.Lock()

    def reject_worker() -> None:
        barrier.wait()
        try:
            status, data, elapsed = _post(
                base_url, f"/api/surveys/{survey_id}/complete", cookie, {}
            )
            with box_lock:
                box["reject"] = {
                    "http": status,
                    "result": (data.get("item") or {}).get("result"),
                    "gate_clearance": (data.get("item") or {}).get("gate_clearance"),
                    "elapsed_s": round(elapsed, 4),
                    "error": data.get("error"),
                }
        except Exception as exc:  # noqa: BLE001
            with box_lock:
                box["reject"] = {"http": None, "error": f"{type(exc).__name__}: {exc}"}

    def raise_worker() -> None:
        barrier.wait()
        try:
            status, data, elapsed = _post(
                base_url, "/api/ships/1/status", cookie, {"dock_status": "适航"}
            )
            with box_lock:
                box["raise"] = {
                    "http": status,
                    "code": data.get("code"),
                    "stamp_no": data.get("stamp_no"),
                    "ticket_no": data.get("ticket_no"),
                    "bone_tag": data.get("bone_tag"),
                    "dock_status": (data.get("item") or {}).get("dock_status"),
                    "error": data.get("error"),
                    "elapsed_s": round(elapsed, 4),
                }
        except Exception as exc:  # noqa: BLE001
            with box_lock:
                box["raise"] = {"http": None, "error": f"{type(exc).__name__}: {exc}"}

    t1 = threading.Thread(target=reject_worker, name=f"race-reject-{i}")
    t2 = threading.Thread(target=raise_worker, name=f"race-raise-{i}")
    t1.start()
    t2.start()
    t1.join(timeout=90)
    t2.join(timeout=90)

    reject = box.get("reject", {})
    raise_out = box.get("raise", {})
    raise_blocked = (
        raise_out.get("http") == 409 and raise_out.get("code") == GATE_CODE
    )
    reject_ok = reject.get("http") == 200 and reject.get("result") == "不通过"
    return {
        "round": i,
        "survey_id": survey_id,
        "survey_no": survey_no,
        "reject": reject,
        "raise": raise_out,
        "raise_blocked": raise_blocked,
        "reject_rejected": reject_ok,
        "no_double_success": raise_blocked and reject_ok,
    }


def run_p6_wave(base_url: str, cookie: str, wave: int) -> dict[str, Any]:
    barrier = threading.Barrier(wave)
    results: list[str] = []
    stamps: list[str | None] = []
    lock = threading.Lock()
    started = time.perf_counter()

    def worker(k: int) -> None:
        barrier.wait()
        try:
            status, data, _ = _post(
                base_url, "/api/ships/1/status", cookie, {"dock_status": "适航"},
                timeout=90,
            )
            if status == 409 and data.get("code") == GATE_CODE:
                tag = "BLOCKED"
                stamp = data.get("stamp_no")
            elif status == 200:
                tag = "OK"
                stamp = None
            else:
                tag = f"HTTP_{status}"
                stamp = None
            with lock:
                results.append(tag)
                stamps.append(stamp)
        except Exception as exc:  # noqa: BLE001
            with lock:
                results.append(f"ERR:{type(exc).__name__}")
                stamps.append(None)

    threads = [threading.Thread(target=worker, args=(k,), name=f"p6-raise-{k}")
               for k in range(wave)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    elapsed = time.perf_counter() - started
    counter = Counter(results)
    all_blocked = all(r == "BLOCKED" for r in results) and len(results) == wave
    return {
        "wave": wave,
        "elapsed_s": round(elapsed, 3),
        "returned": len(results),
        "counter": dict(counter),
        "all_blocked": all_blocked,
        "stamp_sample": next((s for s in stamps if s), None),
        "target_gt_110": wave > 110,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="race_dd_survey_state_09 并发抢锁脚本")
    parser.add_argument("--base-url", default=None, help="已运行的服务地址；缺省自起临时 uvicorn")
    parser.add_argument("--rounds", type=int, default=24)
    parser.add_argument("--wave", type=int, default=128, help="P6 压迫波线程数（目标 > 110）")
    parser.add_argument("--out", default=str(REPORT_PATH))
    args = parser.parse_args()

    overall_started = time.perf_counter()
    run_id = uuid.uuid4().hex[:8]
    report: dict[str, Any] = {
        "script": "race_dd_survey_state_09",
        "bone_tag": BONE_TAG,
        "tail_sign": TAIL_SIGN,
        "run_id": run_id,
        "args": {"rounds": args.rounds, "wave": args.wave, "base_url": args.base_url},
    }

    server_cm = None
    if args.base_url:
        base_url = args.base_url.rstrip("/")
        sess = login_session(base_url)
        cookie = session_cookie(sess)
        server_info = {"mode": "external", "base_url": base_url}
    else:
        server_cm = LiveServer(log_path=Path("/workspace/dd_f09_race_server.log"))
        server = server_cm.__enter__()
        base_url = server.base_url
        sess = login_session(base_url)
        cookie = session_cookie(sess)
        server_info = {
            "mode": "inproc-subprocess-uvicorn",
            "base_url": base_url,
            "data_dir": str(server.data_dir),
            "log": str(server.log_path),
        }
    report["server"] = server_info

    failures: list[str] = []
    try:
        print(f"[race_dd_survey_state_09] 服务 {base_url}，run_id={run_id}")
        print(f"[race_dd_survey_state_09] 骨签 {BONE_TAG}")

        # ---- 成对争用轮：驳回 complete vs 强抬 适航 ----
        round_records = []
        round_started = time.perf_counter()
        for i in range(args.rounds):
            rec = run_round(base_url, cookie, run_id, i)
            round_records.append(rec)
            if not rec.get("no_double_success"):
                failures.append(f"round {i} 未满足无双成：{json.dumps(rec, ensure_ascii=False)[:400]}")
            print(
                f"  轮次 {i:02d} {rec.get('survey_no')}: "
                f"驳回={rec.get('reject', {}).get('result')} "
                f"抬态={rec.get('raise', {}).get('http')}/{rec.get('raise', {}).get('code')} "
                f"章={rec.get('raise', {}).get('stamp_no')} "
                f"{'BLOCKED-PASS' if rec.get('raise_blocked') else 'FAIL'}"
            )
        rounds_elapsed = time.perf_counter() - round_started
        raise_counter = Counter(
            "BLOCKED" if r.get("raise_blocked") else
            ("OK" if (r.get("raise") or {}).get("http") == 200 else
             f"HTTP_{(r.get('raise') or {}).get('http')}")
            for r in round_records
        )
        reject_counter = Counter(
            (r.get("reject") or {}).get("result") or f"ERR" for r in round_records
        )
        report["rounds"] = round_records
        report["rounds_summary"] = {
            "count": args.rounds,
            "elapsed_s": round(rounds_elapsed, 3),
            "raise_counter": dict(raise_counter),
            "reject_counter": dict(reject_counter),
            "all_raise_blocked": all(r.get("raise_blocked") for r in round_records),
            "all_reject_rejected": all(r.get("reject_rejected") for r in round_records),
        }
        print(f"[race_dd_survey_state_09] 成对轮 {args.rounds} 完成，抬态计数 {dict(raise_counter)}，"
              f"驳回计数 {dict(reject_counter)}，耗时 {rounds_elapsed:.2f}s")

        # ---- P6 压迫波：wave(>110) 同刻强抬 ----
        print(f"[race_dd_survey_state_09] P6 压迫波 {args.wave} 线程同刻抢坞态写口锁（目标 >110）…")
        p6 = run_p6_wave(base_url, cookie, args.wave)
        report["p6_wave"] = p6
        print(f"[race_dd_survey_state_09] P6 结果 {p6['counter']}，返回 {p6['returned']}/{args.wave}，"
              f"耗时 {p6['elapsed_s']}s，章样例 {p6['stamp_sample']}")
        if not p6["target_gt_110"]:
            failures.append(f"P6 波规模 {args.wave} 不满足 >110")
        if not p6["all_blocked"]:
            failures.append(f"P6 波存在非闸拒结果：{p6['counter']}")

        # ---- 终态点名 + 09 切口 + 影子对账 ----
        ship = requests.get(base_url + "/api/ships/1", cookies={"session": cookie}, timeout=30)
        ship_json = ship.json()
        final_status = ship_json.get("dock_status")
        report["final_ship"] = {"id": 1, "ship_name": ship_json.get("ship_name"),
                                "dock_status": final_status}
        if final_status and "适航" in final_status:
            failures.append(f"终态名册坞态被抬成适航形态：{final_status}")
        print(f"[race_dd_survey_state_09] 终态海岚号坞态 = {final_status!r}（不含适航）")

        cut = requests.get(
            base_url + "/api/dd-f09/cut",
            params={"ship_name": "海岚号"},
            cookies={"session": cookie}, timeout=30,
        ).json()
        report["final_cut"] = {
            "lamp": (cut.get("gate") or {}).get("lamp"),
            "eligible": (cut.get("gate") or {}).get("eligible_to_raise_seaworthy"),
            "snapshot_conclusion": (cut.get("snapshot") or {}).get("conclusion"),
            "shadow_count": len(cut.get("shadows") or []),
            "bone_tag": cut.get("bone_tag"),
        }
        if (cut.get("gate") or {}).get("eligible_to_raise_seaworthy"):
            failures.append("终态 09 切口仍判定可抬适航")

        recon = requests.post(
            base_url + "/api/dd-f09/reconcile",
            json={"ship_id": 1},
            cookies={"session": cookie}, timeout=60,
        )
        recon_json = recon.json()
        recon_report = recon_json.get("report") or {}
        report["final_reconcile"] = {
            "http": recon.status_code,
            "recon_no": recon_report.get("recon_no"),
            "consistent": recon_report.get("consistent"),
            "checks": recon_report.get("checks"),
            "all_shadows_red": recon_report.get("all_shadows_red"),
        }
        print(f"[race_dd_survey_state_09] 影子对账-09 {recon_report.get('recon_no')} "
              f"consistent={recon_report.get('consistent')} checks={recon_report.get('checks')}")
        if recon.status_code != 200 or not recon_report.get("consistent"):
            failures.append(f"终态影子对账不一致：{json.dumps(report['final_reconcile'], ensure_ascii=False)}")

    finally:
        if server_cm is not None:
            server_cm.__exit__(None, None, None)

    total_elapsed = time.perf_counter() - overall_started
    passed = not failures
    report["passed"] = passed
    report["failures"] = failures
    report["elapsed_s"] = round(total_elapsed, 3)
    report["timing_self_check"] = "通过" if passed else "未通过"
    out_path = write_json_report(args.out, report)

    print("-" * 72)
    if passed:
        print(f"race_dd_survey_state_09 抢锁 PASS：{args.rounds} 成对轮全部「驳回不通过 + 抬态 409 闸拒」无双成")
        print(f"P6 压迫 PASS：wave={args.wave}（大于一百一十且大于110）全部 BLOCKED，"
              f"波耗时 {report['p6_wave']['elapsed_s']}s")
        print(f"影子对账-09 终态 consistent=True；报告 {out_path}")
        print(f"耗时自检：通过（race 总耗时 {total_elapsed:.2f}s）")
        print(f"尾签 {TAIL_SIGN}")
        return 0
    print("race_dd_survey_state_09 FAIL：")
    for f in failures:
        print("  - " + f)
    print(f"报告 {out_path}")
    print(f"耗时自检：未通过（race 总耗时 {total_elapsed:.2f}s） 尾签 {TAIL_SIGN}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
