"""drydock-09 三件套（tests/test_dd_f09_a.py）——先红后绿。

骨签（主链路钉）：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09

场景夹具：海岚号（IMO 9870123）贯验单 EX-2026-077 检查项含
thickness_ok=false / cert_ready=false，完成贯验必为「不通过/未放行」；
驳回章编号必须写入船名册备注；贯验结论章与坞态芯片同票；
贯验未过禁止抬「适航」坞态形态。

三件套：
  失败测甲 test_f09_a_...   盯坞态写口：未过却抬适航，写口必须拒（先红）。
  失败测乙 test_f09_b_...   盯贯验旁路：影子对账不得把未过结论影标已过绿（先红）。
  争用测   test_f09_c_...   驳回与抬态同刻双请求抢锁：不得双成（race_dd_survey_state_09）。

并发双请求脚本：scripts/race_dd_survey_state_09.py（P6 压迫 > 110）。
影子对账：scripts/shadow_reconcile_09.py（同事务双写联查影子对账-09）。
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(BACKEND), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# 必须在 import db 之前锁定独立数据目录
os.environ.setdefault("DRYDOCK_DATA", tempfile.mkdtemp(prefix="drydock-dd-f09-a-"))

import db  # noqa: E402
import dd_f09_fixture as fx  # noqa: E402
from services.dock_gate import (  # noqa: E402
    BONE_TAG,
    GATE_CODE,
    DockGateBlocked,
    list_gate_chips,
    list_gate_shadows,
    list_gate_snapshots,
    passed_raise_set,
    reconcile_shadow_09,
    rejection_stamp_no,
    try_mark_shadow_green,
)
from services.exit_survey import complete_survey  # noqa: E402
from services.ship_registry import get_ship, update_ship_status  # noqa: E402


class DdF09GateThreePieceTest(unittest.TestCase):
    """drydock-09 贯验未过禁抬坞态闸 · 三件套。"""

    def setUp(self) -> None:
        fx.reset_database()
        from starlette.testclient import TestClient

        import main

        self.client = TestClient(main.app)
        login = self.client.post(
            "/login",
            data={"username": "dispatcher", "password": "drydock"},
            follow_redirects=False,
        )
        self.assertEqual(login.status_code, 303, login.text)

    # ------------------------------------------------------------------
    # 失败测甲：盯坞态写口（ship_registry.update_ship_status / HTTP 状态口）
    # ------------------------------------------------------------------
    def test_f09_a_dock_write_port_blocks_raise_when_survey_rejected(self) -> None:
        # —— 先用夹具复现功能09：海岚号贯验驳回 ——
        survey = fx.hailan_survey()
        self.assertEqual(survey["survey_no"], fx.HAILAN_SURVEY_NO)
        done = fx.reject_hailan_survey()
        self.assertEqual(done["result"], "不通过")
        self.assertEqual(done["gate_clearance"], "未放行")

        stamp_no = rejection_stamp_no(fx.HAILAN_SURVEY_NO)
        self.assertEqual(stamp_no, "BH-F09-EX-2026-077")

        # 驳回章编号必须写入名册备注（ship_registry.notes）
        ship = get_ship(fx.hailan_ship()["id"])
        self.assertIn(stamp_no, ship["notes"])
        self.assertIn("驳回章", ship["notes"])
        self.assertIn(BONE_TAG, ship["notes"])

        # —— 甲：贯验未过却抬适航坞态，坞态写口必须闸住 ——
        with self.assertRaises(DockGateBlocked) as caught:
            update_ship_status(1, fx.SEAWORTHY_TARGET, "dispatcher")
        self.assertEqual(caught.exception.code, GATE_CODE)
        self.assertEqual(caught.exception.stamp_no, stamp_no)
        self.assertEqual(caught.exception.attempted_status, "适航")

        # 坞态灯点名：名册坞态不得变成适航
        self.assertNotIn("适航", get_ship(1)["dock_status"])

        # 未过偷抬留「未过旁影」红影，供影子对账
        shadows = list_gate_shadows(1)
        self.assertTrue(
            any(s["mark"] == "红" and s["attempted_status"] == "适航" for s in shadows),
            shadows,
        )

        # HTTP 坞态写口同样拒绝（409 闸码 + 驳回章编号回传）
        resp = self.client.post("/api/ships/1/status", json={"dock_status": "适航"})
        self.assertEqual(resp.status_code, 409, resp.text)
        body = resp.json()
        self.assertEqual(body["code"], GATE_CODE)
        self.assertIn(stamp_no, body.get("stamp_no", ""))
        self.assertNotIn("适航", self.client.get("/api/ships/1").json()["dock_status"])

        # 09 切口读模型：结论灯红、闸判定禁抬、骨签可见
        cut = self.client.get("/api/dd-f09/cut", params={"ship_name": fx.HAILAN_NAME})
        self.assertEqual(cut.status_code, 200, cut.text)
        cut_json = cut.json()
        self.assertFalse(cut_json["gate"]["eligible_to_raise_seaworthy"])
        self.assertEqual(cut_json["snapshot"]["conclusion"], "不通过")
        self.assertEqual(cut_json["snapshot"]["stamp_kind"], "驳回章")
        self.assertIn(BONE_TAG, json.dumps(cut_json, ensure_ascii=False))

        # —— 正向对照（形态A 读集）：已过可抬集合内的船允许抬，且章票同票 ——
        from db import execute as db_execute

        with db.connect() as conn:
            pass_sid = db_execute(
                conn,
                """
                INSERT INTO exit_surveys
                    (ship_id, survey_no, checklist_json, result, surveyed_by,
                     surveyed_at, gate_clearance)
                VALUES (2, 'EX-F09-PASS-02', ?, '待贯验', NULL, NULL, '未放行')
                """,
                (json.dumps(
                    {"hull_repair": True, "thickness_ok": True, "cert_ready": True},
                    ensure_ascii=False,
                ),),
            )
        passed = complete_survey(int(pass_sid), "dispatcher")
        self.assertEqual(passed["result"], "通过")
        raised = update_ship_status(2, "适航", "dispatcher")
        self.assertEqual(raised["dock_status"], "适航")

        snap2 = [s for s in list_gate_snapshots(2) if s["survey_no"] == "EX-F09-PASS-02"][0]
        chips2 = list_gate_chips(2)
        self.assertTrue(
            any(
                c["ticket_no"] == snap2["ticket_no"]
                and c["stamp_no"] == snap2["stamp_no"]
                for c in chips2
            ),
            "结论章与坞态芯片必须同票",
        )
        read_set = {row["ship_id"] for row in passed_raise_set()}
        self.assertIn(2, read_set)
        self.assertNotIn(1, read_set)

    # ------------------------------------------------------------------
    # 失败测乙：盯贯验旁路 / 影子对账（未过结论影不得标已过绿）
    # ------------------------------------------------------------------
    def test_f09_b_shadow_reconcile_keeps_rejected_shadow_red(self) -> None:
        fx.reject_hailan_survey()
        with self.assertRaises(DockGateBlocked):
            update_ship_status(1, "适航", "dispatcher")

        # 同事务双写联查影子对账-09
        report = reconcile_shadow_09(ship_id=1, actor="dispatcher")
        self.assertTrue(report["consistent"], json.dumps(report, ensure_ascii=False))
        self.assertEqual(report["track"], "snapshot")
        self.assertTrue(report["mutually_exclusive"])
        joint = json.dumps(report["rows"], ensure_ascii=False)
        self.assertIn("不通过", joint)
        self.assertIn("BH-F09-EX-2026-077", joint)
        # 骨签随对账报告与同事务落库的 joint_json 双带
        self.assertEqual(report["bone_tag"], BONE_TAG)
        self.assertIn("drydock-09", json.dumps(report, ensure_ascii=False))
        with db.connect() as conn:
            stored = db.fetch_one(
                conn, "SELECT joint_json FROM dock_gate_reconciliations WHERE recon_no = ?",
                (report["recon_no"],),
            )["joint_json"]
        self.assertIn(BONE_TAG, stored)

        shadow = next(s for s in list_gate_shadows(1) if s["attempted_status"] == "适航")
        self.assertEqual(shadow["mark"], "红")

        # 旁路攻击：对账把未过结论影标成「已过绿」→ 服务闸必须拒
        with self.assertRaises(DockGateBlocked):
            try_mark_shadow_green(int(shadow["id"]), "dispatcher")

        # 库层互斥触发器同样拒（防单点假绿）
        with self.assertRaises(sqlite3.Error):
            with db.connect() as conn:
                conn.execute(
                    "UPDATE dock_gate_shadows SET mark = '绿' WHERE id = ?",
                    (shadow["id"],),
                )

        # 坞检快照闸键拒回刷（结论不得被回刷成通过）
        snap = list_gate_snapshots(1)[0]
        self.assertEqual(snap["conclusion"], "不通过")
        with self.assertRaises(sqlite3.Error):
            with db.connect() as conn:
                conn.execute(
                    "UPDATE dock_gate_snapshots SET conclusion = '通过' WHERE id = ?",
                    (snap["id"],),
                )

        # HTTP 旁路标绿口同样 409
        resp = self.client.post(f"/api/dd-f09/shadows/{shadow['id']}/mark-green", json={})
        self.assertEqual(resp.status_code, 409, resp.text)
        self.assertEqual(resp.json()["code"], GATE_CODE)

        # 再对账：仍一致，影子仍红，没有任何绿影
        report2 = reconcile_shadow_09(ship_id=1, actor="dispatcher")
        self.assertTrue(report2["consistent"], json.dumps(report2, ensure_ascii=False))
        shadows_after = list_gate_shadows(1)
        self.assertTrue(all(s["mark"] == "红" for s in shadows_after))

        # 对账记录已同事务落账
        with db.connect() as conn:
            n = db.fetch_one(conn, "SELECT COUNT(*) AS n FROM dock_gate_reconciliations")["n"]
        self.assertGreaterEqual(int(n), 2)

    # ------------------------------------------------------------------
    # 争用失败测：驳回与抬态同刻双请求抢锁（race_dd_survey_state_09）
    # ------------------------------------------------------------------
    def test_f09_c_race_reject_and_raise_no_double_success(self) -> None:
        rounds = 24
        outcomes: list[tuple[str, int, str]] = []
        out_lock = threading.Lock()

        def run_round(i: int) -> None:
            survey = fx.make_race_survey(i)
            barrier = threading.Barrier(2)

            def reject_worker() -> None:
                barrier.wait()
                try:
                    row = complete_survey(int(survey["id"]), "dispatcher")
                    with out_lock:
                        outcomes.append(("reject", i, str(row["result"])))
                except Exception as exc:  # noqa: BLE001
                    with out_lock:
                        outcomes.append(("reject", i, f"ERR:{type(exc).__name__}:{exc}"))

            def raise_worker() -> None:
                barrier.wait()
                try:
                    row = update_ship_status(1, "适航", "dispatcher")
                    with out_lock:
                        outcomes.append(("raise", i, f"OK:{row.get('dock_status')}"))
                except DockGateBlocked:
                    with out_lock:
                        outcomes.append(("raise", i, "BLOCKED"))
                except Exception as exc:  # noqa: BLE001
                    with out_lock:
                        outcomes.append(("raise", i, f"ERR:{type(exc).__name__}:{exc}"))

            t1 = threading.Thread(target=reject_worker, name=f"f09-reject-{i}")
            t2 = threading.Thread(target=raise_worker, name=f"f09-raise-{i}")
            t1.start()
            t2.start()
            t1.join(timeout=30)
            t2.join(timeout=30)

        for i in range(rounds):
            run_round(i)

        raise_rows = [o for o in outcomes if o[0] == "raise"]
        reject_rows = [o for o in outcomes if o[0] == "reject"]
        self.assertEqual(len(raise_rows), rounds, outcomes)
        self.assertEqual(len(reject_rows), rounds, outcomes)
        # 争用红线：驳回与抬态同刻不得双成——抬态每一轮都必须被闸
        self.assertTrue(
            all(o[2] == "BLOCKED" for o in raise_rows),
            f"出现抬态双成/异常：{Counter(o[2] for o in raise_rows)}",
        )
        self.assertTrue(
            all(o[2] == "不通过" for o in reject_rows),
            f"竞速贯验结论异常：{Counter(o[2] for o in reject_rows)}",
        )

        # 名册坞态最终点名：海岚号不得挂适航形态
        self.assertNotIn("适航", get_ship(1)["dock_status"])

        # 每张竞速驳回单都有不可回刷快照（结论章），每次抢抬都有红影（芯片闸迹）
        snaps = list_gate_snapshots(1)
        self.assertEqual(len(snaps), rounds)
        self.assertTrue(all(s["conclusion"] == "不通过" for s in snaps))
        shadows = list_gate_shadows(1)
        self.assertGreaterEqual(len(shadows), rounds)
        self.assertTrue(all(s["mark"] == "红" for s in shadows))

        # P6 压迫波：128 个抬态请求同刻抢坞态写口锁（目标 > 110）
        wave = 128
        self.assertGreater(wave, 110)
        wave_barrier = threading.Barrier(wave)
        wave_results: list[str] = []
        wave_lock = threading.Lock()

        def wave_raise() -> None:
            wave_barrier.wait()
            try:
                update_ship_status(1, "适航", "dispatcher")
                with wave_lock:
                    wave_results.append("OK")
            except DockGateBlocked:
                with wave_lock:
                    wave_results.append("BLOCKED")
            except Exception as exc:  # noqa: BLE001
                with wave_lock:
                    wave_results.append(f"ERR:{type(exc).__name__}")

        threads = [threading.Thread(target=wave_raise, name=f"f09-p6-{k}") for k in range(wave)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        self.assertEqual(len(wave_results), wave, f"压迫波有线程未返回：{Counter(wave_results)}")
        self.assertNotIn("OK", wave_results)
        self.assertTrue(
            all(r == "BLOCKED" for r in wave_results),
            f"P6 压迫出现非闸拒结果：{Counter(wave_results)}",
        )

        # 抢锁后影子对账仍一致
        report = reconcile_shadow_09(ship_id=1, actor="race_dd_survey_state_09")
        self.assertTrue(report["consistent"], json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
