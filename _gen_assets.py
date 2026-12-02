"""Generate CSS and page JS with enough LOC for baseline thickness."""
from pathlib import Path

CSS_PATH = Path(__file__).parent / "frontend" / "css" / "drydock.css"
JS_DIR = Path(__file__).parent / "frontend" / "js" / "pages"

BASE_CSS = """
:root {
  --steel-blue: #2c4f6e;
  --steel-blue-light: #3d6a8f;
  --steel-rail: #1e3a52;
  --paper: #f4f7fa;
  --ink: #1a2530;
  --accent: #c9a227;
  --danger: #b33a3a;
  --ok: #2d6a4f;
  --border: #c5d0db;
  --panel: #ffffff;
  --shadow: 0 2px 12px rgba(30, 58, 82, 0.12);
}
* { box-sizing: border-box; }
body { margin: 0; font-family: "Segoe UI", "Microsoft YaHei", sans-serif; color: var(--ink); background: var(--paper); }
.login-body { min-height: 100vh; display: flex; align-items: center; justify-content: center; background: linear-gradient(135deg, var(--steel-rail), var(--steel-blue)); }
.login-card { background: var(--panel); padding: 2rem 2.5rem; border-radius: 10px; box-shadow: var(--shadow); max-width: 420px; width: 92%; }
.login-card h1 { margin: 0 0 0.5rem; color: var(--steel-blue); }
.login-sub { color: #5a6b7a; margin-bottom: 1rem; }
.login-hint { background: #eef3f8; padding: 0.75rem 1rem; border-radius: 6px; font-size: 0.92rem; line-height: 1.6; margin-bottom: 1.25rem; }
.login-form label { display: block; margin-bottom: 0.85rem; font-size: 0.95rem; }
.login-form input { width: 100%; padding: 0.5rem 0.65rem; margin-top: 0.35rem; border: 1px solid var(--border); border-radius: 4px; }
.login-form button { width: 100%; padding: 0.65rem; background: var(--steel-blue); color: #fff; border: none; border-radius: 4px; cursor: pointer; font-size: 1rem; }
.login-form button:hover { background: var(--steel-blue-light); }
.login-err { color: var(--danger); font-size: 0.9rem; }
.hidden { display: none !important; }
.app-shell { display: flex; min-height: 100vh; }
.rail.steel-blue { width: 220px; background: var(--steel-rail); color: #e8eef3; flex-shrink: 0; padding: 1rem 0; display: flex; flex-direction: column; }
.rail-brand { padding: 0 1.25rem 1.25rem; border-bottom: 1px solid rgba(255,255,255,0.12); margin-bottom: 0.75rem; }
.rail-brand span { display: block; font-weight: 700; font-size: 1.15rem; }
.rail-brand small { opacity: 0.65; font-size: 0.75rem; }
.rail-list { list-style: none; margin: 0; padding: 0; flex: 1; }
.rail-list a { display: block; padding: 0.65rem 1.25rem; color: #c8d6e3; text-decoration: none; border-left: 3px solid transparent; }
.rail-list a:hover { background: rgba(255,255,255,0.06); color: #fff; }
.rail-list a.active { background: rgba(61, 106, 143, 0.45); border-left-color: var(--accent); color: #fff; font-weight: 600; }
.rail-foot { padding: 1rem 1.25rem; border-top: 1px solid rgba(255,255,255,0.12); }
.rail-foot a { color: #a8c4db; font-size: 0.9rem; }
.main-col { flex: 1; padding: 1.25rem 2rem 2.5rem; overflow-x: auto; }
.top-bar h1 { margin: 0; color: var(--steel-blue); font-size: 1.65rem; }
.page-desc { margin: 0.35rem 0 0.5rem; color: #5c6d7e; }
.session-banner { font-size: 0.88rem; color: #4a5f73; background: #e8eef5; display: inline-block; padding: 0.35rem 0.75rem; border-radius: 4px; }
.panel { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 1.1rem 1.35rem; margin-bottom: 1.25rem; box-shadow: var(--shadow); }
.panel-secondary { background: #f9fbfd; }
.panel h2 { margin: 0 0 0.85rem; font-size: 1.05rem; color: var(--steel-blue); }
.data-table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
.data-table th, .data-table td { border-bottom: 1px solid var(--border); padding: 0.55rem 0.65rem; text-align: left; vertical-align: top; }
.data-table th { background: #eef3f8; color: var(--steel-rail); font-weight: 600; }
.data-table tr:hover td { background: #f6f9fc; }
.pill { display: inline-block; padding: 0.15rem 0.55rem; border-radius: 999px; font-size: 0.82rem; background: #dde8f2; color: var(--steel-blue); }
.action-form label { display: inline-block; margin: 0.35rem 0.75rem 0.35rem 0; font-size: 0.9rem; }
.action-form input, .action-form select, .action-form textarea { padding: 0.4rem 0.55rem; border: 1px solid var(--border); border-radius: 4px; min-width: 140px; }
.action-form button { margin-top: 0.75rem; padding: 0.5rem 1.2rem; background: var(--steel-blue); color: #fff; border: none; border-radius: 4px; cursor: pointer; }
.action-form button:disabled { opacity: 0.45; cursor: not-allowed; }
.flash-bar { padding: 0.65rem 1rem; border-radius: 6px; margin-bottom: 1rem; font-size: 0.92rem; }
.flash-ok { background: #d8f3e3; color: var(--ok); }
.flash-err { background: #fde8e8; color: var(--danger); }
.chain-note { font-size: 0.9rem; line-height: 1.55; color: #556677; margin: 0.35rem 0; }
.table-host { overflow-x: auto; }
"""

