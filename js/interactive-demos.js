/* StageCraft — Interactive Demos (Sim-to-Real Alignment Curtain & Rehearsal Explorer) */
(function () {
  'use strict';

  var state = {
    lang: (document.documentElement.dataset.lang === 'zh' || document.documentElement.lang === 'zh') ? 'zh' : 'en',
    alignSceneIdx: 0,
    alignPos: 50,
    alignSwept: false,
    rehMode: 'gate',
    gateIdx: 0,
    fbIdx: 1,
    playing: false,
    playTimer: null,
    archPlaying: false,
    archTimer: null,
    sbStep: 0,
    sbShowAll: false,
    videoChapterIdx: 0,
    videoRate: 1
  };

  var UI = {
    en: {
      reset50: 'Reset 50%',
      dragHint: 'Drag divider or use ← / → keys',
      realPct: 'Real',
      simPct: 'Sim',
      modeGate: 'A · Sandbox Rehearsal Gate',
      modeFeedback: 'B · Closed-Loop Wrist Feedback',
      play: 'Auto-play',
      pause: 'Pause',
      prev: 'Prev',
      next: 'Next',
      stepOf: 'Stage',
      clickZoom: 'Click to zoom',
      gatePipeline: '4-stage failure-catch & verified dispatch loop',
      fbPipeline: '3-frame camera-matched pose refinement loop (click any frame to inspect or zoom)',
      sbPlay: 'Play Sequence',
      sbPause: 'Pause',
      sbReplay: 'Replay',
      sbShowAll: 'Show All',
      sbStepMode: 'Step-by-Step',
      sbJump2: 'Loop back to Step 02 Sandbox',
      sbShield: 'Robot Untouched · 0 Physical Moves',
      sbTokenOk: 'Single-Use Execution Token Unlocked',
      vidSpeed: 'Playback speed:',
      vidJumpHint: 'Click any chapter to jump',
      vidClipSpeed: 'Clip'
    },
    zh: {
      reset50: '复位 50%',
      dragHint: '左右拖动滑块或按 ← / → 方向键',
      realPct: '真实',
      simPct: '仿真',
      modeGate: 'A · 沙箱预演门控',
      modeFeedback: 'B · 腕部闭环纠偏',
      play: '自动播放',
      pause: '暂停',
      prev: '上一步',
      next: '下一步',
      stepOf: '阶段',
      clickZoom: '点击放大',
      gatePipeline: '四阶段失败拦截、沙箱复位与受保护执行闭环',
      fbPipeline: '三帧同姿态腕部观测与位姿纠偏闭环（点击任意帧聚焦或放大）',
      sbPlay: '按序播放',
      sbPause: '暂停',
      sbReplay: '重播',
      sbShowAll: '全部展开',
      sbStepMode: '逐步演示',
      sbJump2: '回到第 02 步仿真沙箱',
      sbShield: '未触发真机 · 零物理移动损耗',
      sbTokenOk: '单次执行许可已解锁',
      vidSpeed: '播放倍速：',
      vidJumpHint: '点击章节跳转播放',
      vidClipSpeed: '原片倍速'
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
      '.sc-align-foot{max-width:780px;width:100%;margin:0 auto;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;padding:12px 16px;background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#e2e8f0);border-radius:var(--radius-sm,8px);}',
      '.sc-align-caption{margin:0;font-size:.88rem;color:var(--ink-muted,#475569);line-height:1.55;flex:1 1 320px;}',
      '.sc-align-hint{font-size:.76rem;color:var(--ink-soft,#64748b);font-family:var(--font-mono,monospace);white-space:nowrap;}',
      '.sc-reh-sub{margin:-8px 0 16px;font-size:.88rem;color:var(--ink-muted,#475569);}',
      '.sc-gate-grid{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,.95fr);gap:20px;align-items:start;}',
      '.sc-stage-card{background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#e2e8f0);border-radius:var(--radius-md,12px);overflow:hidden;}',
      '.sc-stage-media{position:relative;aspect-ratio:4/3;background:#0f172a;cursor:zoom-in;overflow:hidden;}',
      '.sc-stage-media img{width:100%;height:100%;object-fit:cover;}',
      '.sc-stage-topbadge{position:absolute;top:12px;left:12px;z-index:2;display:inline-flex;align-items:center;gap:6px;font-size:.76rem;font-weight:720;padding:5px 11px;border-radius:999px;color:#fff;box-shadow:0 4px 12px rgba(15,23,42,.25);}',
      '.sc-stage-counter{position:absolute;top:12px;right:12px;z-index:2;font-family:var(--font-mono,monospace);font-size:.74rem;font-weight:700;padding:4px 10px;border-radius:999px;background:rgba(15,23,42,.74);color:#fff;}',
      '.sc-stage-body{padding:14px 16px;}',
      '.sc-stage-title{margin:0 0 5px;font-size:1rem;font-weight:740;color:var(--ink,#0f172a);}',
      '.sc-stage-desc{margin:0;font-size:.87rem;color:var(--ink-muted,#475569);line-height:1.58;}',
      '.sc-step-list{display:flex;flex-direction:column;gap:10px;}',
      '.sc-step-btn{width:100%;text-align:left;background:var(--bg-surface,#fff);border:1px solid var(--border,#e2e8f0);border-left:4px solid var(--step-accent,var(--primary));border-radius:10px;padding:12px 14px;cursor:pointer;transition:all .16s ease;display:flex;flex-direction:column;gap:4px;}',
      '.sc-step-btn:hover{border-color:var(--border-strong,#cbd5e1);border-left-color:var(--step-accent,var(--primary));background:var(--bg-subtle,#f8fafc);}',
      '.sc-step-btn.is-active{background:var(--step-soft,var(--primary-soft));border-color:var(--step-accent,var(--primary));box-shadow:var(--shadow-xs);}',
      '.sc-step-row{display:flex;align-items:center;justify-content:space-between;gap:8px;}',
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
      '.sc-step-name{font-size:.9rem;font-weight:700;color:var(--ink,#0f172a);}',
      '.sc-step-mini{font-size:.8rem;color:var(--ink-muted,#475569);line-height:1.45;}',
      '.sc-fb-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px;}',
      '.sc-fb-card{background:var(--bg-surface,#fff);border:1.5px solid var(--border,#e2e8f0);border-radius:var(--radius-md,12px);overflow:hidden;cursor:pointer;transition:all .16s ease;display:flex;flex-direction:column;}',
      '.sc-fb-card:hover{border-color:var(--border-strong,#cbd5e1);transform:translateY(-2px);box-shadow:var(--shadow-sm);}',
      '.sc-fb-card.is-active{border-color:var(--step-accent,var(--primary));box-shadow:0 0 0 3px rgba(29,78,216,.12);}',
      '.sc-fb-media{position:relative;aspect-ratio:4/3;background:#0f172a;overflow:hidden;}',
      '.sc-fb-media img{width:100%;height:100%;object-fit:cover;}',
      '.sc-fb-body{padding:12px 14px;display:flex;flex-direction:column;gap:6px;flex:1;}',
      '.sc-fb-title{margin:0;font-size:.92rem;font-weight:730;color:var(--ink,#0f172a);}',
      '.sc-fb-cap{margin:0;font-size:.82rem;color:var(--ink-muted,#475569);line-height:1.5;}',
      '.sc-fb-focus{margin-top:14px;padding:12px 16px;border-radius:10px;background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#e2e8f0);display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;}',
      '.sc-sb-rail{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;position:relative;margin-bottom:18px;}',
      '.sc-sb-node{position:relative;display:flex;flex-direction:column;gap:5px;padding:10px 11px;border-radius:12px;border:1.5px solid var(--border,#e2e8f0);background:#ffffff;cursor:pointer;text-align:left;transition:all .2s ease;}',
      '.sc-sb-node:hover{border-color:var(--border-strong,#cbd5e1);transform:translateY(-1px);box-shadow:var(--shadow-xs);}',
      '.sc-sb-node.is-done{border-color:rgba(15,118,110,.38);background:#f0fdfa;}',
      '.sc-sb-node.is-active{border-color:var(--step-accent,#1d4ed8);background:var(--step-soft,#eff6ff);box-shadow:0 0 0 3px rgba(29,78,216,.14),var(--shadow-sm);transform:translateY(-1px);}',
      '.sc-sb-node.is-upcoming{opacity:.42;border-style:dashed;background:var(--bg-subtle,#f8fafc);}',
      '.sc-sb-node.is-upcoming:hover{opacity:.78;}',
      '.sc-sb-node-top{display:flex;align-items:center;justify-content:space-between;gap:6px;}',
      '.sc-sb-dot{display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;border-radius:999px;font-family:var(--font-mono,monospace);font-size:.72rem;font-weight:800;background:var(--bg-muted,#f1f5f9);color:var(--ink-muted,#475569);flex-shrink:0;}',
      '.sc-sb-node.is-done .sc-sb-dot{background:var(--emerald,#0f766e);color:#fff;}',
      '.sc-sb-node.is-active .sc-sb-dot{background:var(--step-accent,#1d4ed8);color:#fff;}',
      '.sc-sb-star{font-size:.66rem;font-weight:760;padding:2px 7px;border-radius:999px;background:var(--primary-soft,#eff6ff);color:var(--primary,#1d4ed8);white-space:nowrap;}',
      '.sc-sb-node.sc-tone-amber .sc-sb-star{background:var(--amber-soft,#fffbeb);color:#b45309;}',
      '.sc-sb-node.sc-tone-emerald .sc-sb-star{background:var(--emerald-soft,#f0fdfa);color:var(--emerald,#0f766e);}',
      '.sc-sb-node-title{font-size:.8rem;font-weight:740;color:var(--ink,#0f172a);line-height:1.3;}',
      '.sc-sb-bar{height:3px;width:100%;border-radius:999px;background:var(--border,#e2e8f0);overflow:hidden;margin-bottom:16px;}',
      '.sc-sb-bar-fill{height:100%;background:linear-gradient(90deg,#1d4ed8,#0f766e);transition:width .35s cubic-bezier(.22,1,.36,1);}',
      '.sc-sb-stage{background:linear-gradient(180deg,#f8fafc 0%,#ffffff 100%);border:1px solid var(--border,#e2e8f0);border-radius:var(--radius-md,12px);padding:18px 20px;display:flex;flex-direction:column;gap:14px;}',
      '.sc-sb-stack{display:flex;flex-direction:column;gap:16px;}',
      '.sc-sb-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;}',
      '.sc-sb-title{margin:4px 0 3px;font-size:1.08rem;font-weight:780;color:var(--ink,#0f172a);letter-spacing:-.015em;}',
      '.sc-sb-desc{margin:0;font-size:.87rem;color:var(--ink-muted,#475569);line-height:1.55;}',
      '@keyframes scStepIn{from{opacity:0;transform:translateY(10px) scale(.985);}to{opacity:1;transform:none;}}',
      '.sc-sb-item{animation:scStepIn .38s cubic-bezier(.22,1,.36,1) both;animation-delay:var(--d,0ms);}',
      '.sc-sb-card{background:#ffffff;border:1px solid var(--border,#e2e8f0);border-radius:12px;overflow:hidden;display:flex;flex-direction:column;box-shadow:var(--shadow-xs);}',
      '.sc-sb-card.is-crimson{border-color:rgba(220,38,38,.4);}.sc-sb-card.is-amber{border-color:rgba(217,119,6,.45);}.sc-sb-card.is-emerald{border-color:rgba(15,118,110,.45);}.sc-sb-card.is-cobalt{border-color:rgba(29,78,216,.38);}',
      '.sc-sb-media{position:relative;aspect-ratio:4/3;background:#0f172a;overflow:hidden;cursor:zoom-in;}',
      '.sc-sb-media.is-video{cursor:pointer;}',
      '.sc-sb-media img,.sc-sb-video{width:100%;height:100%;object-fit:cover;display:block;transition:transform .25s ease;}',
      '.sc-sb-media:hover img{transform:scale(1.03);}',
      '.sc-sb-loop-pill{position:absolute;right:8px;bottom:8px;z-index:2;display:inline-flex;align-items:center;gap:5px;font-family:var(--font-mono,monospace);font-size:.66rem;font-weight:760;padding:3px 8px;border-radius:999px;background:rgba(15,23,42,.78);color:#f8fafc;backdrop-filter:blur(6px);letter-spacing:.03em;}',
      '.sc-sb-live-dot{width:6px;height:6px;border-radius:999px;background:#34d399;display:inline-block;}',
      '.sc-sb-loop-pill.is-paused .sc-sb-live-dot{background:#94a3b8;}',
      '.sc-sb-dual{display:grid;grid-template-columns:1fr 1fr;gap:4px;aspect-ratio:4/3;background:#ffffff;padding:8px;border-bottom:1px solid var(--border,#e2e8f0);}',
      '.sc-sb-dual-slot{position:relative;display:flex;align-items:center;justify-content:center;background:#f8fafc;border:1px solid var(--border,#e2e8f0);border-radius:8px;overflow:hidden;cursor:zoom-in;padding:4px;}',
      '.sc-sb-dual-slot img{width:100%;height:100%;object-fit:contain;display:block;}',
      '.sc-sb-dual-lbl{position:absolute;bottom:4px;left:50%;transform:translateX(-50%);font-size:.63rem;font-weight:740;padding:1px 6px;border-radius:999px;background:rgba(15,23,42,.78);color:#fff;white-space:nowrap;}',
      '.sc-sb-cap{padding:9px 11px;display:flex;flex-direction:column;gap:3px;}',
      '.sc-sb-cap-title{font-size:.82rem;font-weight:750;color:var(--ink,#0f172a);}',
      '.sc-sb-cap-sub{font-size:.75rem;color:var(--ink-soft,#64748b);line-height:1.4;}',
      '.sc-sb-grid-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;}',
      '.sc-sb-build{display:grid;grid-template-columns:minmax(0,1fr) 24px minmax(0,1fr) 24px minmax(0,1.15fr) 24px minmax(0,1fr);gap:8px;align-items:center;}',
      '.sc-sb-replay{display:grid;grid-template-columns:minmax(0,1fr) 28px minmax(0,1fr) 28px minmax(0,1fr);gap:10px;align-items:center;}',
      '.sc-sb-arr{width:24px;height:24px;border-radius:999px;background:#fff;border:1px solid var(--border-strong,#cbd5e1);color:var(--primary,#1d4ed8);display:flex;align-items:center;justify-content:center;font-weight:800;font-size:.85rem;box-shadow:var(--shadow-xs);margin:0 auto;}',
      '.sc-sb-arr.is-amber{color:#b45309;border-color:#fcd34d;background:#fffbeb;}',
      '.sc-sb-arr.is-emerald{color:#0f766e;border-color:#5eead4;background:#f0fdfa;}',
      '.sc-sb-banner{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;padding:10px 14px;border-radius:10px;border:1px solid var(--border,#e2e8f0);background:#fff;font-size:.82rem;font-weight:660;color:var(--ink,#0f172a);}',
      '.sc-sb-banner.is-amber{background:#fffbeb;border-color:#fcd34d;color:#92400e;}',
      '.sc-sb-banner.is-cobalt{background:#eff6ff;border-color:#bfdbfe;color:#1e40af;}',
      '.sc-sb-gate-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:18px;align-items:center;}',
      '.sc-sb-console{background:linear-gradient(155deg,#0f172a 0%,#1e293b 100%);border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:10px;color:#f8fafc;box-shadow:var(--shadow-sm);}',
      '.sc-sb-led{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 13px;border-radius:9px;background:rgba(16,185,129,.14);border:1px solid rgba(52,211,153,.42);animation:scStepIn .4s ease both;animation-delay:var(--d,0ms);}',
      '.sc-sb-led-name{font-size:.86rem;font-weight:720;color:#ffffff;}.sc-sb-led-sub{font-size:.74rem;color:#cbd5e1;margin-top:2px;}',
      '.sc-sb-led-ok{font-family:var(--font-mono,monospace);font-size:.74rem;font-weight:800;padding:3px 9px;border-radius:999px;background:#10b981;color:#022c22;white-space:nowrap;}',
      '.sc-sb-token{display:flex;align-items:center;justify-content:center;gap:8px;padding:10px 12px;border-radius:9px;background:linear-gradient(90deg,rgba(16,185,129,.25),rgba(29,78,216,.28));border:1px solid rgba(52,211,153,.55);font-size:.82rem;font-weight:750;color:#a7f3d0;animation:scStepIn .42s ease both;animation-delay:420ms;}',
      '.sc-sb-iter-grid{display:grid;grid-template-columns:minmax(0,.9fr) minmax(0,1.65fr);gap:16px;align-items:stretch;}',
      '.sc-sb-iter-strip{display:grid;grid-template-columns:minmax(0,1fr) 20px minmax(0,1fr) 20px minmax(0,1fr);gap:6px;align-items:center;background:#ffffff;border:1px solid var(--border,#e2e8f0);border-radius:12px;padding:12px;}',
      '.sc-sb-chips{display:flex;flex-wrap:wrap;gap:7px;}',
      '.sc-sb-chip{font-size:.75rem;font-weight:680;padding:4px 10px;border-radius:999px;background:#ffffff;border:1px solid var(--border-strong,#cbd5e1);color:var(--ink,#0f172a);font-family:var(--font-mono,monospace);}',
      '.sc-vid-wrap{display:flex;flex-direction:column;gap:14px;}',
      '.sc-vid-frame{position:relative;width:100%;aspect-ratio:16/9;background:#0f172a;border-radius:var(--radius-md,12px);overflow:hidden;border:1px solid var(--border,#e2e8f0);box-shadow:var(--shadow-sm);}',
      '.sc-vid-el{width:100%;height:100%;display:block;object-fit:contain;background:#0f172a;}',
      '.sc-vid-chapters{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;}',
      '.sc-vid-ch{text-align:left;background:var(--bg-surface,#fff);border:1.5px solid var(--border,#e2e8f0);border-top:3px solid var(--step-accent,var(--primary));border-radius:10px;padding:10px 12px;cursor:pointer;transition:all .16s ease;display:flex;flex-direction:column;gap:5px;}',
      '.sc-vid-ch:hover{border-color:var(--border-strong,#cbd5e1);border-top-color:var(--step-accent,var(--primary));background:var(--bg-subtle,#f8fafc);}',
      '.sc-vid-ch.is-active{background:var(--step-soft,var(--primary-soft));border-color:var(--step-accent,var(--primary));box-shadow:var(--shadow-xs);}',
      '.sc-vid-ch-top{display:flex;align-items:center;justify-content:space-between;gap:6px;font-family:var(--font-mono,monospace);font-size:.72rem;color:var(--ink-soft,#64748b);}',
      '.sc-vid-ch-title{font-size:.83rem;font-weight:720;color:var(--ink,#0f172a);line-height:1.32;}',
      '.sc-vid-callout{padding:14px 16px;border-radius:10px;background:var(--bg-subtle,#f8fafc);border:1px solid var(--border,#e2e8f0);border-left:4px solid var(--step-accent,var(--primary));display:flex;flex-direction:column;gap:5px;}',
      '.sc-vid-callout-top{display:flex;flex-wrap:wrap;align-items:center;gap:8px;}',
      '.sc-vid-callout-title{margin:0;font-size:.95rem;font-weight:740;color:var(--ink,#0f172a);}',
      '.sc-vid-callout-cap{margin:0;font-size:.86rem;color:var(--ink-muted,#475569);line-height:1.58;}',
      '@media(prefers-reduced-motion:reduce){.sc-sb-item,.sc-sb-led,.sc-sb-token{animation:none !important;}}',
      '@media(max-width:980px){.sc-vid-chapters{grid-template-columns:repeat(2,minmax(0,1fr));}.sc-sb-rail{grid-template-columns:repeat(3,minmax(0,1fr));}.sc-sb-build{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}.sc-sb-build .sc-sb-arr{display:none;}.sc-sb-iter-grid{grid-template-columns:1fr;}}',
      '@media(max-width:860px){.sc-gate-grid{grid-template-columns:1fr;}.sc-fb-grid{grid-template-columns:1fr;}.sc-sb-gate-grid{grid-template-columns:1fr;}.sc-sb-replay{grid-template-columns:1fr;gap:10px;}.sc-sb-replay .sc-sb-arr{transform:rotate(90deg);}.sc-sb-iter-strip{grid-template-columns:1fr;gap:10px;}.sc-sb-iter-strip .sc-sb-arr{transform:rotate(90deg);}}',
      '@media(max-width:600px){.sc-sb-rail{grid-template-columns:repeat(2,minmax(0,1fr));}.sc-sb-grid-3{grid-template-columns:1fr;}.sc-sb-build{grid-template-columns:1fr;}.sc-sb-stage{padding:14px;}.sc-vid-chapters{grid-template-columns:1fr;}}'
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
        '<div class="sc-align-foot">' +
          '<p class="sc-align-caption">' + esc(t(cur.caption)) + '</p>' +
          '<span class="sc-align-hint">' + esc(ui('dragHint')) + '</span>' +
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

  function stopAutoplay() {
    if (state.playTimer) {
      clearInterval(state.playTimer);
      state.playTimer = null;
    }
    state.playing = false;
  }

  function startAutoplay() {
    stopAutoplay();
    state.playing = true;
    state.playTimer = setInterval(function () {
      var data = window.STAGECRAFT_DATA;
      if (!data || !data.rehearsalDemo || state.rehMode !== 'gate') {
        stopAutoplay();
        return;
      }
      var steps = data.rehearsalDemo.gate.steps || [];
      if (!steps.length) return;
      state.gateIdx = (state.gateIdx + 1) % steps.length;
      renderRehearsal();
    }, 2800);
  }

  function renderRehearsal() {
    var root = document.getElementById('demo-rehearsal');
    var data = window.STAGECRAFT_DATA;
    if (!root || !data || !data.rehearsalDemo) return;

    var demo = data.rehearsalDemo;
    var isGate = state.rehMode === 'gate';
    var section = isGate ? demo.gate : demo.feedback;
    var steps = section.steps || [];
    if (!steps.length) return;

    var controlsHtml = isGate
      ? '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
          '<button type="button" class="sc-btn-sm' + (state.playing ? ' is-active' : '') + '" data-reh-play>' +
            (state.playing
              ? '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>'
              : '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>') +
            '<span>' + esc(state.playing ? ui('pause') : ui('play')) + '</span>' +
          '</button>' +
          '<button type="button" class="sc-btn-sm" data-reh-step="-1" aria-label="' + esc(ui('prev')) + '">← ' + esc(ui('prev')) + '</button>' +
          '<button type="button" class="sc-btn-sm" data-reh-step="1" aria-label="' + esc(ui('next')) + '">' + esc(ui('next')) + ' →</button>' +
        '</div>'
      : '';

    var bodyHtml = '';
    if (isGate) {
      if (state.gateIdx >= steps.length) state.gateIdx = 0;
      var cur = steps[state.gateIdx];
      var tone = cur.tone || 'cobalt';
      var listHtml = steps.map(function (st, idx) {
        var active = idx === state.gateIdx;
        var stTone = st.tone || 'cobalt';
        return (
          '<button type="button" class="sc-step-btn sc-tone-' + esc(stTone) + (active ? ' is-active' : '') + '" data-gate-idx="' + idx + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
            '<div class="sc-step-row">' +
              '<span class="sc-tone-badge sc-soft-' + esc(stTone) + '">' + esc(t(st.badge)) + '</span>' +
              '<span style="font-family:var(--font-mono,monospace);font-size:.74rem;color:var(--ink-soft,#64748b);">0' + st.stepNum + '</span>' +
            '</div>' +
            '<div class="sc-step-name">' + esc(t(st.title)) + '</div>' +
            '<div class="sc-step-mini">' + esc(t(st.caption)) + '</div>' +
          '</button>'
        );
      }).join('');

      bodyHtml =
        '<div class="sc-gate-grid">' +
          '<div class="sc-stage-card">' +
            '<div class="sc-stage-media zoomable" tabindex="0" role="button" data-lightbox-src="' + esc(cur.image) + '" data-lightbox-caption="' + esc(t(cur.title) + ' — ' + t(cur.caption)) + '">' +
              '<img src="' + esc(cur.image) + '" alt="' + esc(t(cur.title)) + '" />' +
              '<span class="sc-stage-topbadge sc-badge-' + esc(tone) + '">' + esc(t(cur.badge)) + '</span>' +
              '<span class="sc-stage-counter">' + esc(ui('stepOf')) + ' ' + cur.stepNum + ' / ' + steps.length + '</span>' +
              '<span class="zoom-pill">' + esc(ui('clickZoom')) + '</span>' +
            '</div>' +
            '<div class="sc-stage-body">' +
              '<h3 class="sc-stage-title">' + esc(t(cur.title)) + '</h3>' +
              '<p class="sc-stage-desc">' + esc(t(cur.caption)) + '</p>' +
            '</div>' +
          '</div>' +
          '<div class="sc-step-list" role="list">' + listHtml + '</div>' +
        '</div>';
    } else {
      if (state.fbIdx >= steps.length) state.fbIdx = 0;
      var activeFb = steps[state.fbIdx];
      var cardsHtml = steps.map(function (st, idx) {
        var active = idx === state.fbIdx;
        var stTone = st.tone || 'cobalt';
        return (
          '<article class="sc-fb-card sc-tone-' + esc(stTone) + (active ? ' is-active' : '') + '" data-fb-idx="' + idx + '">' +
            '<div class="sc-fb-media zoomable" tabindex="0" role="button" data-lightbox-src="' + esc(st.image) + '" data-lightbox-caption="' + esc(t(st.title) + ' — ' + t(st.caption)) + '">' +
              '<img src="' + esc(st.image) + '" alt="' + esc(t(st.title)) + '" />' +
              '<span class="sc-stage-topbadge sc-badge-' + esc(stTone) + '">' + esc(t(st.badge)) + '</span>' +
              '<span class="zoom-pill">' + esc(ui('clickZoom')) + '</span>' +
            '</div>' +
            '<div class="sc-fb-body">' +
              '<h4 class="sc-fb-title">' + esc(t(st.title)) + '</h4>' +
              '<p class="sc-fb-cap">' + esc(t(st.caption)) + '</p>' +
            '</div>' +
          '</article>'
        );
      }).join('');

      bodyHtml =
        '<div class="sc-fb-grid">' + cardsHtml + '</div>' +
        '<div class="sc-fb-focus">' +
          '<div>' +
            '<span class="sc-tone-badge sc-soft-' + esc(activeFb.tone || 'cobalt') + '" style="margin-right:8px;">' + esc(t(activeFb.badge)) + '</span>' +
            '<strong style="font-size:.9rem;color:var(--ink,#0f172a);">' + esc(t(activeFb.title)) + '</strong>' +
            '<p style="margin:4px 0 0;font-size:.84rem;color:var(--ink-muted,#475569);">' + esc(t(activeFb.caption)) + '</p>' +
          '</div>' +
        '</div>';
    }

    root.innerHTML =
      '<div class="sc-toolbar">' +
        '<div class="sc-pill-group" role="tablist" aria-label="Rehearsal demo mode">' +
          '<button type="button" class="sc-pill' + (isGate ? ' is-active' : '') + '" role="tab" aria-selected="' + (isGate ? 'true' : 'false') + '" data-reh-mode="gate">' + esc(ui('modeGate')) + '</button>' +
          '<button type="button" class="sc-pill' + (!isGate ? ' is-active' : '') + '" role="tab" aria-selected="' + (!isGate ? 'true' : 'false') + '" data-reh-mode="feedback">' + esc(ui('modeFeedback')) + '</button>' +
        '</div>' +
        controlsHtml +
      '</div>' +
      '<p class="sc-reh-sub">' + esc(t(section.subtitle)) + '</p>' +
      bodyHtml;

    root.querySelectorAll('[data-reh-mode]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var mode = btn.getAttribute('data-reh-mode');
        if (mode !== state.rehMode) {
          stopAutoplay();
          state.rehMode = mode;
          renderRehearsal();
        }
      });
    });

    var playBtn = root.querySelector('[data-reh-play]');
    if (playBtn) {
      playBtn.addEventListener('click', function () {
        if (state.playing) { stopAutoplay(); renderRehearsal(); }
        else { startAutoplay(); renderRehearsal(); }
      });
    }

    root.querySelectorAll('[data-reh-step]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        stopAutoplay();
        var delta = Number(btn.getAttribute('data-reh-step')) || 0;
        var len = (demo.gate.steps || []).length || 1;
        state.gateIdx = (state.gateIdx + delta + len) % len;
        renderRehearsal();
      });
    });

    root.querySelectorAll('[data-gate-idx]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        stopAutoplay();
        state.gateIdx = Number(btn.getAttribute('data-gate-idx')) || 0;
        renderRehearsal();
      });
    });

    root.querySelectorAll('[data-fb-idx]').forEach(function (card) {
      card.addEventListener('click', function (e) {
        if (e.target.closest('[data-lightbox-src]')) return;
        state.fbIdx = Number(card.getAttribute('data-fb-idx')) || 0;
        renderRehearsal();
      });
    });
  }

  var STORY_STEPS = [
    {
      id: 'observe', num: '01', tone: 'cobalt',
      railTitle: { en: 'Multi-View Obs', zh: '多视角观测' },
      badge: { en: 'Step 01 · Input', zh: '第 01 步 · 输入观测' },
      title: { en: 'Multi-View RGB Observation', zh: '多视角 RGB 观测采集' },
      desc: {
        en: 'Calibrated head and dual-wrist RGB cameras plus live robot joint state—zero simulator ground-truth depth required.',
        zh: '仅使用标定头部与双腕 RGB 相机及当前机器人关节状态，无需任何仿真器真实深度真值。'
      },
      chips: { en: ['Calibrated RGB Only', 'No Ground-Truth Depth', 'Live Joint State'], zh: ['纯标定 RGB 输入', '无需深度真值', '实时关节状态'] }
    },
    {
      id: 'build', num: '02', tone: 'cobalt', pillar: { en: '★ Pillar 1', zh: '★ 亮点 1' },
      railTitle: { en: 'Build 3D Sim', zh: '构建 3D 仿真' },
      badge: { en: '★ Core Pillar 1 · Sim Construction', zh: '★ 核心亮点 1 · 构建可编辑 3D 仿真' },
      title: { en: 'Build the Editable, Articulated 3D Simulation', zh: '构建可编辑的含关节 3D 物理仿真' },
      desc: {
        en: 'From multi-view RGB, StageCraft segments objects, lifts metric depth with Depth Anything 3, reconstructs articulated meshes and joints, and assembles a resettable PhysX sandbox.',
        zh: '从多视角 RGB 出发，经物体分割与 Depth Anything 3 估计深度，自动重建三维网格与活动关节，组装出可编辑、可重置的 PhysX 物理沙箱。'
      },
      chips: { en: ['RGB-only via Depth Anything 3', 'Editable OpenUSD Assets & Joints', 'Resettable Isaac Sim Physics'], zh: ['DA3 单目深度重建', '可编辑 OpenUSD 资产与关节', '可重置 Isaac Sim 物理引擎'] }
    },
    {
      id: 'replay', num: '03', tone: 'amber', pillar: { en: '★ Pillar 2', zh: '★ 亮点 2' },
      railTitle: { en: 'In-Sim Replay', zh: '仿真内 Replay' },
      badge: { en: '★ Core Pillar 2 · In-Sim Replay', zh: '★ 核心亮点 2 · 仿真内 Replay 与试错修正' },
      title: { en: 'Replay, Catch Failures & Revise Inside Simulation', zh: '在仿真沙箱内 Replay 预演、拦截失败并零代价修正' },
      desc: {
        en: 'Every candidate trajectory replays inside the sandbox first: failed grasps are caught immediately and reset at zero physical cost until a revised rollout succeeds cleanly.',
        zh: '每条候选轨迹均先在仿真沙箱中 Replay 试跑：滑落或碰撞会被即时拦截并零物理代价瞬时复位，直至修正后的轨迹稳妥成功。'
      },
      chips: { en: ['61.6% control steps in sandbox', '-55.7% fewer direct arm moves', 'Zero physical risk on failed trials'], zh: ['61.6% 控制步发生于沙箱', '直接移动指令减少 55.7%', '失败试错零实体风险'] }
    },
    {
      id: 'gate', num: '04', tone: 'emerald',
      railTitle: { en: 'Tri-Gate Check', zh: '三重门控核验' },
      badge: { en: 'Step 04 · Safety Gate', zh: '第 04 步 · 安全门控' },
      title: { en: 'Tri-Gate Safety Verification', zh: '三重安全门控顺序核验' },
      desc: {
        en: 'Only trajectories passing scoped task review, observation freshness sync, and joint velocity limits unlock the single-use execution token.',
        zh: '仅当轨迹依次通过任务结果审查、观测新鲜度同步与关节速度上限检验，才会解锁单次实体执行许可。'
      },
      chips: { en: ['Scoped Task Review', 'Observation Freshness', 'Velocity Limit Guard'], zh: ['任务范围审查', '观测新鲜度核验', '机械臂速度护栏'] }
    },
    {
      id: 'iterate', num: '05', tone: 'emerald', pillar: { en: '★ Iterate', zh: '★ 闭环迭代' },
      railTitle: { en: 'Execute & Update', zh: '执行与迭代更新' },
      badge: { en: '★ Closed-Loop Iteration', zh: '★ 真机受控执行与闭环迭代更新' },
      title: { en: 'Guarded Real Execution & Iterative Scene Update', zh: '真机受控执行并闭环迭代精修 3D 场景' },
      desc: {
        en: 'The robot executes the verified segment safely. Fresh close-range wrist observations catch any pose drift and update the Step 02 sandbox for the next cycle while verified skills enter the reusable pool.',
        zh: '实体机器人安全复现已验证动作；执行后的近距腕部观测即时捕捉微小位姿偏差，回流更新第 02 步仿真沙箱，同时将已验证资产与技能沉淀至复用库。'
      },
      chips: { en: ['Verified Real Dispatch', 'Wrist-Feedback Pose Refine', 'Reusable Asset & Skill Pool'], zh: ['受保护真机执行', '腕部观测位姿纠偏', '资产与技能复用库'] }
    }
  ];

  function stopArchPlay() {
    if (state.archTimer) { clearInterval(state.archTimer); state.archTimer = null; }
    state.archPlaying = false;
  }

  function startArchPlay() {
    stopArchPlay();
    state.sbShowAll = false;
    state.archPlaying = true;
    state.archTimer = setInterval(function () {
      if (state.sbStep < STORY_STEPS.length - 1) {
        state.sbStep += 1;
        initInteractiveArchitecture();
      } else {
        stopArchPlay();
        initInteractiveArchitecture();
      }
    }, 3400);
  }

  function sbCard(img, badge, badgeTone, title, sub, delayMs, cardTone) {
    var bHtml = badge ? '<span class="sc-stage-topbadge sc-badge-' + esc(badgeTone || 'cobalt') + '">' + esc(badge) + '</span>' : '';
    return (
      '<div class="sc-sb-card sc-sb-item' + (cardTone ? ' is-' + esc(cardTone) : '') + '" style="--d:' + delayMs + 'ms;">' +
        '<div class="sc-sb-media zoomable" tabindex="0" role="button" data-lightbox-src="' + esc(img) + '" data-lightbox-caption="' + esc(title + (sub ? ' — ' + sub : '')) + '">' +
          '<img src="' + esc(img) + '" alt="' + esc(title) + '" />' +
          bHtml +
          '<span class="zoom-pill">' + esc(ui('clickZoom')) + '</span>' +
        '</div>' +
        '<div class="sc-sb-cap"><div class="sc-sb-cap-title">' + esc(title) + '</div>' + (sub ? '<div class="sc-sb-cap-sub">' + esc(sub) + '</div>' : '') + '</div>' +
      '</div>'
    );
  }

  function sbVideoCard(videoSrc, posterImg, badge, badgeTone, title, sub, delayMs, cardTone) {
    var zh = state.lang === 'zh';
    var bHtml = badge ? '<span class="sc-stage-topbadge sc-badge-' + esc(badgeTone || 'cobalt') + '">' + esc(badge) + '</span>' : '';
    var loopLbl = zh ? '循环播放' : 'LOOP';
    return (
      '<div class="sc-sb-card sc-sb-item' + (cardTone ? ' is-' + esc(cardTone) : '') + '" style="--d:' + delayMs + 'ms;">' +
        '<div class="sc-sb-media is-video" data-sb-vid-toggle tabindex="0" role="button" aria-label="' + esc(title) + '">' +
          '<video class="sc-sb-video" autoplay loop muted playsinline preload="auto" poster="' + esc(posterImg) + '">' +
            '<source src="' + esc(videoSrc) + '" type="video/mp4" />' +
          '</video>' +
          bHtml +
          '<span class="sc-sb-loop-pill" data-sb-loop-pill><span class="sc-sb-live-dot" aria-hidden="true"></span><span data-sb-loop-txt>' + esc(loopLbl) + '</span></span>' +
        '</div>' +
        '<div class="sc-sb-cap"><div class="sc-sb-cap-title">' + esc(title) + '</div>' + (sub ? '<div class="sc-sb-cap-sub">' + esc(sub) + '</div>' : '') + '</div>' +
      '</div>'
    );
  }

  function renderStoryVisuals(step) {
    var zh = state.lang === 'zh';
    var shieldSvg = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg>';
    var loopSvg = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>';

    if (step.id === 'observe') {
      return '<div class="sc-sb-grid-3">' +
        sbCard('assets/scene-construction/source-head.jpg', zh ? '相机 1' : 'Cam 1', 'cobalt', zh ? '头部全局 RGB' : 'Head Overview RGB', zh ? '桌面布局与物体全局位置' : 'Tabletop layout & global context', 0, 'cobalt') +
        sbCard('assets/scene-construction/source-left.jpg', zh ? '相机 2' : 'Cam 2', 'cobalt', zh ? '左腕近景 RGB' : 'Left Wrist RGB', zh ? '左手夹爪近距几何细节' : 'Close-range left gripper view', 130, 'cobalt') +
        sbCard('assets/scene-construction/source-right.jpg', zh ? '相机 3' : 'Cam 3', 'cobalt', zh ? '右腕近景 RGB' : 'Right Wrist RGB', zh ? '右手夹爪近距几何细节' : 'Close-range right gripper view', 260, 'cobalt') +
      '</div>';
    }

    if (step.id === 'build') {
      var meshCard =
        '<div class="sc-sb-card sc-sb-item is-cobalt" style="--d:260ms;">' +
          '<div class="sc-sb-dual">' +
            '<div class="sc-sb-dual-slot zoomable" tabindex="0" role="button" data-lightbox-src="assets/scene-construction/egg-holder-geometry.svg" data-lightbox-caption="' + esc(zh ? '三维物体几何网格重建' : '3D Object Geometry Mesh') + '">' +
              '<img src="assets/scene-construction/egg-holder-geometry.svg" alt="' + esc(zh ? '3D 网格' : '3D Mesh') + '" />' +
              '<span class="sc-sb-dual-lbl">' + esc(zh ? '3D 网格' : '3D Mesh') + '</span>' +
            '</div>' +
            '<div class="sc-sb-dual-slot zoomable" tabindex="0" role="button" data-lightbox-src="assets/scene-construction/egg-holder-joints.svg" data-lightbox-caption="' + esc(zh ? '可动铰链与关节结构' : 'Articulated Joints & Axes') + '">' +
              '<img src="assets/scene-construction/egg-holder-joints.svg" alt="' + esc(zh ? '活动关节' : 'Joints') + '" />' +
              '<span class="sc-sb-dual-lbl">' + esc(zh ? '活动关节' : 'Joints') + '</span>' +
            '</div>' +
          '</div>' +
          '<div class="sc-sb-cap"><div class="sc-sb-cap-title">' + esc(zh ? '3. 三维网格与活动关节' : '3. 3D Mesh & Articulated Joints') + '</div><div class="sc-sb-cap-sub">' + esc(zh ? '可编辑刚体外形与铰链轴' : 'Editable rigid parts & hinge axes') + '</div></div>' +
        '</div>';

      return '<div class="sc-sb-build">' +
        sbCard('assets/scene-construction/source-head.jpg', '1', 'cobalt', zh ? '1. 多视角 RGB' : '1. Multi-View RGB', zh ? '标定真实相机输入' : 'Calibrated RGB input', 0) +
        '<div class="sc-sb-arr sc-sb-item" style="--d:90ms;">→</div>' +
        sbCard('assets/scene-construction/object-masks.jpg', '2', 'cobalt', zh ? '2. 掩码 + DA3 深度' : '2. Masks + DA3 Depth', zh ? '实例分割与单目度量深度' : 'Object masks & metric depth', 130) +
        '<div class="sc-sb-arr sc-sb-item" style="--d:220ms;">→</div>' +
        meshCard +
        '<div class="sc-sb-arr sc-sb-item" style="--d:350ms;">→</div>' +
        sbVideoCard('assets/arch-clips/sim-sandbox.mp4', 'assets/scene-construction/isaac-scene.jpg', '4', 'emerald', zh ? '4. 物理仿真沙箱' : '4. Physics-Ready Sandbox', zh ? '可直接预演的 Isaac Sim 场景' : 'Editable Isaac Sim scene', 390, 'emerald') +
      '</div>';
    }

    if (step.id === 'replay') {
      return (
        '<div class="sc-sb-replay">' +
          sbVideoCard('assets/arch-clips/replay-failed.mp4', 'assets/rehearsal-grid/stack-bowls-failed.jpg', zh ? '拦截滑落 ✕' : 'Drop Caught ✕', 'crimson', zh ? '1. 初次 Replay · 暴露滑落' : '1. Trial 1 Replay · Drop Caught', zh ? '长距离搬运在仿真内滑落' : 'Long transit slips inside PhysX', 0, 'crimson') +
          '<div class="sc-sb-arr is-amber sc-sb-item" style="--d:110ms;">↺</div>' +
          sbCard('assets/rehearsal-grid/stack-bowls-reset.jpg', zh ? '瞬时复位 ↺' : 'Instant Reset ↺', 'amber', zh ? '2. 零代价沙箱瞬时复位' : '2. Zero-Cost Instant Reset', zh ? '恢复初始状态并缩短路径' : 'Restore saved state & revise plan', 150, 'amber') +
          '<div class="sc-sb-arr is-emerald sc-sb-item" style="--d:260ms;">→</div>' +
          sbVideoCard('assets/arch-clips/replay-passed.mp4', 'assets/rehearsal-grid/stack-bowls-passed.jpg', zh ? '预演通过 ✓' : 'Stable Pass ✓', 'emerald', zh ? '3. 修正后 Replay · 稳妥通过' : '3. Revised Replay · Stable Grasp', zh ? '修正轨迹稳妥悬停对齐' : 'Revised motion holds stably', 300, 'emerald') +
        '</div>' +
        '<div class="sc-sb-banner is-amber sc-sb-item" style="--d:380ms;">' +
          '<span style="display:inline-flex;align-items:center;gap:7px;">' + shieldSvg + '<span>' + esc(ui('sbShield')) + '</span></span>' +
          '<span style="font-size:.78rem;opacity:.9;">' + esc(zh ? '失败试错全部留在沙箱内完成，仅放行验证通过的动作' : 'All trial-and-error stays in simulation until a rollout passes cleanly') + '</span>' +
        '</div>'
      );
    }

    if (step.id === 'gate') {
      return '<div class="sc-sb-gate-grid">' +
        sbVideoCard('assets/arch-clips/replay-passed.mp4', 'assets/rehearsal-grid/stack-bowls-passed.jpg', zh ? '待放行轨迹' : 'Verified Replay', 'emerald', zh ? '沙箱预演通过的候选轨迹' : 'Candidate Trajectory Ready for Gate', zh ? '进入真机前的最后一道安全护栏' : 'Final safety check before real dispatch', 0, 'emerald') +
        '<div class="sc-sb-console">' +
          '<div class="sc-sb-led" style="--d:80ms;"><div><div class="sc-sb-led-name">' + esc(zh ? '01 · 任务结果审查' : '01 · Task Review') + '</div><div class="sc-sb-led-sub">' + esc(zh ? '确认预演无掉落、无碰撞且达到子目标' : 'Confirms clean grasp, no collision, subgoal met') + '</div></div><span class="sc-sb-led-ok">PASS ✓</span></div>' +
          '<div class="sc-sb-led" style="--d:210ms;"><div><div class="sc-sb-led-name">' + esc(zh ? '02 · 观测新鲜度同步' : '02 · Observation Freshness') + '</div><div class="sc-sb-led-sub">' + esc(zh ? '核验候选轨迹与最新真实观测严格匹配' : 'Verifies trajectory matches latest real observation') + '</div></div><span class="sc-sb-led-ok">SYNC ✓</span></div>' +
          '<div class="sc-sb-led" style="--d:340ms;"><div><div class="sc-sb-led-name">' + esc(zh ? '03 · 关节速度上限护栏' : '03 · Velocity Limit Guard') + '</div><div class="sc-sb-led-sub">' + esc(zh ? '机械臂与夹爪指令满足安全速率限制' : 'Enforces safe arm and gripper motion limits') + '</div></div><span class="sc-sb-led-ok">SAFE ✓</span></div>' +
          '<div class="sc-sb-token">' + shieldSvg + '<span>' + esc(ui('sbTokenOk')) + ' ✓</span></div>' +
        '</div>' +
      '</div>';
    }

    return (
      '<div class="sc-sb-iter-grid">' +
        sbVideoCard('assets/arch-clips/real-execution.mp4', 'assets/rehearsal-grid/stack-bowls-source.jpg', zh ? '真机执行' : 'Real Robot', 'emerald', zh ? '受保护实体机器人执行' : 'Guarded Real Execution', zh ? '直接复现沙箱已验证动作' : 'Reproduces verified motion on hardware', 0, 'emerald') +
        '<div class="sc-sb-iter-strip sc-sb-item" style="--d:140ms;">' +
          sbCard('assets/iterative-scene/bowls-sim-k.jpg', zh ? '原仿真' : 'Prior Sim', 'cobalt', zh ? '规划视角' : 'Planned in Sim', '', 160) +
          '<div class="sc-sb-arr">→</div>' +
          sbCard('assets/iterative-scene/bowls-obs.jpg', zh ? '发现偏差' : 'Drift Caught', 'amber', zh ? '真实腕部观测' : 'Real Wrist Obs', '', 260, 'amber') +
          '<div class="sc-sb-arr is-emerald">→</div>' +
          sbCard('assets/iterative-scene/bowls-sim-next.jpg', zh ? '纠偏更新' : 'Re-Aligned', 'emerald', zh ? '更新后仿真' : 'Updated Sim', '', 360, 'emerald') +
        '</div>' +
      '</div>' +
      '<div class="sc-sb-banner is-cobalt sc-sb-item" style="--d:420ms;">' +
        '<span style="display:inline-flex;align-items:center;gap:8px;">' + loopSvg + '<span>' + esc(zh ? '闭环回流更新第 02 步仿真沙箱，并将已验证技能沉淀至复用库' : 'Updates Step 02 Sandbox for the next subgoal · Promotes verified skills to Pool') + '</span></span>' +
        '<button type="button" class="sc-btn-sm" data-sb-jump="1">' + esc(ui('sbJump2')) + ' ↺</button>' +
      '</div>'
    );
  }

  function renderStoryStageCard(step) {
    var chips = (step.chips && (step.chips[state.lang] || step.chips.en)) || [];
    var chipsHtml = chips.map(function (c) { return '<span class="sc-sb-chip">' + esc(c) + '</span>'; }).join('');
    return (
      '<section class="sc-sb-stage">' +
        '<div class="sc-sb-head">' +
          '<div>' +
            '<span class="sc-tone-badge sc-soft-' + esc(step.tone) + '">' + esc(t(step.badge)) + '</span>' +
            '<h3 class="sc-sb-title">' + esc(t(step.title)) + '</h3>' +
            '<p class="sc-sb-desc">' + esc(t(step.desc)) + '</p>' +
          '</div>' +
        '</div>' +
        renderStoryVisuals(step) +
        '<div class="sc-sb-chips">' + chipsHtml + '</div>' +
      '</section>'
    );
  }

  function initInteractiveArchitecture() {
    var root = document.getElementById('method-interactive');
    if (!root) return;

    var len = STORY_STEPS.length;
    if (state.sbStep < 0 || state.sbStep >= len) state.sbStep = 0;
    var showAll = !!state.sbShowAll;
    var pct = showAll ? 100 : Math.round(((state.sbStep + 1) / len) * 100);

    var railHtml = STORY_STEPS.map(function (st, idx) {
      var cls = 'sc-sb-node sc-tone-' + st.tone;
      var dotTxt = st.num;
      if (showAll || idx < state.sbStep) {
        cls += showAll ? ' is-done' : ' is-done';
        dotTxt = '✓';
      } else if (idx === state.sbStep) {
        cls += ' is-active';
      } else {
        cls += ' is-upcoming';
      }
      var starHtml = st.pillar ? '<span class="sc-sb-star">' + esc(t(st.pillar)) + '</span>' : '';
      return (
        '<button type="button" class="' + cls + '" data-sb-step="' + idx + '" aria-pressed="' + (!showAll && idx === state.sbStep ? 'true' : 'false') + '">' +
          '<div class="sc-sb-node-top"><span class="sc-sb-dot">' + dotTxt + '</span>' + starHtml + '</div>' +
          '<div class="sc-sb-node-title">' + esc(t(st.railTitle)) + '</div>' +
        '</button>'
      );
    }).join('');

    var bodyHtml = showAll
      ? '<div class="sc-sb-stack">' + STORY_STEPS.map(renderStoryStageCard).join('') + '</div>'
      : renderStoryStageCard(STORY_STEPS[state.sbStep]);

    root.innerHTML =
      '<div class="sc-toolbar">' +
        '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
          '<button type="button" class="sc-btn-sm' + (state.archPlaying ? ' is-active' : '') + '" data-sb-play>' +
            (state.archPlaying
              ? '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>'
              : '<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>') +
            '<span>' + esc(state.archPlaying ? ui('sbPause') : ui('sbPlay')) + '</span>' +
          '</button>' +
          '<button type="button" class="sc-btn-sm" data-sb-replay>↺ ' + esc(ui('sbReplay')) + '</button>' +
          '<button type="button" class="sc-btn-sm" data-sb-delta="-1" ' + (!showAll && state.sbStep === 0 ? 'disabled style="opacity:.45;cursor:not-allowed;"' : '') + '>← ' + esc(ui('prev')) + '</button>' +
          '<button type="button" class="sc-btn-sm" data-sb-delta="1" ' + (!showAll && state.sbStep === len - 1 ? 'disabled style="opacity:.45;cursor:not-allowed;"' : '') + '>' + esc(ui('next')) + ' →</button>' +
        '</div>' +
        '<button type="button" class="sc-btn-sm' + (showAll ? ' is-active' : '') + '" data-sb-all>' + esc(showAll ? ui('sbStepMode') : ui('sbShowAll')) + '</button>' +
      '</div>' +
      '<div class="sc-sb-rail" role="tablist" aria-label="Sequential architecture steps">' + railHtml + '</div>' +
      '<div class="sc-sb-bar" aria-hidden="true"><div class="sc-sb-bar-fill" style="width:' + pct + '%;"></div></div>' +
      bodyHtml;

    var playBtn = root.querySelector('[data-sb-play]');
    if (playBtn) {
      playBtn.addEventListener('click', function () {
        if (state.archPlaying) { stopArchPlay(); initInteractiveArchitecture(); }
        else {
          if (state.sbStep >= len - 1) state.sbStep = 0;
          startArchPlay();
          initInteractiveArchitecture();
        }
      });
    }
    var replayBtn = root.querySelector('[data-sb-replay]');
    if (replayBtn) {
      replayBtn.addEventListener('click', function () {
        state.sbStep = 0;
        state.sbShowAll = false;
        startArchPlay();
        initInteractiveArchitecture();
      });
    }
    var allBtn = root.querySelector('[data-sb-all]');
    if (allBtn) {
      allBtn.addEventListener('click', function () {
        stopArchPlay();
        state.sbShowAll = !state.sbShowAll;
        initInteractiveArchitecture();
      });
    }
    root.querySelectorAll('[data-sb-delta]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        stopArchPlay();
        state.sbShowAll = false;
        var d = Number(btn.getAttribute('data-sb-delta')) || 0;
        state.sbStep = Math.max(0, Math.min(len - 1, state.sbStep + d));
        initInteractiveArchitecture();
      });
    });
    root.querySelectorAll('[data-sb-step]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        stopArchPlay();
        state.sbShowAll = false;
        state.sbStep = Number(btn.getAttribute('data-sb-step')) || 0;
        initInteractiveArchitecture();
      });
    });
    root.querySelectorAll('[data-sb-jump]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        stopArchPlay();
        state.sbShowAll = false;
        state.sbStep = Number(btn.getAttribute('data-sb-jump')) || 1;
        initInteractiveArchitecture();
      });
    });

    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var zhNow = state.lang === 'zh';
    root.querySelectorAll('[data-sb-vid-toggle]').forEach(function (box) {
      var v = box.querySelector('video');
      var pill = box.querySelector('[data-sb-loop-pill]');
      var txt = box.querySelector('[data-sb-loop-txt]');
      if (!v) return;
      var syncPill = function () {
        if (!pill || !txt) return;
        pill.classList.toggle('is-paused', v.paused);
        txt.textContent = v.paused ? (zhNow ? '已暂停' : 'PAUSED') : (zhNow ? '循环播放' : 'LOOP');
      };
      v.muted = true;
      if (reduceMotion) {
        v.pause();
        syncPill();
      } else {
        var pr = v.play && v.play();
        if (pr && typeof pr.then === 'function') pr.then(syncPill).catch(syncPill);
      }
      var toggle = function () {
        if (v.paused) {
          v.muted = true;
          var p = v.play && v.play();
          if (p && typeof p.then === 'function') p.then(syncPill).catch(syncPill);
          else syncPill();
        } else {
          v.pause();
          syncPill();
        }
      };
      box.addEventListener('click', toggle);
      box.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
      });
    });
  }

  function fmtSec(sec) {
    var s = Math.max(0, Math.floor(Number(sec) || 0));
    var m = Math.floor(s / 60);
    var r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }

  function updateVideoChapterUI(root, ev) {
    if (!root || !ev || !Array.isArray(ev.chapters) || !ev.chapters.length) return;
    var chapters = ev.chapters;
    if (state.videoChapterIdx >= chapters.length) state.videoChapterIdx = 0;
    var cur = chapters[state.videoChapterIdx];
    var tone = cur.tone || 'cobalt';

    var spdLbl = root.querySelector('[data-vid-speed-lbl]');
    if (spdLbl) spdLbl.textContent = ui('vidSpeed');
    var hintEl = root.querySelector('[data-vid-hint]');
    if (hintEl) hintEl.textContent = ui('vidJumpHint');

    root.querySelectorAll('[data-vid-ch]').forEach(function (btn) {
      var idx = Number(btn.getAttribute('data-vid-ch')) || 0;
      var ch = chapters[idx];
      var active = idx === state.videoChapterIdx;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      var titleEl = btn.querySelector('.sc-vid-ch-title');
      if (titleEl && ch) titleEl.textContent = t(ch.title);
    });

    root.querySelectorAll('[data-vid-rate]').forEach(function (btn) {
      var r = Number(btn.getAttribute('data-vid-rate')) || 1;
      var active = Math.abs(r - state.videoRate) < 0.01;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    var callout = root.querySelector('#sc-vid-callout');
    if (callout) {
      callout.className = 'sc-vid-callout sc-tone-' + tone;
      callout.innerHTML =
        '<div class="sc-vid-callout-top">' +
          '<span class="sc-tone-badge sc-badge-' + esc(tone) + '">0' + (state.videoChapterIdx + 1) + ' · ' + fmtSec(cur.start) + ' – ' + fmtSec(cur.end) + '</span>' +
          (cur.tag ? '<span class="sc-tone-badge sc-soft-' + esc(tone) + '">' + esc(ui('vidClipSpeed')) + ' ' + esc(cur.tag) + '</span>' : '') +
          '<h4 class="sc-vid-callout-title">' + esc(t(cur.title)) + '</h4>' +
        '</div>' +
        '<p class="sc-vid-callout-cap">' + esc(t(cur.caption)) + '</p>';
    }
  }

  function renderExecutionVideo() {
    var root = document.getElementById('demo-video');
    var d = window.STAGECRAFT_DATA;
    if (!root || !d || !d.executionVideo) return;
    var ev = d.executionVideo;
    var chapters = ev.chapters || [];

    if (root.querySelector('#sc-exec-video')) {
      updateVideoChapterUI(root, ev);
      return;
    }

    var rates = [1, 1.5, 2];
    var rateHtml = rates.map(function (r) {
      var active = Math.abs(r - state.videoRate) < 0.01;
      return '<button type="button" class="sc-pill' + (active ? ' is-active' : '') + '" data-vid-rate="' + r + '" aria-pressed="' + (active ? 'true' : 'false') + '">' + r + '×</button>';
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
          '<div class="sc-vid-ch-title">' + esc(t(ch.title)) + '</div>' +
        '</button>'
      );
    }).join('');

    root.innerHTML =
      '<div class="sc-vid-wrap">' +
        '<div class="sc-toolbar" style="margin-bottom:0;">' +
          '<span style="font-size:.82rem;color:var(--ink-soft,#64748b);font-family:var(--font-mono,monospace);" data-vid-hint>' + esc(ui('vidJumpHint')) + '</span>' +
          '<div style="display:inline-flex;align-items:center;gap:8px;flex-wrap:wrap;">' +
            '<span style="font-size:.8rem;color:var(--ink-muted,#475569);font-weight:620;" data-vid-speed-lbl>' + esc(ui('vidSpeed')) + '</span>' +
            '<div class="sc-pill-group" role="group" aria-label="Playback speed">' + rateHtml + '</div>' +
          '</div>' +
        '</div>' +
        '<div class="sc-vid-frame">' +
          '<video id="sc-exec-video" class="sc-vid-el" controls playsinline preload="metadata" poster="' + esc(ev.poster) + '">' +
            '<source src="' + esc(ev.src) + '" type="video/mp4" />' +
          '</video>' +
        '</div>' +
        '<div class="sc-vid-chapters" role="group" aria-label="Workflow chapters">' + chHtml + '</div>' +
        '<div class="sc-vid-callout" id="sc-vid-callout"></div>' +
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
        if (found !== state.videoChapterIdx) {
          state.videoChapterIdx = found;
          updateVideoChapterUI(root, ev);
        }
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
        updateVideoChapterUI(root, ev);
      });
    });

    root.querySelectorAll('[data-vid-rate]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var r = Number(btn.getAttribute('data-vid-rate')) || 1;
        state.videoRate = r;
        if (vid) vid.playbackRate = r;
        updateVideoChapterUI(root, ev);
      });
    });

    updateVideoChapterUI(root, ev);
  }

  function renderAll() {
    injectDemoStyles();
    renderExecutionVideo();
    renderAlignment();
    renderRehearsal();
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
    if (e && e.detail && e.detail.mode === 'figures') stopArchPlay();
  });

  window.StageCraftDemos = { init: renderAll, setLang: setLang };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', renderAll);
  } else {
    renderAll();
  }
})();
