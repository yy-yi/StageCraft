/* StageCraft — Interactive Demos (Execution Environment / Sandbox Comparison & Rehearsal Explorer) */
(function () {
  'use strict';

  var state = {
    lang: (document.documentElement.dataset.lang === 'zh' || document.documentElement.lang === 'zh') ? 'zh' : 'en',
    alignSceneIdx: 0,
    alignPos: 50,
    alignSwept: false,
    archStageIdx: 0,
    videoChapterIdx: 0,
    videoRate: 1
  };

  var UI = {
    en: {
      reset50: 'Reset 50%',
      realPct: 'Execution environment',
      simPct: 'Sandbox',
      archReplay: 'Replay from start',
      vidSpeed: 'Playback speed:',
      vidJumpHint: 'Click any chapter to jump'
    },
    zh: {
      reset50: '复位 50%',
      realPct: '执行环境',
      simPct: '沙箱',
      archReplay: '从头重播',
      vidSpeed: '播放倍速：',
      vidJumpHint: '点击章节跳转播放'
    }
  };

  function t(val) {
    if (!val) return '';
    if (typeof val === 'string') return val;
    return val[state.lang] || val.en || val.zh || '';
  }

  function ui(key) {
    return (UI[state.lang] || UI.en)[key] || key;
  }

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  function injectDemoStyles() {
    if (document.getElementById('sc-demos-style')) return;
    var css = [
      '.sc-toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin-bottom:18px;}',
      '.sc-pill-group{display:inline-flex;flex-wrap:wrap;gap:6px;background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#e2e8f0);padding:4px;border-radius:12px;}',
      '.sc-pill{border:none;background:transparent;color:var(--ink-muted,#475569);font-size:.86rem;font-weight:620;padding:7px 14px;border-radius:8px;cursor:pointer;transition:all .16s ease;}',
      '.sc-pill:hover{color:var(--ink,#0f172a);background:rgba(15,23,42,.04);}',
      '.sc-pill.is-active{background:var(--primary,#1d4ed8);color:#fff;box-shadow:0 2px 8px rgba(29,78,216,.24);}',
      '.sc-btn-sm{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--border-strong,#cbd5e1);background:var(--bg-surface,#fff);color:var(--ink,#0f172a);font-size:.82rem;font-weight:620;padding:7px 12px;border-radius:999px;cursor:pointer;transition:all .15s ease;}',
      '.sc-btn-sm:hover{background:var(--bg-subtle,#f8fafc);border-color:var(--ink-soft,#64748b);}',
      '.sc-btn-sm.is-active{background:var(--primary-soft,#eff6ff);color:var(--primary,#1d4ed8);border-color:rgba(29,78,216,.35);}',
      '.sc-align-wrap{display:flex;flex-direction:column;gap:14px;}',
      '.sc-align-stage{position:relative;width:100%;max-width:780px;margin:0 auto;aspect-ratio:4/3;border-radius:var(--radius-md,12px);overflow:hidden;border:1px solid var(--border,#e2e8f0);background:#0f172a;user-select:none;-webkit-user-select:none;touch-action:none;cursor:ew-resize;box-shadow:var(--shadow-sm);}',
      '.sc-align-stage:focus-visible{outline:none;box-shadow:0 0 0 3px var(--primary-ring,rgba(29,78,216,.25));}',
      '.sc-align-img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none;}',
      '.sc-align-real{clip-path:inset(0 calc(100% - var(--sc-pos,50%)) 0 0);will-change:clip-path;}',
      '.sc-align-divider{position:absolute;top:0;bottom:0;left:var(--sc-pos,50%);width:2px;background:#fff;box-shadow:0 0 0 1px rgba(15,23,42,.28),0 0 14px rgba(15,23,42,.45);transform:translateX(-1px);pointer-events:none;z-index:3;}',
      '.sc-align-handle{position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:42px;height:42px;border-radius:999px;background:#fff;color:var(--primary,#1d4ed8);border:2px solid var(--primary,#1d4ed8);display:flex;align-items:center;justify-content:center;box-shadow:0 6px 18px rgba(15,23,42,.28);}',
      '.sc-align-tag{position:absolute;top:12px;z-index:4;font-size:.76rem;font-weight:700;padding:5px 11px;border-radius:999px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);pointer-events:none;letter-spacing:.01em;}',
      '.sc-align-tag-left{left:12px;background:rgba(15,23,42,.78);color:#fff;}',
      '.sc-align-tag-right{right:12px;background:rgba(29,78,216,.86);color:#fff;}',
      '.sc-align-meter{position:absolute;bottom:12px;left:50%;transform:translateX(-50%);z-index:4;font-family:var(--font-mono,monospace);font-size:.74rem;font-weight:650;padding:4px 12px;border-radius:999px;background:rgba(15,23,42,.76);color:#fff;backdrop-filter:blur(6px);pointer-events:none;white-space:nowrap;}',
      '.sc-stage-topbadge{position:absolute;top:12px;left:12px;z-index:2;display:inline-flex;align-items:center;gap:6px;font-size:.76rem;font-weight:720;padding:5px 11px;border-radius:999px;color:#fff;box-shadow:0 4px 12px rgba(15,23,42,.25);}',
      '.sc-tone-badge{display:inline-flex;align-items:center;font-size:.72rem;font-weight:720;padding:2px 9px;border-radius:999px;}',
      '.sc-tone-crimson{--step-accent:var(--crimson,#dc2626);--step-soft:var(--crimson-soft,#fef2f2);}',
      '.sc-tone-amber{--step-accent:var(--amber,#d97706);--step-soft:var(--amber-soft,#fffbeb);}',
      '.sc-tone-emerald{--step-accent:var(--emerald,#0f766e);--step-soft:var(--emerald-soft,#f0fdfa);}',
      '.sc-tone-teal{--step-accent:#0d9488;--step-soft:#f0fdfa;}',
      '.sc-tone-cobalt{--step-accent:var(--primary,#1d4ed8);--step-soft:var(--primary-soft,#eff6ff);}',
      '.sc-badge-crimson{background:var(--crimson,#dc2626);color:#fff;}.sc-badge-amber{background:var(--amber,#d97706);color:#fff;}',
      '.sc-badge-emerald{background:var(--emerald,#0f766e);color:#fff;}.sc-badge-teal{background:#0d9488;color:#fff;}.sc-badge-cobalt{background:var(--primary,#1d4ed8);color:#fff;}',
      '.sc-soft-crimson{background:var(--crimson-soft,#fef2f2);color:var(--crimson,#dc2626);}.sc-soft-amber{background:var(--amber-soft,#fffbeb);color:var(--amber,#d97706);}',
      '.sc-soft-emerald{background:var(--emerald-soft,#f0fdfa);color:var(--emerald,#0f766e);}.sc-soft-teal{background:#f0fdfa;color:#0d9488;}.sc-soft-cobalt{background:var(--primary-soft,#eff6ff);color:var(--primary,#1d4ed8);}',
      '.sc-anim-wrap{display:flex;flex-direction:column;gap:12px;}',
      '.sc-anim-frame{position:relative;width:100%;aspect-ratio:16/9;border-radius:16px;overflow:hidden;background:#0b1120;box-shadow:0 18px 44px -14px rgba(15,23,42,.26),0 0 0 1px rgba(15,23,42,.08);user-select:none;}',
      '.sc-anim-video{width:100%;height:100%;display:block;object-fit:contain;background:#0b1120;pointer-events:none;}',
      '.sc-anim-progress{position:absolute;left:0;right:0;bottom:0;height:3px;background:rgba(255,255,255,.12);z-index:3;pointer-events:none;}',
      '.sc-anim-progress-fill{height:100%;width:0%;background:linear-gradient(90deg,#3b82f6,#10b981);transition:width .16s linear;}',
      '.sc-anim-replay{position:absolute;top:12px;right:12px;z-index:4;width:34px;height:34px;border-radius:999px;border:1px solid rgba(255,255,255,.2);background:rgba(15,23,42,.66);color:#f8fafc;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);display:inline-flex;align-items:center;justify-content:center;cursor:pointer;opacity:0;transition:opacity .18s ease,background .15s ease,transform .15s ease;}',
      '.sc-anim-frame:hover .sc-anim-replay,.sc-anim-replay:focus-visible{opacity:1;}',
      '.sc-anim-replay:hover{background:rgba(29,78,216,.9);transform:scale(1.05);}',
      '.sc-anim-stages{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:6px;}',
      '.sc-anim-pill{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--border,#e2e8f0);background:var(--bg-subtle,#f8fafc);color:var(--ink-soft,#64748b);font-size:.76rem;font-weight:640;padding:5px 11px;border-radius:999px;cursor:pointer;transition:all .16s ease;}',
      '.sc-anim-pill:hover{border-color:var(--border-strong,#cbd5e1);color:var(--ink,#0f172a);background:#ffffff;}',
      '.sc-anim-pill.is-active{background:var(--step-soft,#eff6ff);color:var(--step-accent,#1d4ed8);border-color:var(--step-accent,#1d4ed8);font-weight:720;box-shadow:var(--shadow-xs);}',
      '.sc-anim-pill-dot{width:6px;height:6px;border-radius:999px;background:currentColor;opacity:.55;}',
      '.sc-anim-pill.is-active .sc-anim-pill-dot{opacity:1;}',
      '.sc-vid-wrap{display:flex;flex-direction:column;gap:16px;}',
      '.sc-cine-screen{position:relative;width:100%;aspect-ratio:16/9;background:#090e1a;border-radius:16px;overflow:hidden;box-shadow:0 24px 60px -18px rgba(15,23,42,.34),0 0 0 1px rgba(15,23,42,.12);}',
      '.sc-cine-screen::after{content:"";position:absolute;inset:0;border-radius:16px;box-shadow:inset 0 0 0 1px rgba(255,255,255,.08);pointer-events:none;z-index:2;}',
      '.sc-vid-el{width:100%;height:100%;display:block;object-fit:contain;background:#090e1a;}',
      '.sc-cine-dock{display:flex;flex-direction:column;gap:12px;}',
      '.sc-cine-meta{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;padding:8px 12px;border-radius:12px;background:rgba(248,250,252,.86);border:1px solid var(--border,#e2e8f0);backdrop-filter:blur(8px);}',
      '.sc-cine-now{display:inline-flex;align-items:center;gap:10px;min-width:0;flex-wrap:wrap;}',
      '.sc-cine-time{font-family:var(--font-mono,monospace);font-size:.76rem;font-weight:680;color:var(--ink-soft,#64748b);font-variant-numeric:tabular-nums;}',
      '.sc-cine-speed{display:inline-flex;align-items:center;gap:3px;background:#ffffff;border:1px solid var(--border,#e2e8f0);border-radius:999px;padding:3px;}',
      '.sc-cine-rate{border:none;background:transparent;color:var(--ink-muted,#475569);font-family:var(--font-mono,monospace);font-size:.74rem;font-weight:700;padding:4px 10px;border-radius:999px;cursor:pointer;transition:all .15s ease;}',
      '.sc-cine-rate:hover{color:var(--ink,#0f172a);}',
      '.sc-cine-rate.is-active{background:var(--ink,#0f172a);color:#ffffff;}',
      '.sc-vid-chapters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:11px;}',
      '.sc-vid-ch{position:relative;overflow:hidden;text-align:left;background:rgba(255,255,255,.92);border:1px solid var(--border,#e2e8f0);border-radius:13px;padding:12px 13px 15px;cursor:pointer;transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease,background .18s ease;display:flex;flex-direction:column;gap:6px;box-shadow:0 2px 8px rgba(15,23,42,.04);}',
      '.sc-vid-ch:hover{transform:translateY(-2px);border-color:var(--border-strong,#cbd5e1);background:#ffffff;box-shadow:0 10px 24px -10px rgba(15,23,42,.14);}',
      '.sc-vid-ch.is-active{background:linear-gradient(180deg,#ffffff 0%,var(--step-soft,#eff6ff) 100%);border-color:var(--step-accent,#1d4ed8);box-shadow:0 10px 26px -12px rgba(29,78,216,.24);}',
      '.sc-vid-ch-top{display:flex;align-items:center;justify-content:space-between;gap:6px;font-family:var(--font-mono,monospace);font-size:.71rem;font-weight:660;color:var(--ink-soft,#64748b);}',
      '.sc-vid-ch-title{font-size:.83rem;font-weight:740;color:var(--ink,#0f172a);line-height:1.34;letter-spacing:-.01em;}',
      '.sc-cine-ch-bar{position:absolute;left:0;right:0;bottom:0;height:3px;background:rgba(15,23,42,.06);overflow:hidden;}',
      '.sc-cine-ch-fill{height:100%;width:0%;background:var(--step-accent,#1d4ed8);transition:width .18s linear;}',
      '@media(max-width:980px){.sc-vid-chapters{grid-template-columns:repeat(2,minmax(0,1fr));}}',
      '@media(max-width:600px){.sc-vid-chapters{grid-template-columns:1fr;}.sc-anim-pill{font-size:.72rem;padding:4px 9px;}.sc-anim-frame,.sc-cine-screen,.sc-cine-screen::after{border-radius:12px;}}'
    ].join('');
    var el = document.createElement('style');
    el.id = 'sc-demos-style';
    el.textContent = css;
    document.head.appendChild(el);
  }

  function updateSliderDOM(stage, pct) {
    var clamped = Math.max(0, Math.min(100, Math.round(pct * 10) / 10));
    state.alignPos = clamped;
    if (!stage) return;
    stage.style.setProperty('--sc-pos', clamped + '%');
    stage.setAttribute('aria-valuenow', String(Math.round(clamped)));
    var meter = stage.querySelector('.sc-align-meter');
    if (meter) {
      var r = Math.round(clamped);
      meter.textContent = ui('realPct') + ' ' + r + '% · ' + ui('simPct') + ' ' + (100 - r) + '%';
    }
  }

  function runIntroSweep(stage) {
    if (state.alignSwept) return;
    state.alignSwept = true;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    var start = null;
    var cancelled = false;
    var cancel = function () { cancelled = true; };
    stage.addEventListener('pointerdown', cancel, { once: true });
    stage.addEventListener('keydown', cancel, { once: true });
    function frame(ts) {
      if (cancelled || !document.body.contains(stage)) return;
      if (start === null) start = ts;
      var p = Math.min(1, (ts - start) / 1400);
      var wave = Math.sin(p * Math.PI * 2) * 14 * (1 - p * 0.45);
      updateSliderDOM(stage, p >= 1 ? 50 : 50 + wave);
      if (p < 1) requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }

  function renderAlignment() {
    var root = document.getElementById('demo-alignment');
    var data = window.STAGECRAFT_DATA;
    if (!root || !data || !Array.isArray(data.alignmentScenes) || !data.alignmentScenes.length) return;

    var scenes = data.alignmentScenes;
    if (state.alignSceneIdx >= scenes.length) state.alignSceneIdx = 0;
    var cur = scenes[state.alignSceneIdx];
    var r = Math.round(state.alignPos);

    var pillsHtml = scenes.map(function (sc, idx) {
      var active = idx === state.alignSceneIdx;
      return '<button type="button" class="sc-pill' + (active ? ' is-active' : '') + '" data-align-scene="' + idx + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + esc(t(sc.name)) + '</button>';
    }).join('');

    root.innerHTML =
      '<div class="sc-align-wrap">' +
        '<div class="sc-toolbar">' +
          '<div class="sc-pill-group" role="group" aria-label="Scene selector">' + pillsHtml + '</div>' +
          '<button type="button" class="sc-btn-sm" data-align-reset>' +
            '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>' +
            '<span>' + esc(ui('reset50')) + '</span>' +
          '</button>' +
        '</div>' +
        '<div class="sc-align-stage" id="sc-align-stage" style="--sc-pos:' + state.alignPos + '%" role="slider" tabindex="0" aria-label="' + esc(t(cur.name)) + '" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + r + '">' +
          '<img class="sc-align-img sc-align-sim" src="' + esc(cur.simImage) + '" alt="' + esc(t(cur.simLabel)) + ' — ' + esc(t(cur.name)) + '" draggable="false" />' +
          '<img class="sc-align-img sc-align-real" src="' + esc(cur.realImage) + '" alt="' + esc(t(cur.realLabel)) + ' — ' + esc(t(cur.name)) + '" draggable="false" />' +
          '<span class="sc-align-tag sc-align-tag-left">' + esc(t(cur.realLabel)) + '</span>' +
          '<span class="sc-align-tag sc-align-tag-right">' + esc(t(cur.simLabel)) + '</span>' +
          '<div class="sc-align-divider" aria-hidden="true">' +
            '<div class="sc-align-handle">' +
              '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"><polyline points="9 6 3 12 9 18"/><polyline points="15 6 21 12 15 18"/></svg>' +
            '</div>' +
          '</div>' +
          '<div class="sc-align-meter">' + esc(ui('realPct')) + ' ' + r + '% · ' + esc(ui('simPct')) + ' ' + (100 - r) + '%</div>' +
        '</div>' +
      '</div>';

    var stage = root.querySelector('#sc-align-stage');
    if (stage) {
      var dragging = false;
      var setFromClientX = function (clientX) {
        var rect = stage.getBoundingClientRect();
        if (!rect.width) return;
        updateSliderDOM(stage, ((clientX - rect.left) / rect.width) * 100);
      };
      stage.addEventListener('pointerdown', function (e) {
        dragging = true;
        state.alignSwept = true;
        if (stage.setPointerCapture) { try { stage.setPointerCapture(e.pointerId); } catch (err) {} }
        setFromClientX(e.clientX);
      });
      stage.addEventListener('pointermove', function (e) {
        if (dragging) setFromClientX(e.clientX);
      });
      var endDrag = function () { dragging = false; };
      stage.addEventListener('pointerup', endDrag);
      stage.addEventListener('pointercancel', endDrag);
      stage.addEventListener('keydown', function (e) {
        var step = e.shiftKey ? 10 : 5;
        if (e.key === 'ArrowLeft') { e.preventDefault(); updateSliderDOM(stage, state.alignPos - step); }
        else if (e.key === 'ArrowRight') { e.preventDefault(); updateSliderDOM(stage, state.alignPos + step); }
        else if (e.key === 'Home') { e.preventDefault(); updateSliderDOM(stage, 0); }
        else if (e.key === 'End') { e.preventDefault(); updateSliderDOM(stage, 100); }
      });

      if (!state.alignSwept && typeof IntersectionObserver !== 'undefined') {
        var obs = new IntersectionObserver(function (entries) {
          if (entries[0] && entries[0].isIntersecting) {
            obs.disconnect();
            runIntroSweep(stage);
          }
        }, { threshold: 0.35 });
        obs.observe(stage);
      }
    }

    root.querySelectorAll('[data-align-scene]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        state.alignSceneIdx = Number(btn.getAttribute('data-align-scene')) || 0;
        renderAlignment();
      });
    });
    var resetBtn = root.querySelector('[data-align-reset]');
    if (resetBtn) {
      resetBtn.addEventListener('click', function () {
        state.alignSwept = true;
        updateSliderDOM(root.querySelector('#sc-align-stage'), 50);
      });
    }
  }

  var ARCH_VIDEO_SRC = 'assets/stagecraft-arch-animation.mp4';
  var ARCH_VIDEO_POSTER = 'assets/stagecraft-arch-poster.jpg';
  var ARCH_DURATION = 22.0;
  var ARCH_STAGES = [
    { start: 0.0, tone: 'cobalt', label: { en: '01 Build 3D Sim', zh: '01 构建三维沙箱' } },
    { start: 5.0, tone: 'amber', label: { en: '02 In-Sim Replay', zh: '02 沙箱内推演' } },
    { start: 12.5, tone: 'emerald', label: { en: '03 Tri-Gate', zh: '03 三重门控' } },
    { start: 15.0, tone: 'emerald', label: { en: '04 Execute in environment', zh: '04 在执行环境中执行' } },
    { start: 19.0, tone: 'cobalt', label: { en: '05 Update Loop', zh: '05 闭环更新' } }
  ];
  var archBlob = { url: null, promise: null, pendingSeek: null, pendingPlay: false };

  function updateArchStageUI(root) {
    if (!root) return;
    var replayBtn = root.querySelector('[data-arch-replay]');
    if (replayBtn) {
      replayBtn.setAttribute('aria-label', ui('archReplay'));
      replayBtn.setAttribute('title', ui('archReplay'));
    }
    root.querySelectorAll('[data-arch-stage]').forEach(function (btn) {
      var idx = Number(btn.getAttribute('data-arch-stage')) || 0;
      var st = ARCH_STAGES[idx];
      var active = idx === state.archStageIdx;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      var lbl = btn.querySelector('[data-arch-lbl]');
      if (lbl && st) lbl.textContent = t(st.label);
    });
  }

  function isArchSeekable(v) {
    if (!v || v.readyState < 1 || !v.seekable || !v.seekable.length) return false;
    try { return v.seekable.end(v.seekable.length - 1) >= Math.min(2, (v.duration || 2) * 0.5); }
    catch (e) { return false; }
  }

  function seekArchVideo(v, sec, wantPlay) {
    if (!v) return;
    var apply = function (target, playNow) {
      try { v.currentTime = target; } catch (e) {}
      if (playNow) {
        v.muted = true;
        var p = v.play && v.play();
        if (p && typeof p.catch === 'function') p.catch(function () {});
      }
    };
    if (isArchSeekable(v)) { apply(sec, wantPlay); return; }
    if (typeof fetch !== 'function' || typeof URL === 'undefined' || !URL.createObjectURL) { apply(sec, wantPlay); return; }
    archBlob.pendingSeek = sec;
    archBlob.pendingPlay = archBlob.pendingPlay || !!wantPlay;
    if (v.dataset && v.dataset.blobApplied === '1') return;
    if (!archBlob.promise) {
      archBlob.promise = fetch(ARCH_VIDEO_SRC, { cache: 'no-store' })
        .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
        .then(function (b) { archBlob.url = URL.createObjectURL(b); return archBlob.url; });
    }
    archBlob.promise.then(function (url) {
      if (!v || (v.dataset && v.dataset.blobApplied === '1')) return;
      var resumeT = archBlob.pendingSeek !== null ? archBlob.pendingSeek : (v.currentTime || 0);
      var resumeP = archBlob.pendingPlay || !v.paused;
      v.dataset.blobApplied = '1';
      while (v.firstChild) v.removeChild(v.firstChild);
      v.addEventListener('loadedmetadata', function onMeta() {
        v.removeEventListener('loadedmetadata', onMeta);
        var fs = archBlob.pendingSeek !== null ? archBlob.pendingSeek : resumeT;
        var fp = archBlob.pendingPlay || resumeP;
        archBlob.pendingSeek = null; archBlob.pendingPlay = false;
        apply(fs, fp);
      });
      v.src = url;
      v.load();
    }).catch(function () { archBlob.pendingSeek = null; archBlob.pendingPlay = false; });
  }

  function initInteractiveArchitecture() {
    var root = document.getElementById('method-interactive');
    if (!root) return;

    if (root.querySelector('#sc-arch-video')) {
      updateArchStageUI(root);
      return;
    }

    var pillsHtml = ARCH_STAGES.map(function (st, idx) {
      var active = idx === state.archStageIdx;
      return (
        '<button type="button" class="sc-anim-pill sc-tone-' + esc(st.tone) + (active ? ' is-active' : '') + '" data-arch-stage="' + idx + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
          '<span class="sc-anim-pill-dot" aria-hidden="true"></span>' +
          '<span data-arch-lbl>' + esc(t(st.label)) + '</span>' +
        '</button>'
      );
    }).join('');

    root.innerHTML =
      '<div class="sc-anim-wrap">' +
        '<div class="sc-anim-frame" data-arch-frame>' +
          '<video id="sc-arch-video" class="sc-anim-video" autoplay loop muted playsinline preload="auto" poster="' + esc(ARCH_VIDEO_POSTER) + '">' +
            '<source src="' + esc(ARCH_VIDEO_SRC) + '" type="video/mp4" />' +
          '</video>' +
          '<button type="button" class="sc-anim-replay" data-arch-replay aria-label="' + esc(ui('archReplay')) + '" title="' + esc(ui('archReplay')) + '">' +
            '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="1 4 1 10 7 10"/><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/></svg>' +
          '</button>' +
          '<div class="sc-anim-progress" aria-hidden="true"><div class="sc-anim-progress-fill" id="sc-arch-progress-fill"></div></div>' +
        '</div>' +
        '<div class="sc-anim-stages" role="group" aria-label="Architecture animation stages">' + pillsHtml + '</div>' +
      '</div>';

    var vid = root.querySelector('#sc-arch-video');
    var fill = root.querySelector('#sc-arch-progress-fill');
    var replayBtn = root.querySelector('[data-arch-replay]');

    if (vid) {
      vid.muted = true;
      var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (!reduce) {
        var pr = vid.play && vid.play();
        if (pr && typeof pr.catch === 'function') pr.catch(function () {});
        vid.addEventListener('ended', function () {
          try { vid.currentTime = 0; } catch (e) {}
          var rp = vid.play && vid.play();
          if (rp && typeof rp.catch === 'function') rp.catch(function () {});
        });
        if (!state.archVisBound) {
          state.archVisBound = true;
          document.addEventListener('visibilitychange', function () {
            if (document.hidden) return;
            var fig = document.getElementById('method-figures-panel');
            if (fig && !fig.hidden) return;
            var vNow = document.getElementById('sc-arch-video');
            if (vNow && vNow.paused) {
              vNow.muted = true;
              var vp = vNow.play && vNow.play();
              if (vp && typeof vp.catch === 'function') vp.catch(function () {});
            }
          });
        }
      } else {
        vid.pause();
      }
      vid.addEventListener('timeupdate', function () {
        if (archBlob.pendingSeek !== null) return;
        var ct = vid.currentTime || 0;
        var dur = (vid.duration && isFinite(vid.duration) && vid.duration > 1) ? vid.duration : ARCH_DURATION;
        if (fill) fill.style.width = Math.min(100, (ct / dur) * 100).toFixed(1) + '%';
        var found = 0;
        for (var i = 0; i < ARCH_STAGES.length; i++) {
          if (ct >= ARCH_STAGES[i].start - 0.05) found = i;
        }
        if (found !== state.archStageIdx) {
          state.archStageIdx = found;
          updateArchStageUI(root);
        }
      });
    }

    if (replayBtn) {
      replayBtn.addEventListener('click', function () {
        state.archStageIdx = 0;
        if (fill) fill.style.width = '0%';
        updateArchStageUI(root);
        seekArchVideo(vid, 0, true);
      });
    }

    root.querySelectorAll('[data-arch-stage]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var idx = Number(btn.getAttribute('data-arch-stage')) || 0;
        var st = ARCH_STAGES[idx];
        if (!st) return;
        state.archStageIdx = idx;
        if (fill) fill.style.width = Math.min(100, (st.start / ARCH_DURATION) * 100).toFixed(1) + '%';
        updateArchStageUI(root);
        seekArchVideo(vid, st.start, true);
      });
    });

    updateArchStageUI(root);
  }

  function fmtSec(sec) {
    var s = Math.max(0, Math.floor(Number(sec) || 0));
    var m = Math.floor(s / 60);
    var r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }

  function cleanArrow(str) {
    return String(str || '').replace(/\s*->\s*/g, ' → ');
  }

  function updateVideoChapterUI(root, ev, currentSec) {
    if (!root || !ev || !Array.isArray(ev.chapters) || !ev.chapters.length) return;
    var chapters = ev.chapters;
    if (state.videoChapterIdx >= chapters.length) state.videoChapterIdx = 0;
    var cur = chapters[state.videoChapterIdx];
    var tone = cur.tone || 'cobalt';
    var durTotal = Number(ev.duration) || 48;
    var ct = typeof currentSec === 'number' ? currentSec : (Number(cur.start) || 0);

    var nowBadge = root.querySelector('[data-cine-badge]');
    if (nowBadge) {
      nowBadge.className = 'sc-tone-badge sc-soft-' + tone;
      nowBadge.textContent = '0' + (state.videoChapterIdx + 1) + ' · ' + cleanArrow(t(cur.title));
    }
    var timeEl = root.querySelector('[data-cine-time]');
    if (timeEl) {
      timeEl.textContent = fmtSec(ct) + ' / ' + fmtSec(durTotal);
    }

    root.querySelectorAll('[data-vid-ch]').forEach(function (btn) {
      var idx = Number(btn.getAttribute('data-vid-ch')) || 0;
      var ch = chapters[idx];
      var active = idx === state.videoChapterIdx;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      var titleEl = btn.querySelector('.sc-vid-ch-title');
      if (titleEl && ch) titleEl.textContent = cleanArrow(t(ch.title));
      var fillEl = btn.querySelector('.sc-cine-ch-fill');
      if (fillEl && ch) {
        var st = Number(ch.start) || 0;
        var en = Number(ch.end) || durTotal;
        var pct = 0;
        if (idx < state.videoChapterIdx) pct = 100;
        else if (active && en > st) pct = Math.max(0, Math.min(100, ((ct - st) / (en - st)) * 100));
        fillEl.style.width = pct.toFixed(1) + '%';
      }
    });

    root.querySelectorAll('[data-vid-rate]').forEach(function (btn) {
      var r = Number(btn.getAttribute('data-vid-rate')) || 1;
      var active = Math.abs(r - state.videoRate) < 0.01;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
  }

  function renderExecutionVideo() {
    var root = document.getElementById('demo-video');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.executionVideo) return;
    var ev = d.executionVideo;
    var chapters = ev.chapters || [];

    var existingVid = root.querySelector('#sc-exec-video');
    if (existingVid) {
      updateVideoChapterUI(root, ev, existingVid.currentTime || 0);
      return;
    }

    var rates = [1, 1.5, 2];
    var rateHtml = rates.map(function (r) {
      var active = Math.abs(r - state.videoRate) < 0.01;
      return '<button type="button" class="sc-cine-rate' + (active ? ' is-active' : '') + '" data-vid-rate="' + r + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + r + '×</button>';
    }).join('');

    var chHtml = chapters.map(function (ch, idx) {
      var active = idx === state.videoChapterIdx;
      var tone = ch.tone || 'cobalt';
      return (
        '<button type="button" class="sc-vid-ch sc-tone-' + esc(tone) + (active ? ' is-active' : '') + '" data-vid-ch="' + idx + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
          '<div class="sc-vid-ch-top">' +
            '<span>0' + (idx + 1) + ' · ' + fmtSec(ch.start) + '</span>' +
            (ch.tag ? '<span class="sc-tone-badge sc-soft-' + esc(tone) + '">' + esc(ch.tag) + '</span>' : '') +
          '</div>' +
          '<div class="sc-vid-ch-title">' + esc(cleanArrow(t(ch.title))) + '</div>' +
          '<div class="sc-cine-ch-bar" aria-hidden="true"><div class="sc-cine-ch-fill"></div></div>' +
        '</button>'
      );
    }).join('');

    root.innerHTML =
      '<div class="sc-vid-wrap">' +
        '<div class="sc-cine-screen">' +
          '<video id="sc-exec-video" class="sc-vid-el" controls playsinline preload="metadata" poster="' + esc(ev.poster) + '">' +
            '<source src="' + esc(ev.src) + '" type="video/mp4" />' +
          '</video>' +
        '</div>' +
        '<div class="sc-cine-dock">' +
          '<div class="sc-cine-meta">' +
            '<div class="sc-cine-now">' +
              '<span class="sc-tone-badge sc-soft-cobalt" data-cine-badge></span>' +
              '<span class="sc-cine-time" data-cine-time>0:00 / ' + fmtSec(ev.duration || 48) + '</span>' +
            '</div>' +
            '<div class="sc-cine-speed" role="group" aria-label="Playback speed">' + rateHtml + '</div>' +
          '</div>' +
          '<div class="sc-vid-chapters" role="group" aria-label="Workflow chapters">' + chHtml + '</div>' +
        '</div>' +
      '</div>';

    var vid = root.querySelector('#sc-exec-video');
    var blobState = { url: null, promise: null, pendingSeek: null, pendingPlay: false };

    function isVideoSeekable(v) {
      if (!v || v.readyState < 1 || !v.seekable || !v.seekable.length) return false;
      try {
        return v.seekable.end(v.seekable.length - 1) >= Math.min(2, (v.duration || 2) * 0.5);
      } catch (e) { return false; }
    }

    function applySeekAndPlay(v, sec, wantPlay) {
      if (!v) return;
      if (typeof sec === 'number' && !isNaN(sec)) {
        try { v.currentTime = sec; } catch (e) {}
      }
      v.playbackRate = state.videoRate;
      if (wantPlay) {
        var p = v.play && v.play();
        if (p && typeof p.catch === 'function') p.catch(function () {});
      }
    }

    function ensureSeekableBlob(v, targetSec, wantPlay) {
      if (!v || typeof fetch !== 'function' || typeof URL === 'undefined' || !URL.createObjectURL) return;
      if (typeof targetSec === 'number') blobState.pendingSeek = targetSec;
      if (wantPlay) blobState.pendingPlay = true;
      if (v.dataset && v.dataset.blobApplied === '1') {
        if (isVideoSeekable(v)) {
          var s = blobState.pendingSeek, wp = blobState.pendingPlay;
          blobState.pendingSeek = null; blobState.pendingPlay = false;
          applySeekAndPlay(v, s, wp);
        }
        return;
      }
      if (!blobState.promise) {
        blobState.promise = fetch(ev.src, { cache: 'no-store' })
          .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.blob(); })
          .then(function (b) { blobState.url = URL.createObjectURL(b); return blobState.url; });
      }
      blobState.promise.then(function (url) {
        if (!v || (v.dataset && v.dataset.blobApplied === '1')) return;
        var resumeTime = blobState.pendingSeek !== null ? blobState.pendingSeek : (v.currentTime || 0);
        var resumePlay = blobState.pendingPlay || !v.paused;
        v.dataset.blobApplied = '1';
        while (v.firstChild) v.removeChild(v.firstChild);
        v.addEventListener('loadedmetadata', function onBlobMeta() {
          v.removeEventListener('loadedmetadata', onBlobMeta);
          var finalSeek = blobState.pendingSeek !== null ? blobState.pendingSeek : resumeTime;
          var finalPlay = blobState.pendingPlay || resumePlay;
          blobState.pendingSeek = null;
          blobState.pendingPlay = false;
          applySeekAndPlay(v, finalSeek, finalPlay);
        });
        v.src = url;
        v.load();
      }).catch(function () {
        blobState.pendingSeek = null;
        blobState.pendingPlay = false;
      });
    }

    if (vid) {
      vid.playbackRate = state.videoRate;
      vid.addEventListener('loadedmetadata', function () {
        if ((!vid.dataset || vid.dataset.blobApplied !== '1') && vid.duration > 1 && !isVideoSeekable(vid)) {
          ensureSeekableBlob(vid, null, false);
        }
      });
      vid.addEventListener('timeupdate', function () {
        if (blobState.pendingSeek !== null) return;
        var ct = vid.currentTime || 0;
        var found = 0;
        for (var i = 0; i < chapters.length; i++) {
          if (ct >= (chapters[i].start || 0) - 0.05) found = i;
        }
        state.videoChapterIdx = found;
        updateVideoChapterUI(root, ev, ct);
      });
    }

    root.querySelectorAll('[data-vid-ch]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var idx = Number(btn.getAttribute('data-vid-ch')) || 0;
        var ch = chapters[idx];
        if (!ch) return;
        state.videoChapterIdx = idx;
        var target = Number(ch.start) || 0;
        if (vid) {
          if (isVideoSeekable(vid)) {
            applySeekAndPlay(vid, target, true);
          } else {
            ensureSeekableBlob(vid, target, true);
          }
        }
        updateVideoChapterUI(root, ev, target);
      });
    });

    root.querySelectorAll('[data-vid-rate]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var r = Number(btn.getAttribute('data-vid-rate')) || 1;
        state.videoRate = r;
        if (vid) vid.playbackRate = r;
        updateVideoChapterUI(root, ev, vid ? (vid.currentTime || 0) : 0);
      });
    });

    updateVideoChapterUI(root, ev, 0);
  }

  function renderAll() {
    injectDemoStyles();
    renderExecutionVideo();
    renderAlignment();
    initInteractiveArchitecture();
  }

  function setLang(lang) {
    state.lang = lang === 'zh' ? 'zh' : 'en';
    renderAll();
  }

  window.addEventListener('stagecraft:langchange', function (e) {
    if (e && e.detail && e.detail.lang) setLang(e.detail.lang);
  });
  window.addEventListener('stagecraft:methodmode', function (e) {
    var vid = document.getElementById('sc-arch-video');
    if (!vid || !e || !e.detail) return;
    if (e.detail.mode === 'figures') {
      vid.pause();
    } else if (e.detail.mode === 'interactive') {
      vid.muted = true;
      var p = vid.play && vid.play();
      if (p && typeof p.catch === 'function') p.catch(function () {});
    }
  });

  window.StageCraftDemos = { init: renderAll, setLang: setLang };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})();