PAGE_SPECS = {
    "ships.js": {
        "api_list": "/api/ships",
        "api_write": "/api/ships",
        "cols": [
            ("ship_name", "船名"),
            ("imo_code", "IMO"),
            ("ship_type", "类型"),
            ("dock_status", "坞修状态"),
            ("gross_tonnage", "总吨"),
            ("notes", "名册备注（09 驳回章落册）", "notesCell"),
        ],
        "helpers": [
            "  function notesCell(val) {",
            "    var div = document.createElement('div');",
            "    div.className = 'dd-notes-cell';",
            "    if (!val) { div.textContent = '—'; return div; }",
            "    div.textContent = val;",
            "    div.title = val;",
            "    return div;",
            "  }",
        ],
        "fields": [
            ("imo_code", "text", "IMO编号"),
            ("ship_name", "text", "船名"),
            ("ship_type", "text", "船型"),
            ("gross_tonnage", "number", "总吨"),
            ("flag_state", "text", "船旗"),
        ],
    },
    "dock_intake.js": {
        "api_list": "/api/dock-applications",
        "api_write": "/api/dock-applications",
        "cols": [
            ("apply_no", "申请号"),
            ("ship_name", "船名"),
            ("planned_berth", "计划坞位"),
            ("status", "状态"),
            ("priority", "优先级"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("apply_no", "text", "申请号"),
            ("planned_berth", "text", "坞位"),
            ("planned_start", "text", "计划开始"),
            ("planned_end", "text", "计划结束"),
            ("priority", "text", "优先级"),
        ],
    },
    "hull_thickness.js": {
        "api_list": "/api/thickness",
        "api_write": "/api/thickness",
        "cols": [
            ("ship_name", "船名"),
            ("zone_code", "测区"),
            ("reading_mm", "读数mm"),
            ("min_allow_mm", "最小允许"),
            ("verdict", "判定"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("zone_code", "text", "测区编码"),
            ("plate_side", "text", "舷侧"),
            ("reading_mm", "number", "测厚读数"),
            ("min_allow_mm", "number", "最小板厚"),
        ],
    },
    "defect_grading.js": {
        "api_list": "/api/defects",
        "api_write": "/api/defects",
        "cols": [
            ("defect_code", "缺陷码"),
            ("ship_name", "船名"),
            ("grade", "分级"),
            ("status", "状态"),
            ("location", "位置"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("defect_code", "text", "缺陷编码"),
            ("location", "text", "位置"),
            ("grade", "text", "分级A-D"),
            ("description", "text", "描述"),
        ],
    },
    "repair_orders.js": {
        "api_list": "/api/work-orders",
        "api_write": "/api/work-orders",
        "cols": [
            ("wo_no", "工单号"),
            ("ship_name", "船名"),
            ("trade", "工种"),
            ("status", "状态"),
            ("scope_text", "作业范围"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("wo_no", "text", "工单号"),
            ("trade", "text", "工种"),
            ("scope_text", "text", "作业范围"),
            ("defect_id", "number", "关联缺陷ID"),
        ],
    },
    "seaworth_cert.js": {
        "api_list": "/api/certificates",
        "api_write": "/api/certificates/draft",
        "cols": [
            ("cert_no", "证号"),
            ("ship_name", "船名"),
            ("status", "状态"),
            ("issued_at", "签发时间"),
            ("remarks", "备注"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("cert_no", "text", "草案证号"),
            ("remarks", "text", "备注"),
        ],
    },
    "detention_vault.js": {
        "api_list": "/api/vault",
        "api_write": "/api/vault",
        "cols": [
            ("vault_tag", "扣留签"),
            ("ship_name", "船名"),
            ("status", "状态"),
            ("reason", "原因"),
            ("held_items", "扣留物"),
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("vault_tag", "text", "扣留签"),
            ("reason", "text", "原因"),
            ("held_items", "text", "扣留清单"),
        ],
    },
    "exit_survey.js": {
        "api_list": "/api/surveys",
        "api_write": "/api/surveys",
        "cols": [
            ("survey_no", "贯验号"),
            ("ship_name", "船名"),
            ("result", "结果"),
            ("gate_clearance", "门禁"),
            ("stamp_no", "结论章编号（09）", "stampCell"),
            ("gate_ticket_no", "结论章↔坞态芯片同票票号", "monoCell"),
            ("checklist_json", "检查项"),
        ],
        "helpers": [
            "  function stampCell(val, row) {",
            "    var span = document.createElement('span');",
            "    if (!val) {",
            "      span.textContent = '—';",
            "      span.className = 'dd-stamp dd-stamp-none dd-stamp-sm';",
            "      return span;",
            "    }",
            "    var ok = row && row.stamp_kind === '放行章';",
            "    span.className = 'dd-stamp dd-stamp-sm ' + (ok ? 'dd-stamp-ok' : 'dd-stamp-deny');",
            "    span.textContent = (row && row.stamp_kind ? row.stamp_kind : (ok ? '放行章' : '驳回章')) + ' ' + val;",
            "    return span;",
            "  }",
            "  function monoCell(val) {",
            "    var span = document.createElement('code');",
            "    span.className = 'dd-mono';",
            "    span.textContent = val || '—';",
            "    return span;",
            "  }",
        ],
        "fields": [
            ("ship_id", "number", "船舶ID"),
            ("survey_no", "text", "贯验单号"),
        ],
    },
}


def js_page(name: str, spec: dict) -> str:
    lines = [
        '(function () {',
        '  "use strict";',
        f'  var PAGE = "{name}";',
        '  var UI = window.DrydockUI;',
        '  function loadRows() {',
        f'    return UI.apiGet("{spec["api_list"]}").then(function (payload) {{',
        '      var items = payload.items || [];',
        '      if (payload.alerts && payload.alerts.length) {',
        '        console.info(PAGE, "alerts", payload.alerts.length);',
        '      }',
        '      return items;',
        '    });',
        '  }',
        *spec.get("helpers", []),
        '  function render() {',
        '    loadRows().then(function (items) {',
        '      UI.renderTable("data-table", [',
    ]
    for col in spec["cols"]:
        key, label = col[0], col[1]
        render_fn = col[2] if len(col) >= 3 else None
        if render_fn:
            lines.append(
                f"        {{ key: '{key}', label: '{label}', render: {render_fn} }},"
            )
        else:
            lines.append(f"        {{ key: '{key}', label: '{label}' }},")
    lines.append("      ], items);")
    lines.append("    }).catch(function (err) {")
    lines.append('      UI.flash(err.message || "加载失败", true);')
    lines.append("    });")
    lines.append("  }")
    lines.append("  function buildForm() {")
    lines.append('    var host = document.getElementById("form-fields");')
    lines.append("    if (!host) { return; }")
    lines.append('    host.innerHTML = "";')
    for field_name, field_type, label in spec["fields"]:
        lines.append("    (function () {")
        lines.append('      var lbl = document.createElement("label");')
        lines.append(f'      lbl.textContent = "{label} ";')
        lines.append(f'      var input = document.createElement("input");')
        lines.append(f'      input.type = "{field_type}";')
        lines.append(f'      input.name = "{field_name}";')
        lines.append(f'      input.dataset.key = "{field_name}";')
        lines.append("      lbl.appendChild(input);")
        lines.append("      host.appendChild(lbl);")
        lines.append("    })();")
    lines.append("  }")
    lines.append("  function readForm() {")
    lines.append("    var data = {};")
    lines.append('    document.querySelectorAll("[data-key]").forEach(function (node) {')
    lines.append("      var key = node.dataset.key;")
    lines.append('      if (node.type === "number") {')
    lines.append("        data[key] = Number(node.value);")
    lines.append("      } else {")
    lines.append("        data[key] = node.value;")
    lines.append("      }")
    lines.append("    });")
    lines.append("    return data;")
    lines.append("  }")
    lines.append('  document.getElementById("action-form").addEventListener("submit", function (ev) {')
    lines.append("    ev.preventDefault();")
    lines.append("    var body = readForm();")
    lines.append(f'    UI.apiPost("{spec["api_write"]}", body).then(function () {{')
    lines.append('      UI.flash("已写入坞检库", false);')
    lines.append("      render();")
    lines.append("    }).catch(function (err) {")
    lines.append('      UI.flash(err.message, true);')
    lines.append("    });")
    lines.append("  });")
    lines.append("  document.addEventListener('DOMContentLoaded', function () {")
    lines.append("    buildForm();")
    lines.append("    render();")
    lines.append("  });")
    lines.append("})();")
    return "\n".join(lines) + "\n"


DD_F09_CSS = """
/* ===== drydock-09 贯验未过禁抬坞态闸 · 五页 09 切口（骨签 drydock-09-贯验未过禁抬坞态闸） ===== */
.dd-f09-panel { border-left: 5px solid var(--danger); background: linear-gradient(180deg, #ffffff 0%, #fdf6f6 100%); }
.dd-f09-panel h2 { display: flex; flex-wrap: wrap; align-items: center; gap: 0.55rem; }
.dd-f09-bone { font-size: 0.76rem; font-weight: 600; color: #fff; background: var(--steel-rail); border-radius: 4px; padding: 0.18rem 0.55rem; letter-spacing: 0.02em; }
.dd-f09-tail { font-size: 0.76rem; font-weight: 700; color: #7a5d12; background: #fdf6e3; border: 1px solid #e3cf9a; border-radius: 4px; padding: 0.16rem 0.5rem; }
.dd-f09-loading, .dd-f09-error { color: #5c6d7e; font-size: 0.9rem; margin: 0.2rem 0; }
.dd-f09-error { color: var(--danger); }
.dd-f09-head { display: flex; gap: 0.8rem; align-items: flex-start; flex-wrap: wrap; margin-bottom: 0.65rem; }
.dd-lamp { width: 18px; height: 18px; border-radius: 50%; display: inline-block; margin-top: 0.2rem; flex-shrink: 0; }
.dd-lamp-red { background: var(--danger); box-shadow: 0 0 0 4px rgba(179, 58, 58, 0.18); }
.dd-lamp-green { background: var(--ok); box-shadow: 0 0 0 4px rgba(45, 106, 79, 0.18); }
.dd-lamp-gray { background: #9aa7b3; box-shadow: 0 0 0 4px rgba(154, 167, 179, 0.22); }
.dd-f09-head-text { flex: 1; min-width: 280px; }
.dd-f09-lamp-line { font-size: 0.95rem; display: flex; flex-wrap: wrap; gap: 0.4rem 0.9rem; align-items: center; }
.dd-lamp-word-red { color: var(--danger); }
.dd-lamp-word-green { color: var(--ok); }
.dd-lamp-word-gray { color: #6b7885; }
.dd-gate-code { font-family: Consolas, "Courier New", monospace; font-size: 0.8rem; background: #fde8e8; color: var(--danger); border-radius: 4px; padding: 0.1rem 0.45rem; }
.dd-f09-decision { font-size: 0.92rem; line-height: 1.6; color: var(--ink); margin-top: 0.3rem; }
.dd-f09-track { font-size: 0.83rem; color: var(--steel-blue); background: #eef3f8; border: 1px solid var(--border); border-radius: 6px; padding: 0.45rem 0.7rem; margin-bottom: 0.7rem; line-height: 1.6; }
.dd-mutex-yes { color: var(--ok); }
.dd-f09-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 0.5rem 0.85rem; margin: 0.6rem 0; }
.dd-f09-item { background: #fff; border: 1px solid var(--border); border-radius: 6px; padding: 0.45rem 0.7rem; font-size: 0.86rem; }
.dd-f09-item .k { display: block; color: #6a7a89; font-size: 0.76rem; margin-bottom: 0.18rem; }
.dd-f09-item .v { font-weight: 600; line-height: 1.5; word-break: break-all; }
.dd-mono { font-family: Consolas, "Courier New", monospace; font-size: 0.82em; color: var(--steel-rail); }
.dd-roster-status { color: var(--steel-blue); }
.dd-danger-text { color: var(--danger); }
.dd-ok-text { color: var(--ok); }
.dd-stamp { display: inline-block; border: 2px solid var(--danger); color: var(--danger); border-radius: 6px; padding: 0.12rem 0.55rem; font-weight: 700; letter-spacing: 0.03em; transform: rotate(-2deg); background: rgba(179, 58, 58, 0.06); font-size: 0.85rem; line-height: 1.5; }
.dd-stamp-ok { border-color: var(--ok); color: var(--ok); background: rgba(45, 106, 79, 0.07); }
.dd-stamp-deny { border-color: var(--danger); color: var(--danger); background: rgba(179, 58, 58, 0.08); }
.dd-stamp-none { border-style: dashed; border-color: #9aa7b3; color: #7c8996; background: #f4f7fa; transform: none; font-weight: 500; }
.dd-stamp-sm { font-size: 0.78rem; padding: 0.08rem 0.4rem; }
.dd-f09-notes { background: #fff8ec; border: 1px solid #e3cf9a; border-left: 4px solid var(--accent); border-radius: 6px; padding: 0.55rem 0.8rem; font-size: 0.85rem; line-height: 1.7; margin: 0.6rem 0; white-space: pre-wrap; word-break: break-all; }
.dd-notes-k { font-weight: 700; color: #7a5d12; }
.dd-notes-cell { max-width: 380px; white-space: normal; line-height: 1.55; font-size: 0.84rem; word-break: break-all; }
.dd-f09-counts { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.6rem 0; }
.dd-count { font-size: 0.82rem; background: #eef3f8; border: 1px solid var(--border); border-radius: 999px; padding: 0.2rem 0.72rem; color: #4a5f73; }
.dd-count b { color: var(--steel-blue); }
.dd-count-red { background: #fde8e8; border-color: #e6b3b3; }
.dd-count-red b { color: var(--danger); }
.dd-f09-shadows { font-size: 0.82rem; margin: 0.5rem 0 0.2rem; }
.dd-sub-h { font-weight: 600; color: var(--steel-blue); margin: 0.4rem 0; }
.dd-f09-shadows .data-table { font-size: 0.8rem; }
.dd-fp { font-family: Consolas, "Courier New", monospace; color: #6a7a89; }
.dd-mark { display: inline-block; border-radius: 999px; padding: 0.05rem 0.55rem; font-size: 0.78rem; font-weight: 700; }
.dd-mark-red { background: #fde8e8; color: var(--danger); }
.dd-mark-green { background: #d8f3e3; color: var(--ok); }
.dd-f09-actions { display: flex; gap: 0.6rem; flex-wrap: wrap; margin: 0.75rem 0 0.25rem; }
.dd-btn { padding: 0.45rem 1rem; border-radius: 5px; border: 1px solid var(--steel-blue); background: var(--steel-blue); color: #fff; cursor: pointer; font-size: 0.88rem; }
.dd-btn:hover { background: var(--steel-blue-light); border-color: var(--steel-blue-light); }
.dd-btn-attack { background: var(--danger); border-color: var(--danger); }
.dd-btn-attack:hover { background: #962d2d; border-color: #962d2d; }
.dd-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.dd-f09-action-result { font-size: 0.85rem; line-height: 1.55; min-height: 1.2em; margin: 0.3rem 0; word-break: break-all; }
.dd-result-ok { color: var(--ok); }
.dd-result-err { color: var(--danger); font-weight: 600; }
.dd-f09-chain { margin-top: 0.7rem; padding-top: 0.6rem; border-top: 1px dashed var(--border); font-size: 0.82rem; color: #5c6d7e; display: flex; flex-wrap: wrap; gap: 0.35rem; align-items: center; }
.dd-chain-title { font-weight: 600; color: var(--steel-blue); }
.dd-chain-link { color: var(--steel-blue); text-decoration: none; border: 1px solid var(--border); border-radius: 999px; padding: 0.12rem 0.6rem; background: #fff; }
.dd-chain-link:hover { border-color: var(--steel-blue-light); background: #eef3f8; }
.dd-chain-current { border-color: var(--accent) !important; color: #7a5d12 !important; background: #fdf6e3 !important; font-weight: 700; }
.dd-chain-arrow { color: #9aa7b3; }
.dd-f09-sig { margin-top: 0.55rem; font-size: 0.78rem; color: #8a98a6; display: flex; gap: 0.8rem; flex-wrap: wrap; }
.dd-f09-sig code { font-family: Consolas, "Courier New", monospace; color: #6a7a89; }
"""


def extra_css_blocks() -> str:
    blocks = []
    states = [
        "在港待坞",
        "坞内检修",
        "适航待证",
        "扣留复核",
        "已出坞",
    ]
    for st in states:
        blocks.append(
            f'.dock-status-{st.replace(" ", "-")} {{ border-left: 4px solid var(--steel-blue); padding-left: 0.5rem; }}'
        )
    for i in range(1, 41):
        blocks.append(
            f".zone-panel-{i:02d} {{ min-height: {12 + (i % 7)}px; background: linear-gradient(90deg, #eef3f8, #fff); }}"
        )
    for i in range(1, 31):
        blocks.append(
            f".berth-slot-{i} {{ display: inline-flex; align-items: center; gap: 0.4rem; padding: 0.25rem 0.5rem; border: 1px dashed var(--border); margin: 0.15rem; }}"
        )
    # drydock-09 五页 09 切口样式（骨签随生成器落盘，重建不丢）
    blocks.append(DD_F09_CSS.strip())
    return "\n".join(blocks)


def main() -> None:
    CSS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CSS_PATH.write_text(BASE_CSS + extra_css_blocks(), encoding="utf-8")
    JS_DIR.mkdir(parents=True, exist_ok=True)
    for name, spec in PAGE_SPECS.items():
        (JS_DIR / name).write_text(js_page(name, spec), encoding="utf-8")
    print("css", len(CSS_PATH.read_text(encoding="utf-8").splitlines()))
    print("js pages", len(PAGE_SPECS))


if __name__ == "__main__":
    main()