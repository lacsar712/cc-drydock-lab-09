(function () {
  "use strict";

  // drydock-09 骨签（主链路钉）：drydock-09-贯验未过禁抬坞态闸
  // 尾签：drydock-09
  var DD_F09_BONE_TAG = "drydock-09-贯验未过禁抬坞态闸";
  var DD_F09_TAIL_SIGN = "drydock-09";
  var DD_F09_PAGES = [
    { href: "/exit-survey", label: "1 出坞贯验" },
    { href: "/ships", label: "2 船名册" },
    { href: "/seaworth-cert", label: "3 适航放行证" },
    { href: "/detention-vault", label: "4 扣留匣" },
    { href: "/dock-intake", label: "5 进坞申请" },
  ];

  var NAV = [
    { href: "/ships", label: "船名册" },
    { href: "/dock-intake", label: "进坞申请" },
    { href: "/hull-thickness", label: "船体测厚" },
    { href: "/defect-grading", label: "缺陷分级" },
    { href: "/repair-orders", label: "修复工单" },
    { href: "/seaworth-cert", label: "适航放行证" },
    { href: "/detention-vault", label: "扣留匣" },
    { href: "/exit-survey", label: "出坞贯验" },
  ];

  function currentPath() {
    return window.location.pathname.replace(/\/$/, "") || "/ships";
  }

  function buildRail(activeHref) {
    var ul = document.createElement("ul");
    ul.className = "rail-list";
    NAV.forEach(function (item) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = item.href;
      a.textContent = item.label;
      if (item.href === activeHref) {
        a.classList.add("active");
      }
      li.appendChild(a);
      ul.appendChild(li);
    });
    var aside = document.getElementById("rail-nav");
    if (aside) {
      aside.innerHTML = "";
      var brand = document.createElement("div");
      brand.className = "rail-brand";
      brand.innerHTML = "<span>坞检台</span><small>steel-blue rail</small>";
      aside.appendChild(brand);
      aside.appendChild(ul);
      var foot = document.createElement("div");
      foot.className = "rail-foot";
      foot.innerHTML = '<a href="/logout">退出登录</a>';
      aside.appendChild(foot);
    }
  }

  function apiGet(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (res) {
      if (!res.ok) {
        throw new Error("请求失败 " + res.status);
      }
      return res.json();
    });
  }

  function apiPost(url, body) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) {
          var msg = (data && data.error) || "写入被拒绝";
          throw new Error(msg);
        }
        return data;
      });
    });
  }

  function statusPill(text) {
    var span = document.createElement("span");
    span.className = "pill";
    span.textContent = text || "";
    return span;
  }

  function renderTable(targetId, columns, rows) {
    var host = document.getElementById(targetId);
    if (!host) {
      return;
    }
    var table = document.createElement("table");
    table.className = "data-table";
    var thead = document.createElement("thead");
    var hr = document.createElement("tr");
    columns.forEach(function (col) {
      var th = document.createElement("th");
      th.textContent = col.label;
      hr.appendChild(th);
    });
    thead.appendChild(hr);
    table.appendChild(thead);
    var tbody = document.createElement("tbody");
    rows.forEach(function (row) {
      var tr = document.createElement("tr");
      columns.forEach(function (col) {
        var td = document.createElement("td");
        var val = row[col.key];
        if (col.render) {
          td.appendChild(col.render(val, row));
        } else {
          td.textContent = val == null ? "" : String(val);
        }
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    host.innerHTML = "";
    host.appendChild(table);
  }

  function flash(msg, isErr) {
    var bar = document.getElementById("flash-bar");
    if (!bar) {
      return;
    }
    bar.textContent = msg;
    bar.className = "flash-bar " + (isErr ? "flash-err" : "flash-ok");
    bar.classList.remove("hidden");
    window.setTimeout(function () {
      bar.classList.add("hidden");
    }, 4200);
  }

  function loadSessionBanner() {
    fetch("/session-info", { credentials: "same-origin" })
      .then(function (res) {
        return res.text();
      })
      .then(function (text) {
        var el = document.getElementById("session-banner");
        if (el) {
          el.textContent = text;
        }
      })
      .catch(function () {});
  }

  function bindWriteGuard() {
    var banner = document.getElementById("session-banner");
    if (banner && banner.textContent.indexOf("观察只读") >= 0) {
      document.querySelectorAll("[data-write-only]").forEach(function (node) {
        node.setAttribute("disabled", "disabled");
        node.title = "观察账号只读";
      });
    }
  }

  // -------------------------------------------------------------------------
  // drydock-09 五页 09 切口：贯验未过禁抬坞态闸
  // 读模型：GET /api/dd-f09/cut?ship_name=海岚号
  // -------------------------------------------------------------------------

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isReadOnlySession() {
    var banner = document.getElementById("session-banner");
    return !!banner && banner.textContent.indexOf("观察只读") >= 0;
  }

  function applyDdReadOnly(host) {
    if (!isReadOnlySession()) {
      return;
    }
    host.querySelectorAll("button[data-dd-action]").forEach(function (btn) {
      btn.disabled = true;
      btn.title = "观察账号只读，写操作已禁用";
    });
  }

  function ddLampClass(lamp) {
    if (lamp === "绿") {
      return "dd-lamp dd-lamp-green";
    }
    if (lamp === "红") {
      return "dd-lamp dd-lamp-red";
    }
    return "dd-lamp dd-lamp-gray";
  }

  function ddLampWord(lamp) {
    if (lamp === "绿") {
      return '<b class="dd-lamp-word dd-lamp-word-green">绿 · 贯验通过，已过可抬</b>';
    }
    if (lamp === "红") {
      return '<b class="dd-lamp-word dd-lamp-word-red">红 · 贯验未过，禁抬适航形态</b>';
    }
    return '<b class="dd-lamp-word dd-lamp-word-gray">灰 · 待贯验 / 无闸键，fail-closed</b>';
  }

  function ddStampHtml(stampNo, stampKind) {
    if (!stampNo) {
      return '<span class="dd-stamp dd-stamp-none">未盖章</span>';
    }
    var ok = stampKind === "放行章";
    return '<span class="dd-stamp ' + (ok ? "dd-stamp-ok" : "dd-stamp-deny") + '">' +
      escapeHtml(stampKind || (ok ? "放行章" : "驳回章")) +
      " " + escapeHtml(stampNo) + "</span>";
  }

  function ddItem(k, vHtml) {
    return '<div class="dd-f09-item"><span class="k">' + escapeHtml(k) +
      '</span><span class="v">' + vHtml + "</span></div>";
  }

  function ddShadowsHtml(shadows) {
    if (!shadows || !shadows.length) {
      return '<div class="dd-f09-shadows"><div class="dd-sub-h">未过旁影：暂无（强抬被闸时在此留恒红影）</div></div>';
    }
    var rows = shadows.slice(0, 6).map(function (s) {
      var markClass = s.mark === "绿" ? "dd-mark-green" : "dd-mark-red";
      return "<tr>" +
        "<td>" + escapeHtml(s.id) + "</td>" +
        "<td>" + escapeHtml(s.conclusion || "—") + "</td>" +
        "<td>" + escapeHtml(s.attempted_status || "") + "</td>" +
        "<td>" + escapeHtml(s.stamp_no || "—") + "</td>" +
        '<td><span class="dd-mark ' + markClass + '">' + escapeHtml(s.mark || "红") + "</span></td>" +
        '<td class="dd-fp">' + escapeHtml((s.fingerprint || "").slice(0, 12)) + "</td>" +
        "</tr>";
    }).join("");
    return '<div class="dd-f09-shadows"><div class="dd-sub-h">未过旁影（最近 ' +
      shadows.length + ' 条，恒红审计轨 · 旁路与快照互斥，绝不进已过可抬集合）</div>' +
      '<div class="table-host"><table class="data-table"><thead><tr>' +
      "<th>影ID</th><th>闸判时结论</th><th>尝试坞态</th><th>章号</th><th>标记</th><th>指纹前12</th>" +
      "</tr></thead><tbody>" + rows + "</tbody></table></div></div>";
  }

  function ddChainHtml() {
    var path = currentPath();
    var links = DD_F09_PAGES.map(function (p) {
      var cls = "dd-chain-link" + (p.href === path ? " dd-chain-current" : "");
      return '<a class="' + cls + '" href="' + p.href + '">' + escapeHtml(p.label) + "</a>";
    }).join('<span class="dd-chain-arrow">→</span>');
    return '<div class="dd-f09-chain"><span class="dd-chain-title">收工五页 09 切口核验顺序：</span>' +
      links + "</div>";
  }

  function buildDdCutHtml(cut) {
    var ship = cut.ship || {};
    var survey = cut.survey || {};
    var snap = cut.snapshot || null;
    var gate = cut.gate || {};
    var notes = ship.notes || "（名册备注暂无 09 落册行）";
    var setIds = (cut.passed_raise_set_ids || []).join(", ") || "（空）";

    var html = "";
    html += '<div class="dd-f09-head">' +
      '<span class="' + ddLampClass(gate.lamp) + '" title="贯验结论灯"></span>' +
      '<div class="dd-f09-head-text">' +
      '<div class="dd-f09-lamp-line">贯验结论灯：' + ddLampWord(gate.lamp) +
      '<span class="dd-gate-code">坞态闸码：' + escapeHtml(gate.code || "PASS_RAISE_SET") + "</span></div>" +
      '<div class="dd-f09-decision">' + escapeHtml(gate.decision || "") + "</div>" +
      "</div></div>";

    html += '<div class="dd-f09-track">择定工程形态：<b>' + escapeHtml(cut.track_form || "") +
      "</b>　|　旁路与快照互斥：<b class=\"dd-mutex-yes\">是</b>" +
      "（活跃读轨 <code>" + escapeHtml(cut.track || "snapshot") + "</code>，名册坞态只挂「已过可抬集合」）</div>";

    html += '<div class="dd-f09-grid">';
    html += ddItem("船舶 / IMO", escapeHtml(ship.ship_name || "") + "（" + escapeHtml(ship.imo_code || "") + "）");
    html += ddItem("名册当前坞态", '<span class="dd-roster-status">' + escapeHtml(ship.dock_status || "") + "</span>");
    html += ddItem("最新贯验单", escapeHtml(survey.survey_no || "—") + "｜结论 " +
      escapeHtml(survey.result || "—") + " / " + escapeHtml(survey.gate_clearance || "—"));
    html += ddItem("结论章（结论章与坞态芯片同票）", ddStampHtml(snap ? snap.stamp_no : null, snap ? snap.stamp_kind : null));
    html += ddItem("同票票号 ticket_no", '<code class="dd-mono">' + escapeHtml(snap ? snap.ticket_no : "—") + "</code>");
    html += ddItem("坞检快照闸键 gate_key（拒回刷）", '<code class="dd-mono">' + escapeHtml(snap ? snap.gate_key : "—") + "</code>");
    html += ddItem("闸判定 eligible_to_raise_seaworthy", gate.eligible_to_raise_seaworthy
      ? '<b class="dd-ok-text">true（在已过可抬集合）</b>'
      : '<b class="dd-danger-text">false（fail-closed 禁抬）</b>');
    html += ddItem("已过可抬集合 ship_id", '<code class="dd-mono">' + escapeHtml(setIds) + "</code>");
    html += "</div>";

    html += '<div class="dd-f09-notes"><span class="dd-notes-k">名册备注 ships.notes（驳回章编号必须写入）：</span>' +
      escapeHtml(notes) + "</div>";

    html += '<div class="dd-f09-counts">' +
      '<span class="dd-count dd-count-red">未过旁影 <b>' + (cut.shadows || []).length + "</b> 条</span>" +
      '<span class="dd-count">坞态芯片 <b>' + (cut.chips || []).length + "</b> 枚</span>" +
      '<span class="dd-count">适航放行证 <b>' + (cut.certificates || []).length + "</b> 张</span>" +
      '<span class="dd-count">扣留匣 <b>' + (cut.vault || []).length + "</b> 项</span>" +
      '<span class="dd-count">进坞申请 <b>' + (cut.applications || []).length + "</b> 单</span>" +
      "</div>";

    html += ddShadowsHtml(cut.shadows);

    html += '<div class="dd-f09-actions" data-write-only>' +
      '<button type="button" class="dd-btn dd-btn-recon" data-dd-action="reconcile" data-write-only>执行影子对账-09（同事务双写联查）</button>' +
      '<button type="button" class="dd-btn dd-btn-attack" data-dd-action="attack" data-write-only>模拟强抬「适航」（应被闸拒 409）</button>' +
      "</div>";
    html += '<div class="dd-f09-action-result" role="status" aria-live="polite"></div>';

    html += ddChainHtml();

    html += '<div class="dd-f09-sig"><span>骨签：<code>' + escapeHtml(cut.bone_tag || DD_F09_BONE_TAG) + "</code></span>" +
      '<span>尾签：<code>' + escapeHtml(cut.tail_sign || DD_F09_TAIL_SIGN) + "</code></span>" +
      "<span>并发脚本：race_dd_survey_state_09 ／ 对账脚本：shadow_reconcile_09</span></div>";

    return html;
  }

  function bindDdCutActions(host, cut) {
    var result = host.querySelector(".dd-f09-action-result");
    function say(msg, ok) {
      if (!result) {
        return;
      }
      result.textContent = msg;
      result.className = "dd-f09-action-result " + (ok ? "dd-result-ok" : "dd-result-err");
    }

    var reconBtn = host.querySelector('[data-dd-action="reconcile"]');
    if (reconBtn) {
      reconBtn.addEventListener("click", function () {
        reconBtn.disabled = true;
        say("影子对账-09 执行中：同事务联查贯验单/快照/红影/芯片并落对账记录…", true);
        apiPost("/api/dd-f09/reconcile", { ship_id: cut.ship.id })
          .then(function (data) {
            var r = (data && data.report) || {};
            var checks = r.checks || {};
            var checkText = Object.keys(checks).map(function (k) {
              return k + "=" + checks[k];
            }).join("，");
            var msg = "影子对账-09 " + (r.recon_no || "") + "：consistent=" + r.consistent +
              "（" + checkText + "）；all_shadows_red=" + r.all_shadows_red +
              "；track=" + r.track + "；骨签 " + (r.bone_tag || DD_F09_BONE_TAG);
            renderDdF09Cut(host, cut.ship.ship_name, { ok: !!r.consistent, msg: msg });
          })
          .catch(function (err) {
            say("影子对账被拒或失败：" + (err.message || err), false);
            reconBtn.disabled = false;
          });
      });
    }

    var attackBtn = host.querySelector('[data-dd-action="attack"]');
    if (attackBtn) {
      attackBtn.addEventListener("click", function () {
        attackBtn.disabled = true;
        say("正在 POST /api/ships/" + cut.ship.id + "/status {dock_status: \"适航\"} …", true);
        fetch("/api/ships/" + cut.ship.id + "/status", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ dock_status: "适航" }),
        })
          .then(function (res) {
            return res.json().then(function (body) {
              return { status: res.status, body: body };
            });
          })
          .then(function (out) {
            var body = out.body || {};
            if (out.status === 409 && body.code === "DD_F09_GATE_BLOCKED") {
              var msg = "闸拒成立 HTTP 409 " + body.code +
                "｜驳回章编号 " + (body.stamp_no || "—") +
                "｜同票票号 " + (body.ticket_no || "—") +
                "｜红影已留档；" + (body.error || "");
              renderDdF09Cut(host, cut.ship.ship_name, { ok: true, msg: msg });
            } else {
              renderDdF09Cut(host, cut.ship.ship_name, {
                ok: false,
                msg: "红线告警：强抬未被闸拒！HTTP " + out.status + " " +
                  JSON.stringify(body).slice(0, 180),
              });
            }
          })
          .catch(function (err) {
            say("强抬请求异常：" + (err.message || err), false);
            attackBtn.disabled = false;
          });
      });
    }
  }

  function renderDdF09Cut(host, shipName, notice) {
    if (!host) {
      return;
    }
    var name = shipName || host.getAttribute("data-dd-f09-cut") || "海岚号";
    host.setAttribute("data-dd-f09-name", name);
    host.innerHTML = '<p class="dd-f09-loading">09 切口读取中…（' + escapeHtml(name) + "）</p>";
    apiGet("/api/dd-f09/cut?ship_name=" + encodeURIComponent(name))
      .then(function (cut) {
        if (!cut || !cut.found) {
          host.innerHTML = '<p class="dd-f09-error">09 切口未找到船舶：' + escapeHtml(name) + "</p>";
          return;
        }
        host.innerHTML = buildDdCutHtml(cut);
        if (notice) {
          var result = host.querySelector(".dd-f09-action-result");
          if (result) {
            result.textContent = notice.msg;
            result.className = "dd-f09-action-result " + (notice.ok ? "dd-result-ok" : "dd-result-err");
          }
        }
        bindDdCutActions(host, cut);
        applyDdReadOnly(host);
        // 会话横幅由 /session-info 异步填充，延迟再守一次只读
        window.setTimeout(function () { applyDdReadOnly(host); }, 450);
      })
      .catch(function (err) {
        host.innerHTML = '<p class="dd-f09-error">09 切口加载失败：' +
          escapeHtml(err.message || String(err)) + "</p>";
      });
  }

  function initDdF09Cuts() {
    var hosts = document.querySelectorAll("[data-dd-f09-cut]");
    Array.prototype.forEach.call(hosts, function (host) {
      renderDdF09Cut(host, host.getAttribute("data-dd-f09-cut"));
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    buildRail(currentPath());
    loadSessionBanner();
    window.setTimeout(bindWriteGuard, 300);
    initDdF09Cuts();
  });

  window.DrydockUI = {
    apiGet: apiGet,
    apiPost: apiPost,
    renderTable: renderTable,
    flash: flash,
    statusPill: statusPill,
    currentPath: currentPath,
    escapeHtml: escapeHtml,
    renderDdF09Cut: renderDdF09Cut,
    initDdF09Cuts: initDdF09Cuts,
    DD_F09_BONE_TAG: DD_F09_BONE_TAG,
    DD_F09_TAIL_SIGN: DD_F09_TAIL_SIGN,
  };
})();
