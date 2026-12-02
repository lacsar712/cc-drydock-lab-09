#!/usr/bin/env python3
"""verify_dd_f09_pages —— 收工五页依次核 09 切口。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

核验顺序（工令钉死）：
  1. 出坞贯验 /exit-survey
  2. 船名册   /ships
  3. 适航放行证 /seaworth-cert
  4. 扣留匣   /detention-vault
  5. 进坞申请 /dock-intake

每页断言：HTTP 200（登录态）、静态 HTML 含 data-dd-f09-cut="海岚号" 面板、
含骨签与尾签；并联查静态资源（common.js 渲染器 / 两页表格新列 / CSS）与
09 读模型 API（红灯 + BH-F09-EX-2026-077 驳回章 + 名册备注落章）。
另验 observer 只读：可看页，写口 403。

运行：
  python3 scripts/verify_dd_f09_pages.py
  python3 scripts/verify_dd_f09_pages.py --base-url http://127.0.0.1:12928
产物：/workspace/dd_f09_pages_report.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import requests

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from dd_f09_support import (  # noqa: E402
    BONE_TAG,
    FIVE_PAGES_IN_ORDER,
    GATE_CODE,
    HAILAN_NAME,
    HAILAN_SURVEY_NO,
    TAIL_SIGN,
    LiveServer,
    login_session,
    session_cookie,
    write_json_report,
)

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "dd_f09_pages_report.json"
STAMP_NO = f"BH-F09-{HAILAN_SURVEY_NO}"

STATIC_CHECKS = [
    ("/static/js/common.js", ["renderDdF09Cut", "data-dd-f09-cut", BONE_TAG, "影子对账-09", TAIL_SIGN]),
    ("/static/js/pages/exit_survey.js", ["结论章编号", "stamp_no", "gate_ticket_no"]),
    ("/static/js/pages/ships.js", ["名册备注", "notesCell", "notes"]),
    ("/static/css/drydock.css", ["dd-f09-panel", "dd-lamp-red", "dd-stamp-deny", "dd-f09-chain"]),
]


def bootstrap_red_state(base_url: str, sess: requests.Session) -> dict[str, Any]:
    """把海岚号 canonical 09 状态做出来：驳回 EX-2026-077 + 一次被闸强抬 + 对账。"""
    surveys = sess.get(base_url + "/api/surveys", params={"ship_id": 1}, timeout=30).json()["items"]
    target = next((s for s in surveys if s.get("survey_no") == HAILAN_SURVEY_NO), None)
    if target is None:
        raise RuntimeError(f"种子缺少 {HAILAN_SURVEY_NO}")
    comp = sess.post(base_url + f"/api/surveys/{target['id']}/complete", timeout=60)
    comp_json = comp.json()
    if comp.status_code != 200 or (comp_json.get("item") or {}).get("result") != "不通过":
        raise RuntimeError(f"贯验驳回 bootstrap 失败：{comp.status_code} {comp.text[:200]}")
    raise_resp = sess.post(base_url + "/api/ships/1/status",
                           json={"dock_status": "适航"}, timeout=60)
    raise_body = raise_resp.json()
    if not (raise_resp.status_code == 409 and raise_body.get("code") == GATE_CODE
            and raise_body.get("stamp_no") == STAMP_NO):
        raise RuntimeError(f"强抬闸拒 bootstrap 失败：{raise_resp.status_code} {raise_body}")
    recon = sess.post(base_url + "/api/dd-f09/reconcile", json={"ship_id": 1}, timeout=60)
    recon_report = (recon.json() or {}).get("report") or {}
    if not recon_report.get("consistent"):
        raise RuntimeError(f"对账 bootstrap 不一致：{recon_report.get('checks')}")
    return {
        "survey_id": target["id"],
        "recon_no": recon_report.get("recon_no"),
        "raise_status": raise_resp.status_code,
        "raise_stamp": raise_body.get("stamp_no"),
    }


def verify_pages(base_url: str, cookie: str) -> list[dict[str, Any]]:
    page_results = []
    for idx, (path, label) in enumerate(FIVE_PAGES_IN_ORDER, start=1):
        started = time.perf_counter()
        resp = requests.get(base_url + path, cookies={"session": cookie}, timeout=30)
        html = resp.text
        elapsed = time.perf_counter() - started
        checks = {
            "http_200": resp.status_code == 200,
            "has_cut_host": f'data-dd-f09-cut="{HAILAN_NAME}"' in html,
            "has_bone_tag": BONE_TAG in html,
            "has_tail_sign": "drydock-09" in html,
            "has_common_js": "/static/js/common.js" in html,
            "has_page_js": f'/static/js/pages/{path.strip("/")}.js' in html
            or (path == "/exit-survey" and "/static/js/pages/exit_survey.js" in html)
            or (path == "/seaworth-cert" and "/static/js/pages/seaworth_cert.js" in html)
            or (path == "/detention-vault" and "/static/js/pages/detention_vault.js" in html)
            or (path == "/dock-intake" and "/static/js/pages/dock_intake.js" in html),
        }
        ok = all(checks.values())
        page_results.append({
            "order": idx, "path": path, "label": label,
            "http": resp.status_code, "elapsed_s": round(elapsed, 3),
            "checks": checks, "pass": ok,
        })
        flag = "PASS" if ok else "FAIL"
        print(f"  [{idx}/5] {label} {path} → HTTP {resp.status_code} 09切口面板/骨签 "
              f"{'齐全' if ok else '缺失：' + json.dumps(checks, ensure_ascii=False)} [{flag}]")
    return page_results


def verify_static_assets(base_url: str, cookie: str) -> list[dict[str, Any]]:
    results = []
    for asset, needles in STATIC_CHECKS:
        resp = requests.get(base_url + asset, cookies={"session": cookie}, timeout=30)
        text = resp.text
        missing = [n for n in needles if n not in text]
        ok = resp.status_code == 200 and not missing
        results.append({"asset": asset, "http": resp.status_code, "missing": missing, "pass": ok})
        print(f"  静态资源 {asset}: HTTP {resp.status_code} "
              f"{'标记齐全 PASS' if ok else '缺标记 ' + json.dumps(missing, ensure_ascii=False)}")
    return results


def verify_cut_api(base_url: str, cookie: str) -> dict[str, Any]:
    cut = requests.get(base_url + "/api/dd-f09/cut", params={"ship_name": HAILAN_NAME},
                       cookies={"session": cookie}, timeout=30).json()
    ship = requests.get(base_url + "/api/ships/1", cookies={"session": cookie}, timeout=30).json()
    surveys = requests.get(base_url + "/api/surveys", params={"ship_id": 1},
                           cookies={"session": cookie}, timeout=30).json()["items"]
    canon = next((s for s in surveys if s.get("survey_no") == HAILAN_SURVEY_NO), None)

    checks = {
        "cut_found": cut.get("found") is True,
        "lamp_red": (cut.get("gate") or {}).get("lamp") == "红",
        "not_eligible": (cut.get("gate") or {}).get("eligible_to_raise_seaworthy") is False,
        "snapshot_rejected": (cut.get("snapshot") or {}).get("conclusion") == "不通过",
        "stamp_is_bh": (cut.get("snapshot") or {}).get("stamp_no") == STAMP_NO,
        "stamp_kind_reject": (cut.get("snapshot") or {}).get("stamp_kind") == "驳回章",
        "bone_in_cut": BONE_TAG in json.dumps(cut, ensure_ascii=False),
        "notes_has_stamp": STAMP_NO in (ship.get("notes") or ""),
        "notes_has_reject_word": "驳回章" in (ship.get("notes") or ""),
        "roster_not_seaworthy": "适航" not in (ship.get("dock_status") or ""),
        "survey_row_has_stamp": bool(canon and canon.get("stamp_no") == STAMP_NO),
        "track_snapshot": cut.get("track") == "snapshot",
        "mutex": cut.get("mutually_exclusive") is True,
    }
    return {"checks": checks, "pass": all(checks.values()),
            "lamp": (cut.get("gate") or {}).get("lamp"),
            "dock_status": ship.get("dock_status"),
            "notes_excerpt": (ship.get("notes") or "")[-220:],
            "shadow_count": len(cut.get("shadows") or [])}


def verify_observer_guard(base_url: str) -> dict[str, Any]:
    obs = login_session(base_url, username="observer", password="drydock")
    cookie = session_cookie(obs)
    page = obs.get(base_url + "/ships", timeout=30)
    attack = obs.post(base_url + "/api/ships/1/status", json={"dock_status": "适航"}, timeout=30)
    recon = obs.post(base_url + "/api/dd-f09/reconcile", json={"ship_id": 1}, timeout=30)
    checks = {
        "observer_page_200": page.status_code == 200,
        "observer_status_write_403": attack.status_code == 403,
        "observer_reconcile_write_403": recon.status_code == 403,
    }
    return {"checks": checks, "pass": all(checks.values()),
            "status_http": attack.status_code, "recon_http": recon.status_code}


def main() -> int:
    parser = argparse.ArgumentParser(description="verify_dd_f09_pages 五页09切口核验")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--out", default=str(REPORT_PATH))
    args = parser.parse_args()

    started = time.perf_counter()
    print("[verify_dd_f09_pages] 收工五页依次核 09 切口")
    print(f"[verify_dd_f09_pages] 核验顺序：" + " → ".join(lbl for _, lbl in FIVE_PAGES_IN_ORDER))
    print(f"[verify_dd_f09_pages] 骨签 {BONE_TAG}  尾签 drydock-09")

    server_cm = None
    if args.base_url:
        base_url = args.base_url.rstrip("/")
        sess = login_session(base_url)
        cookie = session_cookie(sess)
        server_info = {"mode": "external", "base_url": base_url}
        bootstrap = bootstrap_red_state(base_url, sess)
    else:
        server_cm = LiveServer(log_path=ROOT / "dd_f09_pages_server.log")
        server = server_cm.__enter__()
        base_url = server.base_url
        sess = login_session(base_url)
        cookie = session_cookie(sess)
        server_info = {"mode": "inproc-subprocess-uvicorn", "base_url": base_url,
                       "data_dir": str(server.data_dir), "log": str(server.log_path)}
        bootstrap = bootstrap_red_state(base_url, sess)

    failures: list[str] = []
    try:
        print(f"[verify_dd_f09_pages] 服务 {base_url}；canonical 09 状态已 bootstrap：{bootstrap}")

        print("[verify_dd_f09_pages] —— 五页顺序核验 ——")
        pages = verify_pages(base_url, cookie)
        for p in pages:
            if not p["pass"]:
                failures.append(f"页面 {p['label']} {p['path']} 核验失败：{p['checks']}")

        print("[verify_dd_f09_pages] —— 静态资源标记 ——")
        assets = verify_static_assets(base_url, cookie)
        for a in assets:
            if not a["pass"]:
                failures.append(f"静态资源 {a['asset']} 缺标记：{a['missing']}")

        print("[verify_dd_f09_pages] —— 09 读模型 API 联查 ——")
        api_check = verify_cut_api(base_url, cookie)
        print(f"  cut API checks={json.dumps(api_check['checks'], ensure_ascii=False)}")
        if not api_check["pass"]:
            failures.append(f"09 读模型联查失败：{api_check['checks']}")

        print("[verify_dd_f09_pages] —— observer 只读守卫 ——")
        observer = verify_observer_guard(base_url)
        print(f"  observer checks={json.dumps(observer['checks'], ensure_ascii=False)}")
        if not observer["pass"]:
            failures.append(f"observer 只读守卫不符：{observer['checks']}")

        elapsed = time.perf_counter() - started
        passed = not failures
        report = {
            "script": "verify_dd_f09_pages",
            "bone_tag": BONE_TAG,
            "tail_sign": "drydock-09",
            "server": server_info,
            "bootstrap": bootstrap,
            "page_order": [{"order": o, "path": p, "label": lbl}
                           for o, (p, lbl) in enumerate(FIVE_PAGES_IN_ORDER, start=1)],
            "pages": pages,
            "static_assets": assets,
            "cut_api": api_check,
            "observer_guard": observer,
            "passed": passed,
            "failures": failures,
            "elapsed_s": round(elapsed, 3),
            "timing_self_check": "通过" if passed else "未通过",
        }
        out_path = write_json_report(args.out, report)
    finally:
        if server_cm is not None:
            server_cm.__exit__(None, None, None)

    print("-" * 72)
    if passed:
        print("五页09切口核验 PASS（出坞贯验 → 船名册 → 适航放行证 → 扣留匣 → 进坞申请）")
        print(f"09 读模型：红灯 {api_check['lamp']}，{STAMP_NO} 已入名册备注，名册坞态="
              f"{api_check['dock_status']!r}")
        print(f"产物报告 {out_path}")
        print(f"耗时自检：通过（五页核验耗时 {elapsed:.2f}s）")
        print("尾签 drydock-09")
        return 0
    print("五页09切口核验 FAIL：")
    for f in failures:
        print("  - " + f)
    print(f"产物报告 {args.out}")
    print(f"耗时自检：未通过（{elapsed:.2f}s） 尾签 drydock-09")
    return 1


if __name__ == "__main__":
    sys.exit(main())
