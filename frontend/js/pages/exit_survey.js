(function () {
  "use strict";
  var PAGE = "exit_survey.js";
  var UI = window.DrydockUI;
  function loadRows() {
    return UI.apiGet("/api/surveys").then(function (payload) {
      var items = payload.items || [];
      if (payload.alerts && payload.alerts.length) {
        console.info(PAGE, "alerts", payload.alerts.length);
      }
      return items;
    });
  }
  function stampCell(val, row) {
    var span = document.createElement('span');
    if (!val) {
      span.textContent = '—';
      span.className = 'dd-stamp dd-stamp-none dd-stamp-sm';
      return span;
    }
    var ok = row && row.stamp_kind === '放行章';
    span.className = 'dd-stamp dd-stamp-sm ' + (ok ? 'dd-stamp-ok' : 'dd-stamp-deny');
    span.textContent = (row && row.stamp_kind ? row.stamp_kind : (ok ? '放行章' : '驳回章')) + ' ' + val;
    return span;
  }
  function monoCell(val) {
    var span = document.createElement('code');
    span.className = 'dd-mono';
    span.textContent = val || '—';
    return span;
  }
  function render() {
    loadRows().then(function (items) {
      UI.renderTable("data-table", [
        { key: 'survey_no', label: '贯验号' },
        { key: 'ship_name', label: '船名' },
        { key: 'result', label: '结果' },
        { key: 'gate_clearance', label: '门禁' },
        { key: 'stamp_no', label: '结论章编号（09）', render: stampCell },
        { key: 'gate_ticket_no', label: '结论章↔坞态芯片同票票号', render: monoCell },
        { key: 'checklist_json', label: '检查项' },
      ], items);
    }).catch(function (err) {
      UI.flash(err.message || "加载失败", true);
    });
  }
  function buildForm() {
    var host = document.getElementById("form-fields");
    if (!host) { return; }
    host.innerHTML = "";
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "船舶ID ";
      var input = document.createElement("input");
      input.type = "number";
      input.name = "ship_id";
      input.dataset.key = "ship_id";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
    (function () {
      var lbl = document.createElement("label");
      lbl.textContent = "贯验单号 ";
      var input = document.createElement("input");
      input.type = "text";
      input.name = "survey_no";
      input.dataset.key = "survey_no";
      lbl.appendChild(input);
      host.appendChild(lbl);
    })();
  }
  function readForm() {
    var data = {};
    document.querySelectorAll("[data-key]").forEach(function (node) {
      var key = node.dataset.key;
      if (node.type === "number") {
        data[key] = Number(node.value);
      } else {
        data[key] = node.value;
      }
    });
    return data;
  }
  document.getElementById("action-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var body = readForm();
    UI.apiPost("/api/surveys", body).then(function () {
      UI.flash("已写入坞检库", false);
      render();
    }).catch(function (err) {
      UI.flash(err.message, true);
    });
  });
  document.addEventListener('DOMContentLoaded', function () {
    buildForm();
    render();
  });
})();
