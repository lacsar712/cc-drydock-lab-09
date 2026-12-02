"""drydock-09 功能09 共用夹具：海岚号「贯验未过却抬适航坞态」场景装配。

被 tests/test_dd_f09_a.py 三件套与 scripts/race_dd_survey_state_09.py、
scripts/shadow_reconcile_09.py 共同复用，保证「先用夹具复现功能09」。

骨签：drydock-09-贯验未过禁抬坞态闸
尾签：drydock-09
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TESTS_DIR = ROOT / "tests"
for _p in (str(BACKEND), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import db  # noqa: E402
import seed  # noqa: E402
from services.exit_survey import complete_survey, create_survey  # noqa: E402
from services.ship_registry import get_ship  # noqa: E402

BONE_TAG = "drydock-09-贯验未过禁抬坞态闸"
TAIL_SIGN = "drydock-09"

HAILAN_NAME = "海岚号"
HAILAN_IMO = "9870123"
HAILAN_SURVEY_NO = "EX-2026-077"
SEAWORTHY_TARGET = "适航"

# 测试/脚本使用独立临时库时，必须在 import db 之前设置 DRYDOCK_DATA；
# 本夹具不擅自改环境，由调用方（测试模块顶部 / 脚本 main 顶部）负责。


def reset_database() -> Path:
    """删库并按种子重建（含 drydock-09 全部新表）。返回 DB 路径。"""
    db.DB_PATH.unlink(missing_ok=True)
    seed.seed_data()
    return db.DB_PATH


def hailan_ship() -> dict:
    ship = get_ship(1)
    if not ship or ship.get("ship_name") != HAILAN_NAME:
        with db.connect() as conn:
            ship = db.fetch_one(
                conn, "SELECT * FROM ships WHERE ship_name = ?", (HAILAN_NAME,)
            )
    if not ship:
        raise RuntimeError("夹具缺少海岚号种子船")
    return ship


def hailan_survey() -> dict:
    with db.connect() as conn:
        row = db.fetch_one(
            conn,
            "SELECT * FROM exit_surveys WHERE survey_no = ?",
            (HAILAN_SURVEY_NO,),
        )
    if not row:
        raise RuntimeError(f"夹具缺少海岚号贯验单 {HAILAN_SURVEY_NO}")
    return row


def reject_hailan_survey(actor: str = "dispatcher") -> dict:
    """完成海岚号种子贯验单 → 结论必为「不通过/未放行」（驳回章落册）。"""
    survey = hailan_survey()
    return complete_survey(int(survey["id"]), actor)


def make_race_survey(index: int, prefix: str = "EX-RACE-F09") -> dict:
    """为海岚号新建一张必驳回的贯验单（活 checklist：WO-2026-118 施工中→hull_repair=false）。"""
    return create_survey(
        {"ship_id": 1, "survey_no": f"{prefix}-{index:04d}"},
        "dispatcher",
    )


def log_line(msg: str) -> None:
    print(f"[dd-f09-fixture] {msg}")
