/* StageCraft — Data-Driven SVG Charts & Benchmark Tables */
(function () {
  'use strict';

  var state = {
    lang: (document.documentElement.dataset.lang === 'zh' || document.documentElement.lang === 'zh') ? 'zh' : 'en',
    overlays: { worldscape: true, pyrua: false, wamAvg: true },
    moveMode: 'paired',
    t2Track: 'all',
    t2SortKey: null,
    t2SortDir: 'desc'
  };

  var UI = {
    en: {
      liftTitle: 'Four-Capability SR Lift over Base Model (GPT-6 Astra)',
      overlays: 'Baseline overlays:',
      wamAvg: 'WAM / VLA Avg',
      stagecraft: 'StageCraft (ours)',
      baseModel: 'GPT-6 Astra (base)',
      baselineLbl: 'Baseline',
      liftLbl: 'Lift',
      hoverTip: 'Hover any capability column to inspect exact values',
      macroLabel: 'Macro SR',
      moveTitle: 'Real-Robot Arm-Movement Command Efficiency',
      modePaired: 'Paired Shared Successes',
      modeOverall: 'Overall Summary (Solved / All)',
      solvedBar: 'Darker: Solved episodes (HexaShell: w/ skills)',
      allBar: 'Lighter: All episodes (HexaShell: no skills)',
      memBonus: 'Memory tasks (4 shared): 681 vs. 774 native steps (-12.0%)',
      t2Title: 'Table 2 · RoboDojo Benchmark Comparison',
      t2Legend: 'Bold = column best · Underline = column 2nd best · Click column header to sort',
      t2Reset: 'Paper order',
      trackAll: 'All (9)',
      trackAgent: 'Agent',
      trackPolicy: 'WAM / VLA',
      methodCol: 'Method',
      trackCol: 'Track',
      oursBadge: 'Ours',
      t3Title: 'Table 3 · Motion-Command Invocations per Episode',
      t3PairedHead: 'Paired on Shared Successes (StageCraft vs. Baseline)',
      t3OverallHead: 'Overall Episode Summary (Solved / All)'
    },
    zh: {
      liftTitle: '相对底座模型（GPT-6 Astra）的四能力成功率跃升',
      overlays: '基线参考叠加：',
      wamAvg: 'WAM / VLA 均值',
      stagecraft: 'StageCraft（本文）',
      baseModel: 'GPT-6 Astra（底座）',
      baselineLbl: '基线方法',
      liftLbl: '提升幅度',
      hoverTip: '悬停任意能力列查看详细数值',
      macroLabel: '宏平均 SR',
      moveTitle: '真实机械臂移动指令效率对比',
      modePaired: '共同成功配对对比',
      modeOverall: '总体汇总（成功 / 全部）',
      solvedBar: '深色：成功回合均值（HexaShell：带 skill）',
      allBar: '浅色：全部回合均值（HexaShell：无 skill）',
      memBonus: '共同完成的记忆任务（4 项）：原生步数 681 对 774（-12.0%）',
      t2Title: '表 2 · RoboDojo 公开基准与 StageCraft 横向对比',
      t2Legend: '粗体 = 列最优 · 下划线 = 列次优 · 点击表头可排序',
      t2Reset: '论文默认排序',
      trackAll: '全部 (9)',
      trackAgent: 'Agent 智能体',
      trackPolicy: 'WAM / VLA 策略',
      methodCol: '方法',
      trackCol: '范式',
      oursBadge: '本文',
      t3Title: '表 3 · 单回合真实环境运动指令调用对比',
      t3PairedHead: '共同成功实例配对对比（StageCraft 对基线）',
      t3OverallHead: '全部与成功回合总体汇总（成功 / 全部）'
    }
  };

  function t(val) {
    if (!val) return '';
    if (typeof val === 'string') return val;
    return val[state.lang] || val.en || val.zh || '';
  }
  function ui(k) { return (UI[state.lang] || UI.en)[k] || k; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function fmt(n) { return typeof n === 'number' ? n.toFixed(2).replace(/\.00$/, '.0') : String(n); }
  function fmt2(n) { return typeof n === 'number' ? n.toFixed(2) : String(n); }

  function injectChartStyles() {
    if (document.getElementById('sc-charts-style')) return;
    var css = [
      '.sc-panel-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px;}',
      '.sc-panel-title{margin:0;font-size:1.12rem;font-weight:760;letter-spacing:-.015em;color:var(--ink,#0f172a);}',
      '.sc-controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}',
      '.sc-chip-toggle{display:inline-flex;align-items:center;gap:6px;padding:5px 11px;border-radius:999px;border:1px solid var(--border-strong,#cbd5e1);background:var(--bg-surface,#fff);color:var(--ink-muted,#475569);font-size:.78rem;font-weight:620;cursor:pointer;transition:all .15s ease;}',
      '.sc-chip-toggle:hover{border-color:var(--ink-soft,#64748b);color:var(--ink,#0f172a);}',
      '.sc-chip-toggle.is-on{background:var(--bg-subtle,#f8fafc);border-color:var(--ink,#0f172a);color:var(--ink,#0f172a);box-shadow:var(--shadow-xs);}',
      '.sc-dot{width:9px;height:9px;border-radius:999px;display:inline-block;flex-shrink:0;}',
      '.sc-svg-wrap{position:relative;width:100%;overflow-x:auto;}',
      '.sc-svg{width:100%;height:auto;display:block;font-family:var(--font-sans,sans-serif);}',
      '.sc-tooltip{position:absolute;z-index:20;pointer-events:none;background:rgba(15,23,42,.95);color:#f8fafc;padding:10px 13px;border-radius:10px;font-size:.78rem;line-height:1.5;box-shadow:0 12px 28px rgba(15,23,42,.26);min-width:190px;max-width:260px;opacity:0;transform:translateY(4px);transition:opacity .12s ease,transform .12s ease;}',
      '.sc-tooltip.is-show{opacity:1;transform:translateY(0);}',
      '.sc-tip-title{font-weight:750;font-size:.82rem;margin-bottom:4px;color:#fff;border-bottom:1px solid rgba(255,255,255,.14);padding-bottom:4px;}',
      '.sc-tip-row{display:flex;justify-content:space-between;gap:12px;font-variant-numeric:tabular-nums;}',
      '.sc-legend{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-top:10px;padding-top:10px;border-top:1px solid var(--border,#e2e8f0);font-size:.78rem;color:var(--ink-soft,#64748b);}',
      '.sc-legend-items{display:flex;flex-wrap:wrap;align-items:center;gap:14px;}',
      '.sc-legend-item{display:inline-flex;align-items:center;gap:6px;color:var(--ink-muted,#475569);font-weight:580;}',
      '.sc-bonus-pill{display:inline-flex;align-items:center;gap:6px;padding:5px 12px;border-radius:999px;background:var(--emerald-soft,#f0fdfa);color:var(--emerald,#0f766e);border:1px solid rgba(15,118,110,.22);font-size:.78rem;font-weight:660;}',
      '.sc-bar-anim{transform-box:fill-box;transform-origin:left center;animation:scBarGrow .45s cubic-bezier(.22,1,.36,1) both;}',
      '@keyframes scBarGrow{from{transform:scaleX(.08);opacity:.5;}to{transform:scaleX(1);opacity:1;}}',
      '.sc-table-scroll{width:100%;overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--border,#e2e8f0);border-radius:var(--radius-md,12px);}',
      '.sc-table{width:100%;border-collapse:collapse;font-size:.86rem;font-variant-numeric:tabular-nums;background:var(--bg-surface,#fff);min-width:640px;}',
      '.sc-table th{background:var(--bg-subtle,#f8fafc);color:var(--ink-muted,#475569);font-weight:700;text-align:right;padding:11px 13px;border-bottom:1px solid var(--border,#e2e8f0);white-space:nowrap;}',
      '.sc-table th:first-child,.sc-table td:first-child{text-align:left;}.sc-table th.sc-col-track,.sc-table td.sc-col-track{text-align:left;}',
      '.sc-table th.is-sortable{cursor:pointer;user-select:none;transition:background .14s ease,color .14s ease;}',
      '.sc-table th.is-sortable:hover{background:var(--bg-muted,#f1f5f9);color:var(--ink,#0f172a);}',
      '.sc-table th.is-sorted{color:var(--primary,#1d4ed8);background:var(--primary-soft,#eff6ff);}',
      '.sc-table td{padding:10px 13px;border-bottom:1px solid var(--border,#e2e8f0);text-align:right;color:var(--ink,#0f172a);white-space:nowrap;}',
      '.sc-table tbody tr:last-child td{border-bottom:none;}',
      '.sc-table tbody tr:hover td{background:var(--bg-subtle,#f8fafc);}',
      '.sc-table tr.is-ours td{background:rgba(239,246,255,.78);font-weight:400;}',
      '.sc-table tr.is-ours td:first-child{font-weight:700;box-shadow:inset 3px 0 0 var(--primary,#1d4ed8);}',
      '.sc-table tr.is-flagged td,.sc-table tr.is-flagged td.sc-rank-1,.sc-table tr.is-flagged td.sc-rank-2{color:#94a3b8;background:#f8fafc;}',
      '.sc-table tr.is-flagged td:first-child{font-style:italic;}',
      '.sc-table tr.is-flagged .sc-track-pill{background:#f1f5f9;color:#94a3b8;}',
      '.sc-table tr.sc-group-row td{background:var(--bg-subtle,#f8fafc);color:var(--ink-soft,#64748b);font-size:.76rem;font-weight:750;text-transform:uppercase;letter-spacing:.04em;text-align:left;padding:8px 13px;}',
      '.sc-rank-1{font-weight:800;color:var(--ink,#0f172a);}',
      '.sc-rank-2{text-decoration:underline;text-underline-offset:3px;text-decoration-thickness:1.5px;font-weight:400;}',
      '.sc-ours-tag{display:inline-block;margin-left:7px;padding:1px 7px;border-radius:999px;background:var(--primary,#1d4ed8);color:#fff;font-size:.69rem;font-weight:700;vertical-align:middle;}',
      '.sc-track-pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:.73rem;font-weight:620;background:var(--bg-muted,#f1f5f9);color:var(--ink-muted,#475569);}',
      '.sc-reduce-pill{display:inline-block;margin-left:7px;padding:2px 7px;border-radius:999px;font-size:.72rem;font-weight:740;background:var(--emerald-soft,#f0fdfa);color:var(--emerald,#0f766e);}',
      '.sc-table-note{margin:10px 2px 0;font-size:.78rem;color:var(--ink-soft,#64748b);line-height:1.5;}'
    ].join('');
    var el = document.createElement('style');
    el.id = 'sc-charts-style';
    el.textContent = css;
    document.head.appendChild(el);
  }

  function renderCapabilityLift() {
    var root = document.getElementById('chart-capability-lift');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.table2 || !Array.isArray(d.table2.rows)) return;

    var rows = d.table2.rows;
    var byId = {};
    rows.forEach(function (r) { byId[r.id] = r; });
    var sc = byId.stagecraft;
    var base = byId['gpt6-astra'];
    var ws = byId['worldscape-r2si'];
    var pyr = byId['pyrua-lean'];
    var polRows = rows.filter(function (r) { return r.trackGroup === 'policy'; });
    if (!sc || !base) return;

    var avgPol = function (key) {
      if (!polRows.length) return 0;
      return polRows.reduce(function (s, r) { return s + (Number(r[key]) || 0); }, 0) / polRows.length;
    };

    var metrics = [
      { key: 'gen', label: { en: 'Generalization', zh: '泛化 (Gen.)' }, ratio: null },
      { key: 'prec', label: { en: 'Precision', zh: '精度 (Prec.)' }, ratio: '9.4×' },
      { key: 'longHor', label: { en: 'Long-Horizon', zh: '长程 (Long-Hor.)' }, ratio: '3.0×' },
      { key: 'mem', label: { en: 'Memory', zh: '记忆 (Mem.)' }, ratio: null },
      { key: 'macroSr', label: { en: 'Macro SR', zh: '宏平均 SR' }, ratio: '2.2×', isMacro: true }
    ];

    var W = 820, H = 318, padL = 52, padR = 26, padT = 44, padB = 50;
    var plotW = W - padL - padR, plotH = H - padT - padB;
    var maxVal = 80;
    var yOf = function (v) { return padT + plotH - (Math.min(maxVal, Math.max(0, v)) / maxVal) * plotH; };
    var colW = plotW / metrics.length;
    var xOf = function (i) { return padL + colW * (i + 0.5); };

    var gridSvg = [0, 20, 40, 60, 80].map(function (v) {
      var y = yOf(v);
      return '<line x1="' + padL + '" y1="' + y + '" x2="' + (W - padR) + '" y2="' + y + '" stroke="' + (v === 0 ? '#cbd5e1' : '#e2e8f0') + '" stroke-dasharray="' + (v === 0 ? '' : '4 4') + '"/>' +
        '<text x="' + (padL - 10) + '" y="' + (y + 4) + '" text-anchor="end" font-size="11" fill="#64748b">' + v + '%</text>';
    }).join('');

    var colsSvg = metrics.map(function (m, i) {
      var cx = xOf(i);
      var scV = Number(sc[m.key]) || 0;
      var baseV = Number(base[m.key]) || 0;
      var delta = scV - baseV;
      var ySc = yOf(scV), yBase = yOf(baseV);
      var stemTop = Math.min(ySc, yBase);
      var stemH = Math.max(4, Math.abs(yBase - ySc));
      var badgeTxt = '+' + (Math.round(delta * 100) / 100) + (m.ratio ? ' · ' + m.ratio : '');
      var badgeW = Math.max(60, badgeTxt.length * 6.8 + 16);
      var badgeY = 8;

      var ov = '';
      if (state.overlays.wamAvg) {
        var yWam = yOf(avgPol(m.key));
        ov += '<rect x="' + (cx + 18) + '" y="' + (yWam - 4.5) + '" width="9" height="9" rx="2" fill="#0f766e" stroke="#fff" stroke-width="1.5"/>';
      }
      if (state.overlays.worldscape && ws) {
        var yWs = yOf(Number(ws[m.key]) || 0);
        ov += '<polygon points="' + (cx + 35) + ',' + (yWs - 6) + ' ' + (cx + 41) + ',' + yWs + ' ' + (cx + 35) + ',' + (yWs + 6) + ' ' + (cx + 29) + ',' + yWs + '" fill="#d97706" stroke="#fff" stroke-width="1.5"/>';
      }
      if (state.overlays.pyrua && pyr) {
        var yPyr = yOf(Number(pyr[m.key]) || 0);
        ov += '<polygon points="' + (cx + 49) + ',' + (yPyr - 6) + ' ' + (cx + 55) + ',' + (yPyr + 5) + ' ' + (cx + 43) + ',' + (yPyr + 5) + '" fill="#7c3aed" stroke="#fff" stroke-width="1.5"/>';
      }

      var sep = m.isMacro ? '<line x1="' + (cx - colW * 0.5) + '" y1="' + padT + '" x2="' + (cx - colW * 0.5) + '" y2="' + (H - padB) + '" stroke="#cbd5e1" stroke-dasharray="3 3"/>' : '';

      return sep +
        '<g class="sc-lift-col" data-lift-idx="' + i + '" style="cursor:pointer;">' +
          '<rect x="' + (cx - colW * 0.46) + '" y="4" width="' + (colW * 0.92) + '" height="' + (H - padB + 4) + '" rx="10" fill="transparent" class="sc-lift-hit"/>' +
          '<rect x="' + (cx - 3.5) + '" y="' + stemTop + '" width="7" height="' + stemH + '" rx="3.5" fill="url(#scLiftGrad)"/>' +
          ov +
          '<circle cx="' + cx + '" cy="' + yBase + '" r="6.5" fill="#94a3b8" stroke="#fff" stroke-width="2"/>' +
          '<circle cx="' + cx + '" cy="' + ySc + '" r="8" fill="#1d4ed8" stroke="#fff" stroke-width="2.5"/>' +
          '<rect x="' + (cx - badgeW / 2) + '" y="' + badgeY + '" width="' + badgeW + '" height="22" rx="11" fill="#eff6ff" stroke="#bfdbfe"/>' +
          '<text x="' + cx + '" y="' + (badgeY + 14.5) + '" text-anchor="middle" font-size="10.5" font-weight="750" fill="#1d4ed8">' + esc(badgeTxt) + '</text>' +
          '<text x="' + (cx - 13) + '" y="' + (yBase + 4) + '" text-anchor="end" font-size="10.5" font-weight="600" fill="#64748b">' + fmt(baseV) + '</text>' +
          '<text x="' + (cx - 13) + '" y="' + (ySc + 4) + '" text-anchor="end" font-size="11" font-weight="750" fill="#1d4ed8">' + fmt(scV) + '</text>' +
          '<text x="' + cx + '" y="' + (H - 22) + '" text-anchor="middle" font-size="12" font-weight="' + (m.isMacro ? '800' : '680') + '" fill="#0f172a">' + esc(t(m.label)) + '</text>' +
        '</g>';
    }).join('');

    root.innerHTML =
      '<div class="sc-panel-head">' +
        '<h3 class="sc-panel-title">' + esc(ui('liftTitle')) + '</h3>' +
        '<div class="sc-controls">' +
          '<span style="font-size:.78rem;color:var(--ink-soft,#64748b);font-weight:600;">' + esc(ui('overlays')) + '</span>' +
          '<button type="button" class="sc-chip-toggle' + (state.overlays.worldscape ? ' is-on' : '') + '" data-ov="worldscape"><span class="sc-dot" style="background:#d97706"></span>WorldScape-R²SI</button>' +
          '<button type="button" class="sc-chip-toggle' + (state.overlays.pyrua ? ' is-on' : '') + '" data-ov="pyrua"><span class="sc-dot" style="background:#7c3aed"></span>PyRUA-Lean*</button>' +
          '<button type="button" class="sc-chip-toggle' + (state.overlays.wamAvg ? ' is-on' : '') + '" data-ov="wamAvg"><span class="sc-dot" style="background:#0f766e"></span>' + esc(ui('wamAvg')) + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="sc-svg-wrap" id="sc-lift-wrap">' +
        '<svg class="sc-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(ui('liftTitle')) + '">' +
          '<defs><linearGradient id="scLiftGrad" gradientUnits="userSpaceOnUse" x1="0" y1="' + (H - padB) + '" x2="0" y2="' + padT + '"><stop offset="0%" stop-color="#94a3b8" stop-opacity="0.55"/><stop offset="100%" stop-color="#1d4ed8" stop-opacity="0.95"/></linearGradient></defs>' +
          gridSvg + colsSvg +
        '</svg>' +
        '<div class="sc-tooltip" id="sc-lift-tip" aria-hidden="true"></div>' +
      '</div>' +
      '<div class="sc-legend">' +
        '<div class="sc-legend-items">' +
          '<span class="sc-legend-item"><span class="sc-dot" style="background:#1d4ed8"></span>' + esc(ui('stagecraft')) + '</span>' +
          '<span class="sc-legend-item"><span class="sc-dot" style="background:#94a3b8"></span>' + esc(ui('baseModel')) + '</span>' +
        '</div>' +
        '<span>' + esc(ui('hoverTip')) + '</span>' +
      '</div>';

    root.querySelectorAll('[data-ov]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var k = btn.getAttribute('data-ov');
        state.overlays[k] = !state.overlays[k];
        renderCapabilityLift();
      });
    });

    var wrap = root.querySelector('#sc-lift-wrap');
    var tip = root.querySelector('#sc-lift-tip');
    if (wrap && tip) {
      root.querySelectorAll('[data-lift-idx]').forEach(function (g) {
        var idx = Number(g.getAttribute('data-lift-idx'));
        var m = metrics[idx];
        var show = function (ev) {
          var scV = Number(sc[m.key]) || 0, baseV = Number(base[m.key]) || 0, diff = scV - baseV;
          var html = '<div class="sc-tip-title">' + esc(t(m.label)) + '</div>' +
            '<div class="sc-tip-row"><span>StageCraft</span><strong style="color:#93c5fd">' + fmt2(scV) + '%</strong></div>' +
            '<div class="sc-tip-row"><span>GPT-6 Astra</span><span>' + fmt2(baseV) + '%</span></div>' +
            '<div class="sc-tip-row"><span>' + esc(ui('liftLbl')) + '</span><strong style="color:#6ee7b7">+' + fmt2(diff) + ' pts' + (m.ratio ? ' (' + m.ratio + ')' : '') + '</strong></div>';
          if (state.overlays.wamAvg) html += '<div class="sc-tip-row"><span>' + esc(ui('wamAvg')) + '</span><span>' + fmt2(avgPol(m.key)) + '%</span></div>';
          if (state.overlays.worldscape && ws) html += '<div class="sc-tip-row"><span>WorldScape-R²SI</span><span>' + fmt2(Number(ws[m.key]) || 0) + '%</span></div>';
          if (state.overlays.pyrua && pyr) html += '<div class="sc-tip-row"><span>PyRUA-Lean*</span><span>' + fmt2(Number(pyr[m.key]) || 0) + '%</span></div>';
          tip.innerHTML = html;
          var rect = wrap.getBoundingClientRect();
          var left = (ev.clientX - rect.left) + 14;
          if (left + 220 > rect.width) left = Math.max(8, (ev.clientX - rect.left) - 220);
          var top = Math.max(8, (ev.clientY - rect.top) - 24);
          tip.style.left = left + 'px';
          tip.style.top = top + 'px';
          tip.classList.add('is-show');
        };
        g.addEventListener('mouseenter', show);
        g.addEventListener('mousemove', show);
        g.addEventListener('mouseleave', function () { tip.classList.remove('is-show'); });
      });
    }
  }

  function roundedRightRect(x, y, w, h, r) {
    var cw = Math.max(0, w);
    var cr = Math.min(r, cw / 2, h / 2);
    return 'M' + x + ' ' + y +
      ' H' + (x + cw - cr) +
      ' Q' + (x + cw) + ' ' + y + ' ' + (x + cw) + ' ' + (y + cr) +
      ' V' + (y + h - cr) +
      ' Q' + (x + cw) + ' ' + (y + h) + ' ' + (x + cw - cr) + ' ' + (y + h) +
      ' H' + x + ' Z';
  }

  function renderMoveEfficiency() {
    var root = document.getElementById('chart-move-efficiency');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.table3) return;

    var isPaired = state.moveMode === 'paired';
    var W = 820, padL = 195, padR = 130, padT = 18, padB = 34;
    var plotW = W - padL - padR;
    var svgHtml = '';

    if (isPaired) {
      var items = d.table3.paired || [];
      var maxV = 180;
      var rowH = 74;
      var H = padT + items.length * rowH + padB;
      var xScale = function (v) { return Math.max(0, (v / maxV) * plotW); };

      var grid = [40, 80, 120, 160].map(function (v) {
        var x = padL + xScale(v);
        return '<line x1="' + x + '" y1="' + padT + '" x2="' + x + '" y2="' + (H - padB) + '" stroke="#e2e8f0" stroke-dasharray="4 4"/>' +
          '<text x="' + x + '" y="' + (H - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">' + v + '</text>';
      }).join('');
      var zeroAxis = '<line data-zero-axis x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (H - padB) + '" stroke="#94a3b8" stroke-width="1.4"/>' +
        '<text x="' + padL + '" y="' + (H - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">0</text>';

      var bars = items.map(function (it, i) {
        var y0 = padT + i * rowH + 10;
        var wSc = xScale(it.scMove), wBase = xScale(it.baseMove);
        var pillX = padL + Math.max(wSc, wBase) + 46;
        var safePillX = Math.min(W - 76, pillX);
        return (
          '<g>' +
            '<text x="' + (padL - 12) + '" y="' + (y0 + 14) + '" text-anchor="end" font-size="12.5" font-weight="720" fill="#0f172a">' + esc(t(it.baselineName)) + '</text>' +
            '<text x="' + (padL - 12) + '" y="' + (y0 + 31) + '" text-anchor="end" font-size="10.5" fill="#64748b">' + esc(t(it.scope)) + '</text>' +
            '<path class="sc-bar-anim" data-bar-x="' + padL + '" d="' + roundedRightRect(padL, y0, wSc, 18, 5) + '" fill="#1d4ed8"/>' +
            '<text x="' + (padL + wSc + 7) + '" y="' + (y0 + 13) + '" font-size="11.5" font-weight="760" fill="#1d4ed8">' + it.scMove.toFixed(1) + '</text>' +
            '<path class="sc-bar-anim" data-bar-x="' + padL + '" d="' + roundedRightRect(padL, y0 + 23, wBase, 18, 5) + '" fill="#cbd5e1"/>' +
            '<text x="' + (padL + wBase + 7) + '" y="' + (y0 + 36) + '" font-size="11.5" font-weight="650" fill="#475569">' + it.baseMove.toFixed(1) + '</text>' +
            '<rect x="' + safePillX + '" y="' + (y0 + 8) + '" width="64" height="22" rx="11" fill="#f0fdfa" stroke="#99f6e4"/>' +
            '<text x="' + (safePillX + 32) + '" y="' + (y0 + 22.5) + '" text-anchor="middle" font-size="11" font-weight="780" fill="#0f766e">-' + it.moveReductionPct.toFixed(1) + '%</text>' +
          '</g>'
        );
      }).join('');
      svgHtml = '<svg class="sc-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(ui('moveTitle')) + '">' + grid + bars + zeroAxis + '</svg>';
    } else {
      var rows = d.table3.overall || [];
      var maxO = 170;
      var rowHO = 54;
      var HO = padT + rows.length * rowHO + padB;
      var xScaleO = function (v) { return Math.max(0, (v / maxO) * plotW); };

      var gridO = [40, 80, 120, 160].map(function (v) {
        var x = padL + xScaleO(v);
        return '<line x1="' + x + '" y1="' + padT + '" x2="' + x + '" y2="' + (HO - padB) + '" stroke="#e2e8f0" stroke-dasharray="4 4"/>' +
          '<text x="' + x + '" y="' + (HO - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">' + v + '</text>';
      }).join('');
      var zeroAxisO = '<line data-zero-axis x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (HO - padB) + '" stroke="#94a3b8" stroke-width="1.4"/>' +
        '<text x="' + padL + '" y="' + (HO - 12) + '" text-anchor="middle" font-size="11" fill="#64748b">0</text>';

      var barsO = rows.map(function (r, i) {
        var y0 = padT + i * rowHO + 7;
        var wSol = xScaleO(r.solvedMove), wAll = xScaleO(r.allMove);
        var cSol = r.isOurs ? '#1d4ed8' : '#64748b';
        var cAll = r.isOurs ? '#93c5fd' : '#cbd5e1';
        var topW = r.isRange ? wAll : wSol;
        var topC = r.isRange ? cAll : cSol;
        var botW = r.isRange ? wSol : wAll;
        var botC = r.isRange ? cSol : cAll;
        var labelEnd = padL + Math.max(wSol, wAll) + 8;
        return (
          '<g>' +
            '<text x="' + (padL - 12) + '" y="' + (y0 + 15) + '" text-anchor="end" font-size="12" font-weight="' + (r.isOurs ? '780' : '640') + '" fill="' + (r.isOurs ? '#1d4ed8' : '#0f172a') + '">' + esc(t(r.method)) + '</text>' +
            '<text x="' + (padL - 12) + '" y="' + (y0 + 30) + '" text-anchor="end" font-size="10" fill="#64748b">' + esc(t(r.scope)) + '</text>' +
            '<path class="sc-bar-anim" data-bar-x="' + padL + '" d="' + roundedRightRect(padL, y0, topW, 14, 4) + '" fill="' + topC + '"/>' +
            '<path class="sc-bar-anim" data-bar-x="' + padL + '" d="' + roundedRightRect(padL, y0 + 17, botW, 14, 4) + '" fill="' + botC + '"/>' +
            '<text x="' + labelEnd + '" y="' + (y0 + 19) + '" font-size="11" font-weight="' + (r.isOurs ? '760' : '640') + '" fill="' + (r.isOurs ? '#1d4ed8' : '#334155') + '">' + esc(r.armMove) + '</text>' +
          '</g>'
        );
      }).join('');
      svgHtml = '<svg class="sc-svg" viewBox="0 0 ' + W + ' ' + HO + '" role="img" aria-label="' + esc(ui('moveTitle')) + '">' + gridO + barsO + zeroAxisO + '</svg>';
    }

    var legendHtml = isPaired
      ? '<span class="sc-legend-item"><span class="sc-dot" style="background:#1d4ed8"></span>' + esc(ui('stagecraft')) + '</span>' +
        '<span class="sc-legend-item"><span class="sc-dot" style="background:#cbd5e1"></span>' + esc(ui('baselineLbl')) + '</span>'
      : '<span class="sc-legend-item"><span class="sc-dot" style="background:#1d4ed8"></span>' + esc(ui('solvedBar')) + '</span>' +
        '<span class="sc-legend-item"><span class="sc-dot" style="background:#93c5fd"></span>' + esc(ui('allBar')) + '</span>';

    root.innerHTML =
      '<div class="sc-panel-head">' +
        '<h3 class="sc-panel-title">' + esc(ui('moveTitle')) + '</h3>' +
        '<div class="sc-pill-group" role="tablist">' +
          '<button type="button" class="sc-pill' + (isPaired ? ' is-active' : '') + '" data-move-mode="paired" role="tab" aria-selected="' + (isPaired ? 'true' : 'false') + '">' + esc(ui('modePaired')) + '</button>' +
          '<button type="button" class="sc-pill' + (!isPaired ? ' is-active' : '') + '" data-move-mode="overall" role="tab" aria-selected="' + (!isPaired ? 'true' : 'false') + '">' + esc(ui('modeOverall')) + '</button>' +
        '</div>' +
      '</div>' +
      '<div class="sc-svg-wrap">' + svgHtml + '</div>' +
      '<div class="sc-legend">' +
        '<div class="sc-legend-items">' + legendHtml + '</div>' +
        '<span class="sc-bonus-pill">' + esc(ui('memBonus')) + '</span>' +
      '</div>';

    root.querySelectorAll('[data-move-mode]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.moveMode = btn.getAttribute('data-move-mode');
        renderMoveEfficiency();
      });
    });
  }

  function renderTableBenchmark() {
    var root = document.getElementById('table-benchmark');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.table2) return;

    var t2 = d.table2;
    var cols = t2.columns || [];
    var rows = (t2.rows || []).filter(function (r) {
      if (state.t2Track === 'all') return true;
      return r.trackGroup === state.t2Track;
    });

    if (state.t2SortKey) {
      var k = state.t2SortKey, mul = state.t2SortDir === 'asc' ? 1 : -1;
      rows = rows.slice().sort(function (a, b) {
        return ((Number(a[k]) || 0) - (Number(b[k]) || 0)) * mul;
      });
    }

    var headCols = cols.map(function (c) {
      var sorted = state.t2SortKey === c.key;
      var arrow = sorted ? (state.t2SortDir === 'desc' ? ' ↓' : ' ↑') : ' ↕';
      return '<th class="is-sortable' + (sorted ? ' is-sorted' : '') + '" data-t2-sort="' + esc(c.key) + '">' + esc(t(c.label)) + '<span style="opacity:.55;font-size:.75em;">' + arrow + '</span></th>';
    }).join('');

    var bodyRows = rows.map(function (r) {
      var nameCell = (r.displayHtml || esc(r.method)) + (r.isOurs ? '<span class="sc-ours-tag">' + esc(ui('oursBadge')) + '</span>' : '');
      var metricCells = cols.map(function (c) {
        var rank = (r.ranks && r.ranks[c.key]) || 0;
        var valStr = fmt2(Number(r[c.key]) || 0);
        if (rank === 1) return '<td class="sc-rank-1"><strong>' + valStr + '</strong></td>';
        if (rank === 2) return '<td class="sc-rank-2"><u>' + valStr + '</u></td>';
        return '<td>' + valStr + '</td>';
      }).join('');
      var rowCls = r.isOurs ? 'is-ours' : ((r.isFlagged || r.id === 'pyrua-lean') ? 'is-flagged' : '');
      return '<tr class="' + rowCls + '">' +
        '<td>' + nameCell + '</td>' +
        '<td class="sc-col-track"><span class="sc-track-pill">' + esc(t(r.track)) + '</span></td>' +
        metricCells + '</tr>';
    }).join('');

    root.innerHTML =
      '<div class="sc-panel-head">' +
        '<h3 class="sc-panel-title">' + esc(ui('t2Title')) + '</h3>' +
        '<div class="sc-controls">' +
          '<div class="sc-pill-group" role="group" aria-label="Track filter">' +
            '<button type="button" class="sc-pill' + (state.t2Track === 'all' ? ' is-active' : '') + '" data-t2-track="all">' + esc(ui('trackAll')) + '</button>' +
            '<button type="button" class="sc-pill' + (state.t2Track === 'agent' ? ' is-active' : '') + '" data-t2-track="agent">' + esc(ui('trackAgent')) + '</button>' +
            '<button type="button" class="sc-pill' + (state.t2Track === 'policy' ? ' is-active' : '') + '" data-t2-track="policy">' + esc(ui('trackPolicy')) + '</button>' +
          '</div>' +
          (state.t2SortKey ? '<button type="button" class="sc-btn-sm" data-t2-reset>' + esc(ui('t2Reset')) + '</button>' : '') +
        '</div>' +
      '</div>' +
      '<div class="sc-table-scroll"><table class="sc-table">' +
        '<thead><tr><th>' + esc(ui('methodCol')) + '</th><th class="sc-col-track">' + esc(ui('trackCol')) + '</th>' + headCols + '</tr></thead>' +
        '<tbody>' + bodyRows + '</tbody>' +
      '</table></div>' +
      '<p class="sc-table-note">' + esc(ui('t2Legend')) + '<br/>' + esc(t(t2.footnote)) + '</p>';

    root.querySelectorAll('[data-t2-track]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.t2Track = btn.getAttribute('data-t2-track');
        renderTableBenchmark();
      });
    });
    root.querySelectorAll('[data-t2-sort]').forEach(function (th) {
      th.addEventListener('click', function () {
        var k = th.getAttribute('data-t2-sort');
        if (state.t2SortKey === k) {
          state.t2SortDir = state.t2SortDir === 'desc' ? 'asc' : 'desc';
        } else {
          state.t2SortKey = k;
          state.t2SortDir = 'desc';
        }
        renderTableBenchmark();
      });
    });
    var rst = root.querySelector('[data-t2-reset]');
    if (rst) rst.addEventListener('click', function () { state.t2SortKey = null; renderTableBenchmark(); });
  }

  function renderTableMoveComparison() {
    var root = document.getElementById('table-move-comparison');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.table3) return;

    var t3 = d.table3;
    var h = t3.headers || {};
    var pairedRows = (t3.paired || []).map(function (r) {
      return '<tr>' +
        '<td><strong>' + esc(t(r.method)) + '</strong></td>' +
        '<td>' + esc(t(r.scope)) + '</td>' +
        '<td>' + esc(t(r.actionCalls)) + '</td>' +
        '<td><strong>' + esc(t(r.armMove)) + '</strong><span class="sc-reduce-pill">-' + r.moveReductionPct.toFixed(1) + '%</span></td>' +
      '</tr>';
    }).join('');

    var overallRows = (t3.overall || []).map(function (r) {
      return '<tr class="' + (r.isOurs ? 'is-ours' : '') + '">' +
        '<td>' + esc(t(r.method)) + (r.isOurs ? '<span class="sc-ours-tag">' + esc(ui('oursBadge')) + '</span>' : '') + '</td>' +
        '<td>' + esc(t(r.scope)) + '</td>' +
        '<td>' + esc(r.actionCalls) + '</td>' +
        '<td>' + (r.isOurs ? '<strong>' + esc(r.armMove) + '</strong>' : esc(r.armMove)) + '</td>' +
      '</tr>';
    }).join('');

    root.innerHTML =
      '<div class="sc-panel-head">' +
        '<h3 class="sc-panel-title">' + esc(ui('t3Title')) + '</h3>' +
      '</div>' +
      '<div class="sc-table-scroll"><table class="sc-table">' +
        '<thead><tr><th>' + esc(t(h.method)) + '</th><th>' + esc(t(h.scope)) + '</th><th>' + esc(t(h.actionCalls)) + '</th><th>' + esc(t(h.armMove)) + '</th></tr></thead>' +
        '<tbody>' +
          '<tr class="sc-group-row"><td colspan="4">' + esc(ui('t3PairedHead')) + '</td></tr>' +
          pairedRows +
          '<tr class="sc-group-row"><td colspan="4">' + esc(ui('t3OverallHead')) + '</td></tr>' +
          overallRows +
        '</tbody>' +
      '</table></div>';
  }

  function renderAll() {
    injectChartStyles();
    renderCapabilityLift();
    renderMoveEfficiency();
    renderTableBenchmark();
    renderTableMoveComparison();
  }

  function setLang(lang) {
    state.lang = lang === 'zh' ? 'zh' : 'en';
    renderAll();
  }

  window.addEventListener('stagecraft:langchange', function (e) {
    if (e && e.detail && e.detail.lang) setLang(e.detail.lang);
  });

  window.StageCraftCharts = { init: renderAll, setLang: setLang };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})();
