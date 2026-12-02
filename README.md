# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测

## drydock-09 · 贯验未过禁抬坞态闸

**骨签（主链路钉）**：`drydock-09-贯验未过禁抬坞态闸`　**尾签**：`drydock-09`

现场缺陷：海岚号（IMO `9870123`，种子 ship_id=1）出坞贯验单 `EX-2026-077`
检查项 `thickness_ok=false / cert_ready=false`，贯验结论 **不通过 / 未放行**；
但船名册坞态写口原本不绑贯验结论，可把坞态强抬成 `适航`，结论灯与坞态灯互相矛盾，
驳回与抬态同刻还会互盖名册。

### 工程形态择定：形态 A（已落地，形态 B 不启用）

- **形态 A · 坞检快照闸键轨**：贯验完成同一事务写 `dock_gate_snapshots`
  （`gate_key`/`ticket_no`/`stamp_no` 只追加，UPDATE/DELETE 由触发器 `RAISE(ABORT)`
  拒回刷）；名册坞态写口 `ship_registry.update_ship_status → services.dock_gate.apply_dock_status`
  对任何含「适航」的目标态 fail-closed 闸判，只挂读集 `passed_raise_set()`
  （每船最新贯验单对应 `conclusion='通过' AND eligible=1` 的快照）。
- 驳回章编号 `BH-F09-EX-2026-077` 幂等写入 `ships.notes`（名册备注）；
  结论章与坞态芯片共用 `ticket_no=TICKET-F09-EX-2026-077`（同票，芯片表
  `dock_state_chips`）。
- 未过强抬不改正名册，落 `dock_gate_shadows` 恒红旁影（含闸判当时结论与
  sha256 指纹）；红影→绿由服务闸 + 库触发器双拒。**影子仅审计，绝不进可抬读集**
  —— 旁路与快照互斥。形态 B（适航旁路账册指纹集双轨）经评估后**不选**，无读挂载。
- 抢锁：进程级 `DD_F09_GATE_LOCK` 串行「贯验完成绑票事务」与「坞态抬升闸事务」，
  跨进程由 SQLite `BEGIN IMMEDIATE` + `busy_timeout=10000` 兜底。

### 09 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/dd-f09/cut?ship_name=海岚号` | 五页 09 切口读模型（结论灯红/绿/灰、闸判定、章票键、备注、红影/芯片、五链计数） |
| GET | `/api/dd-f09/passed-raise-set` | 形态 A 已过可抬集合读集 |
| POST | `/api/dd-f09/reconcile` | 影子对账-09（同事务联查双写 `dock_gate_reconciliations`） |
| POST | `/api/dd-f09/shadows/{id}/mark-green` | 旁路标绿攻击（必 409 `DD_F09_GATE_BLOCKED`） |
| POST | `/api/ships/{id}/status` | 坞态写口；未过抬适航 → 409 + 驳回章/同票号载荷 |

### 测试与脚本（先红后绿）

```bash
python3 -m pytest tests/test_dd_f09_a.py -v   # 三件套：甲盯写口 / 乙盯旁路对账 / 丙争用+P6
python3 -m pytest tests/ -q                   # 全量 7 passed（含既有主链、seed 回归）
python3 scripts/repro_dd_f09.py               # 夹具复现：红场景 → GREEN_GATE_SEALED
python3 scripts/shadow_reconcile_09.py        # 同事务双写联查影子对账-09
python3 scripts/race_dd_survey_state_09.py    # 24 成对双请求抢锁 + P6 波 128（>110）
python3 scripts/verify_dd_f09_pages.py        # 五页依次核 09 切口
python3 scripts/run_dd_f09_acceptance.py      # 总验收 + 耗时自检（产物 dd_f09_verify_report.json）
```

五页 09 切口核验顺序（面板 `[data-dd-f09-cut="海岚号"]`，common.js 统一渲染）：
**出坞贯验 `/exit-survey` → 船名册 `/ships` → 适航放行证 `/seaworth-cert`
→ 扣留匣 `/detention-vault` → 进坞申请 `/dock-intake`**。

红阶段证据：`dd_f09_red_repro.log/json`（矛盾复现）、
`dd_f09_tests_red_three.log`（三件套红）；绿阶段证据：
`dd_f09_tests_green2.log`、`dd_f09_full_regression.log`、
`dd_f09_shadow_reconcile_report.json`、`dd_f09_race_report.json`、
`dd_f09_pages_report.json`、`dd_f09_verify_report.json`。

> 注：本环境无 docker CLI，验收以本地 `python -m uvicorn main:app` 子进程
> （与 Dockerfile CMD 同模块同参数）+ pytest/TestClient 完成；compose 挂载
> `./frontend:/app/frontend:ro`，前端改动随挂载即时生效，后端改动需
> `docker compose up -d --build` 重建镜像。

尾签：`drydock-09`　耗时自检：通过
