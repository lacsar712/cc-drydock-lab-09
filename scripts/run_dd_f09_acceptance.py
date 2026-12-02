#!/usr/bin/env python3
"""run_dd_f09_acceptance —— drydock-09 收工总验收（含耗时自检）。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

顺序执行（每步留日志 + 记录耗时/退出码）：
  1. 全量 pytest（tests/，含三件套 test_dd_f09_a.py 与既有主链/种子回归）
  2. node --check 三个前端 JS
  3. scripts/shadow_reconcile_09.py      （影子对账-09 artifact）
  4. scripts/race_dd_survey_state_09.py  （并发双请求抢锁 + P6>110）
  5. scripts/verify_dd_f09_pages.py      （五页依次核 09 切口）

产物：/workspace/dd_f09_verify_report.json 与 dd_f09_acceptance_*.log
全部通过时末行打印：耗时自检：通过（总耗时 Xs） 尾签 drydock-09
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT

BONE_TAG = "drydock-09-贯验未过禁抬坞态闸"
TAIL_SIGN = "drydock-09"

STEPS: list[dict[str, Any]] = [
    {
        "key": "fixture_repro_09",
        "title": "夹具复现功能09（红场景→形态A 封闸确认）",
        "cmd": [sys.executable, "scripts/repro_dd_f09.py"],
        "log": "dd_f09_acceptance_repro.log",
        "timeout": 120,
    },
    {
        "key": "pytest_full",
        "title": "全量 pytest（三件套 + 主链/种子回归）",
        "cmd": [sys.executable, "-m", "pytest", "tests/", "-q", "--tb=short"],
        "log": "dd_f09_acceptance_pytest.log",
        "timeout": 300,
    },
    {
        "key": "node_check_common",
        "title": "node --check frontend/js/common.js",
        "cmd": ["node", "--check", "frontend/js/common.js"],
        "log": "dd_f09_acceptance_node_common.log",
        "timeout": 60,
    },
    {
        "key": "node_check_exit",
        "title": "node --check frontend/js/pages/exit_survey.js",
        "cmd": ["node", "--check", "frontend/js/pages/exit_survey.js"],
        "log": "dd_f09_acceptance_node_exit.log",
        "timeout": 60,
    },
    {
        "key": "node_check_ships",
        "title": "node --check frontend/js/pages/ships.js",
        "cmd": ["node", "--check", "frontend/js/pages/ships.js"],
        "log": "dd_f09_acceptance_node_ships.log",
        "timeout": 60,
    },
    {
        "key": "shadow_reconcile_09",
        "title": "影子对账-09（同事务双写联查）",
        "cmd": [sys.executable, "scripts/shadow_reconcile_09.py"],
        "log": "dd_f09_acceptance_shadow.log",
        "timeout": 180,
        "report_json": "dd_f09_shadow_reconcile_report.json",
    },
    {
        "key": "race_dd_survey_state_09",
        "title": "race_dd_survey_state_09（24 成对轮 + P6 128>110 抢锁）",
        "cmd": [sys.executable, "scripts/race_dd_survey_state_09.py"],
        "log": "dd_f09_acceptance_race.log",
        "timeout": 420,
        "report_json": "dd_f09_race_report.json",
    },
    {
        "key": "verify_dd_f09_pages",
        "title": "五页依次核 09 切口",
        "cmd": [sys.executable, "scripts/verify_dd_f09_pages.py"],
        "log": "dd_f09_acceptance_pages.log",
        "timeout": 300,
        "report_json": "dd_f09_pages_report.json",
    },
]


def run_step(step: dict[str, Any]) -> dict[str, Any]:
    log_path = LOG_DIR / step["log"]
    started = time.perf_counter()
    print(f"\n===== [{step['key']}] {step['title']} =====", flush=True)
    try:
        with open(log_path, "wb") as log_f:
            proc = subprocess.run(
                step["cmd"],
                cwd=str(ROOT),
                stdout=log_f,
                stderr=subprocess.STDOUT,
                timeout=step["timeout"],
                env=os.environ.copy(),
            )
        rc = proc.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        rc = 124
        timed_out = True
        log_path.write_text(
            (log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else "")
            + f"\n[acceptance] 步骤超时 {step['timeout']}s\n",
            encoding="utf-8",
        )
    elapsed = time.perf_counter() - started
    tail = ""
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        tail = "\n".join(lines[-12:])
    except Exception:  # noqa: BLE001
        pass
    print(tail, flush=True)
    result: dict[str, Any] = {
        "key": step["key"],
        "title": step["title"],
        "cmd": " ".join(step["cmd"]),
        "rc": rc,
        "timed_out": timed_out,
        "elapsed_s": round(elapsed, 2),
        "log": str(log_path.relative_to(ROOT)),
        "pass": rc == 0,
        "tail": tail,
    }
    if step.get("report_json"):
        rp = ROOT / step["report_json"]
        if rp.exists():
            try:
                data = json.loads(rp.read_text(encoding="utf-8"))
                result["artifact"] = {
                    "path": str(rp.relative_to(ROOT)),
                    "passed": data.get("passed"),
                    "timing_self_check": data.get("timing_self_check"),
                    "elapsed_s": data.get("elapsed_s"),
                }
                if data.get("passed") is False:
                    result["pass"] = False
            except Exception as exc:  # noqa: BLE001
                result["artifact_read_error"] = str(exc)
                result["pass"] = False
    return result


def main() -> int:
    overall_started = time.perf_counter()
    print("=" * 78)
    print("drydock-09 收工总验收：贯验未过禁抬坞态闸（形态A：快照闸键 + 已过可抬集合）")
    print(f"骨签 {BONE_TAG}")
    print(f"尾签 {TAIL_SIGN}")
    print("=" * 78)

    results = []
    for step in STEPS:
        results.append(run_step(step))

    total_elapsed = time.perf_counter() - overall_started
    all_pass = all(r["pass"] for r in results)

    # 证据文件清点
    evidence = {}
    for name in [
        "dd_f09_red_repro.json",
        "dd_f09_red_repro.log",
        "dd_f09_fixture_check.json",
        "dd_f09_fixture_check.log",
        "dd_f09_tests_red_three.log",
        "dd_f09_tests_red.log",
        "dd_f09_tests_green.log",
        "dd_f09_tests_green2.log",
        "dd_f09_full_regression.log",
        "dd_f09_shadow_reconcile_report.json",
        "dd_f09_race_report.json",
        "dd_f09_pages_report.json",
    ]:
        p = ROOT / name
        evidence[name] = {"exists": p.exists(), "bytes": p.stat().st_size if p.exists() else 0}

    report = {
        "acceptance": "run_dd_f09_acceptance",
        "bone_tag": BONE_TAG,
        "tail_sign": TAIL_SIGN,
        "chosen_form": "A",
        "chosen_form_desc": "形态A：坞检快照表 dock_gate_snapshots 闸键拒回刷 + 名册读集 passed_raise_set；"
                          "dock_gate_shadows 未过旁影恒红仅审计，与快照互斥（形态B 旁路账册不启用）",
        "all_pass": all_pass,
        "steps": results,
        "evidence": evidence,
        "total_elapsed_s": round(total_elapsed, 2),
        "timing_self_check": "通过" if all_pass else "未通过",
    }
    out = ROOT / "dd_f09_verify_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 78)
    for r in results:
        print(f"[{'PASS' if r['pass'] else 'FAIL'}] {r['key']:<28} rc={r['rc']:<3} {r['elapsed_s']:>7.2f}s")
    print("-" * 78)
    print(f" consolidated report: {out}")
    print(f" 总耗时 {total_elapsed:.2f}s")
    if all_pass:
        print(f"耗时自检：通过（总耗时 {total_elapsed:.2f}s，全部步骤/工件 PASS）")
        print(f"尾签 {TAIL_SIGN}")
        return 0
    print("耗时自检：未通过（存在失败步骤，见 dd_f09_verify_report.json 与各日志）")
    print(f"尾签 {TAIL_SIGN}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
