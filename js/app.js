/* StageCraft — Core UI Controller (i18n, Scroll Spy, Method Tabs, Lightbox, BibTeX) */
(function () {
  'use strict';

  var STORAGE_KEY = 'stagecraft_lang';

  var I18N = {
    en: {
      'nav.video': 'Video',
      'nav.alignment': 'Alignment',
      'nav.rehearsal': 'Rehearsal',
      'nav.method': 'Method',
      'nav.results': 'Results',
      'nav.outlook': 'Outlook',
      'nav.bibtex': 'BibTeX',
      'hero.eyebrow': 'Physical AI · Closed-Loop Scene Reconstruction · November 2026',
      'hero.subtitle': 'Rehearse Before You Act: Closed-Loop Scene Reconstruction for Robotic Manipulation',
      'hero.lead': 'A training-free agentic framework that reconstructs an editable, articulated 3D scene from calibrated RGB views and Depth Anything 3, rehearses candidate motions inside a resettable physics sandbox, and dispatches only verified, velocity-guarded trajectories to the robot.',
      'hero.equal': '*Equal contribution',
      'hero.btnPaperEn': 'Paper (EN PDF)',
      'hero.btnPaperZh': '中文论文 (PDF)',
      'hero.btnDemos': 'Interactive Demos',
      'hero.btnBibtex': 'BibTeX',
      'hero.teaserCaption': 'StageCraft at a glance. (a) High-view alignment between real observations and multi-object self-built simulations. (b) Wrist-camera feedback corrects scene poses. (c) Four-capability SR lift from base GPT-6 Astra to StageCraft. (d) Benchmark agent comparison. (e) Assets refit to new scenes and verified skills enter the reusable library.',
      'kpi.liftLabel': 'SR Lift vs. Base',
      'kpi.liftDetail': '20.36% → 44.79% Macro SR over GPT-6 Astra',
      'kpi.movesLabel': 'Direct Arm Moves',
      'kpi.movesDetail': '13.2 vs. 29.8 on 17 shared successes',
      'kpi.sandboxLabel': 'Steps in Sandbox',
      'kpi.sandboxDetail': 'Control steps rehearsed before acting',
      'ui.clickZoom': 'Click to zoom',
      'sec0.title': 'End-to-End Execution Workflow',
      'sec0.desc': 'Watch StageCraft run end-to-end on real solved RoboDojo + Isaac Sim recordings: reconstructing an OpenUSD sandbox from RGB + DA3, catching failed grasps and resetting at zero physical cost, verifying trajectories through the Tri-Gate, and completing diverse manipulation tasks.',
      'sec1.title': 'Interactive Sim-to-Real Alignment',
      'sec1.desc': 'Drag the divider across complex multi-object scenes to inspect high-camera geometric alignment between real RGB observations and StageCraft’s self-built articulated 3D sandbox reconstructed with Depth Anything 3.',
      'sec2.title': 'Why Rehearse Before You Act?',
      'sec2.desc': 'Explore how StageCraft catches infeasible grasps in a resettable sandbox before touching the physical robot, and how closed-loop wrist observations refine 3D object poses on the next cycle.',
      'sec3.title': 'System Overview & Architecture',
      'sec3.desc': 'Explore StageCraft’s closed-loop observe-reconstruct-rehearse-transfer cycle interactively, or switch to the four high-resolution paper figures for detailed module inspection.',
      'method.modeInteractive': 'Interactive Loop',
      'method.modeFigures': 'Paper Figures (4)',
      'method.modeHintInteractive': 'Step through sequentially or click any stage',
      'method.modeHintFigures': 'Click any diagram to inspect in full resolution',
      'sec4.title': 'Benchmark Results & Motion-Command Efficiency',
      'sec4.desc': 'Evaluated on 46 RoboDojo benchmark instances spanning 34 task families with RGB-estimated depth (DA3): 45.65% success rate (21/46), 54.02/100 native terminal score, and substantially fewer physical arm-movement commands.',
      'callout.c1Tag': '2.2× Capability Lift',
      'callout.c1Text': 'Lifts base GPT-6 Astra across every capability—including 9.4× on Precision (4.0% → 37.5%) and 3.0× on Long-Horizon (8.25% → 25.0%)—without any task-specific training.',
      'callout.c2Tag': 'Fewer Physical Moves',
      'callout.c2Text': 'Cuts direct arm-movement commands by 55.7% vs. Agent-as-Policy on 17 shared successes (13.2 vs. 29.8) and reduces native steps by 12.0% on jointly solved memory tasks (681 vs. 774).',
      'callout.c3Tag': 'Sandbox Offloading',
      'callout.c3Text': '61.6% of all recorded control steps occur inside the resettable simulation sandbox, shifting trial-and-error off physical hardware while guarding real execution.',
      'sec5.title': 'Real-World Outlook & Citation',
      'sec5.desc': 'Because depth estimation, articulated reconstruction, and resettable rehearsal rely on general camera observations rather than fixed task templates, StageCraft transfers naturally to recurring physical workspaces.',
      'outlook.mTitle': 'Flexible Manufacturing',
      'outlook.mDesc': 'Semi-fixed industrial workcells benefit from accumulated articulated assets and verified manipulation skills that rapidly refit when fixtures or part variants change.',
      'outlook.rTitle': 'Robotic Retail & Logistics',
      'outlook.rDesc': 'Cluttered shelves and diverse SKUs require explicit 3D scene reasoning; rehearsing grasps and placements before actuation avoids knocks, drops, and wasted cycles.',
      'outlook.sTitle': 'Safety-Critical Human-Robot Workspaces',
      'outlook.sDesc': 'Pre-execution velocity guards, source-observation freshness verification, and sandbox failure catching surface unsafe motions before any physical command executes.',
      'bibtex.title': 'Cite StageCraft',
      'bibtex.sub': 'If you find StageCraft helpful in your robotics or Physical AI research, please cite our paper:',
      'bibtex.copy': 'Copy BibTeX',
      'bibtex.copied': 'Copied!',
      'footer.sub': 'Colab, Beihang University · Closed-Loop Scene Reconstruction for Robotic Manipulation',
      'footer.enPdf': 'Paper (EN)',
      'footer.zhPdf': '中文论文',
      'footer.backTop': 'Back to top ↑'
    },
    zh: {
      'nav.video': '执行视频',
      'nav.alignment': '虚实对齐',
      'nav.rehearsal': '沙箱预演',
      'nav.method': '系统架构',
      'nav.results': '基准结果',
      'nav.outlook': '应用展望',
      'nav.bibtex': '引用',
      'hero.eyebrow': '具身智能 · 闭环场景重建 · 2026 年 11 月',
      'hero.subtitle': '先预演，再行动：面向机器人操作的闭环场景重建',
      'hero.lead': '无需任务训练的操作智能体框架：从标定 RGB 图像与 Depth Anything 3 估计深度出发，重建可编辑的含关节三维场景，在可重置物理沙箱中预演候选运动，仅将通过审查与速度护栏检验的轨迹下发至真实机器人执行。',
      'hero.equal': '*共同贡献',
      'hero.btnPaperEn': '英文论文 (PDF)',
      'hero.btnPaperZh': '中文论文 (PDF)',
      'hero.btnDemos': '交互演示',
      'hero.btnBibtex': 'BibTeX 引用',
      'hero.teaserCaption': 'StageCraft 概览。(a) 复杂多物体场景下头部视角真实观测与自建仿真的对齐对比；(b) 腕部反馈校正物体三维位姿；(c) 相对底座 GPT-6 Astra 的四能力成功率提升；(d) 基准智能体横向对比；(e) 资产重配准至新场景，经验证的技能进入可复用技能库。',
      'kpi.liftLabel': '相对底座成功率提升',
      'kpi.liftDetail': '四能力宏平均由 20.36% 提升至 44.79%（GPT-6 Astra）',
      'kpi.movesLabel': '直接机械臂移动指令',
      'kpi.movesDetail': '17 个共同成功实例上由 29.8 次降至 13.2 次',
      'kpi.sandboxLabel': '控制步发生于沙箱',
      'kpi.sandboxDetail': '绝大多数试错在可重置仿真预演中完成',
      'ui.clickZoom': '点击放大查看',
      'sec0.title': '端到端闭环执行演示',
      'sec0.desc': '观看 StageCraft 在真实 RoboDojo 与 Isaac Sim 成功回放中的端到端闭环流程：基于 RGB 与 DA3 重建可编辑 OpenUSD 沙盒、在沙盒中零代价拦截并重置失败轨迹、经三重安全门控放行真机执行，并完成多类操作任务。',
      'sec1.title': '交互式虚实对齐对比',
      'sec1.desc': '左右拖动滑块，在复杂多物体操作场景中直观检查头部视角真实 RGB 观测与 StageCraft 基于 Depth Anything 3 自建的含关节三维仿真场景之间的几何配准。',
      'sec2.title': '为什么“先预演，再行动”？',
      'sec2.desc': '交互体验 StageCraft 如何在可重置沙箱中拦截失败抓取并瞬间复位重试，以及如何利用执行后的腕部相机反馈在下一轮闭环中修正三维物体位姿。',
      'sec3.title': '系统总览与核心架构',
      'sec3.desc': '交互体验 StageCraft 的“观测—重建—预演—传递”闭环架构，或切换至四张论文原图高清查看各核心模块细节。',
      'method.modeInteractive': '动态交互架构',
      'method.modeFigures': '论文原图 (4)',
      'method.modeHintInteractive': '按次序逐步播放，或点击任意阶段跳转',
      'method.modeHintFigures': '点击任意架构图可全屏高清放大查看',
      'sec4.title': '基准评测结果与运动指令效率',
      'sec4.desc': '在涵盖 34 个任务族的 46 个 RoboDojo 基准实例上（RGB 估计深度 DA3）：成功率达 45.65%（21/46），原生终局平均得分 54.02/100，并大幅减少真实机械臂移动指令。',
      'callout.c1Tag': '2.2× 综合能力跃升',
      'callout.c1Text': '无需任何任务微调，在全部四个能力维度上大幅提升底座 GPT-6 Astra——精细操作提升 9.4×（4.0% → 37.5%），长程规划提升 3.0×（8.25% → 25.0%）。',
      'callout.c2Tag': '更少的物理移动指令',
      'callout.c2Text': '在 17 个共同成功实例上，相对 Agent-as-Policy 减少 55.7% 的直接机械臂移动指令（13.2 对 29.8），并在共同完成的记忆任务上减少 12.0% 原生控制步（681 对 774）。',
      'callout.c3Tag': '试错前移至可重置沙箱',
      'callout.c3Text': '全部记录控制步中有 61.6% 在可重置仿真沙箱中完成，将高风险试错移出实体硬件，并辅以严格的速度与源观测护栏。',
      'sec5.title': '真实世界部署展望与引用',
      'sec5.desc': '由于深度估计、关节化重建与可重置沙箱预演仅依赖通用相机观测而非固定任务模板，StageCraft 在结构上即可迁移至重复出现的物理工作空间。',
      'outlook.mTitle': '柔性制造与工业单元',
      'outlook.mDesc': '半固定工业工位可复用持续积累的含关节资产与已验证技能；当工装或工件型号切换时，仅需快速重配准即可安全上线。',
      'outlook.rTitle': '机器人零售与仓储物流',
      'outlook.rDesc': '杂乱货架与多品类 SKU 高度依赖显式三维几何推理；执行前先在沙箱预演抓取与放置，可显著避免碰倒、掉落与无效往返。',
      'outlook.sTitle': '人机共处安全敏感场景',
      'outlook.sDesc': '执行前速度上限护栏、源观测新鲜度核验与沙箱失败拦截，可在任何物理指令下发前先行暴露不可行或高风险动作。',
      'bibtex.title': '引用 StageCraft',
      'bibtex.sub': '如果 StageCraft 对您的机器人操作或具身智能研究有所帮助，欢迎引用本文：',
      'bibtex.copy': '复制 BibTeX',
      'bibtex.copied': '已复制！',
      'footer.sub': '北京航空航天大学 Colab · 面向机器人操作的闭环场景重建',
      'footer.enPdf': '英文论文',
      'footer.zhPdf': '中文论文',
      'footer.backTop': '返回顶部 ↑'
    }
  };

  var FALLBACK_METHOD_TABS = [
    {
      id: 'architecture',
      image: 'assets/eva-env-rsi-architecture.png',
      label: { en: 'Full Architecture', zh: '整体闭环架构' },
      title: { en: 'Closed-Loop Rehearse-Then-Execute Architecture', zh: '“先预演、再执行”闭环系统总览' },
      description: {
        en: 'Calibrated RGB views, Depth Anything 3 geometry, masks, and robot state initialize an editable articulated 3D sandbox. Candidate trajectories are rehearsed, inspected, and guarded before real execution, with new observations closing the scene-update loop.',
        zh: '从标定 RGB 图像、Depth Anything 3 估计深度、物体掩码与机器人状态出发构建可编辑含关节三维沙箱；候选轨迹先经预演、审查与护栏检验再交由机器人执行，执行后的新观测持续回流更新场景。'
      },
      highlights: {
        en: ['Training-free', 'Explicit 3D Sandbox', 'Closed-Loop Feedback'],
        zh: ['无需任务训练', '显式三维沙箱', '观测闭环更新']
      }
    },
    {
      id: 'scene-construction',
      image: 'assets/method-scene-construction.png',
      label: { en: 'Scene Construction & Update', zh: '场景重建与更新' },
      title: { en: 'Task-Relevant Articulated Scene Construction & Pose Refinement', zh: '任务相关含关节场景构建与闭环位姿精修' },
      description: {
        en: 'Objects and articulated parts are segmented, lifted into 3D via estimated depth and camera calibration, and aligned to robot frames. When post-action or wrist observations reveal pose drift, targeted local updates refine the simulation without rebuilding from scratch.',
        zh: '对任务相关物体与关节部件进行分割，结合估计深度与相机标定反投影至机器人坐标系；当动作后或腕部近景观测暴露位姿偏差时，局部精修仿真位姿而无需从零重建。'
      },
      highlights: {
        en: ['DA3 RGB Depth', 'Articulated Assets', 'Wrist-View Correction'],
        zh: ['DA3 单目深度', '含关节资产建模', '腕部观测纠偏']
      }
    },
    {
      id: 'sandbox-gate',
      image: 'assets/method-sandbox-gate.png',
      label: { en: 'Rehearsal Sandbox Gate', zh: '沙箱预演门控' },
      title: { en: 'Verification-Gated Rehearsal & Guarded Physical Dispatch', zh: '多维度审查门控与受保护实体执行' },
      description: {
        en: 'Every candidate motion is tested inside the resettable physics sandbox. Failed trials trigger instant reset and revision; only segments passing task-specific review, source-observation freshness verification, and velocity-limit checks are dispatched to the robot.',
        zh: '每条候选轨迹均先在可重置物理沙箱中试跑：失败即刻复位并修正动作或场景；仅通过任务审查、源观测一致性核验与速度限制检查的片段才允许下发至真实机器人。'
      },
      highlights: {
        en: ['Instant Reset', 'Freshness Check', 'Velocity Guard'],
        zh: ['瞬间沙箱复位', '源观测新鲜度核验', '速度上限护栏']
      }
    },
    {
      id: 'skill-governance',
      image: 'assets/method-skill-governance.png',
      label: { en: 'Asset & Skill Governance', zh: '资产与技能治理' },
      title: { en: 'Evidence-Gated Asset, Articulation & Skill Library', zh: '证据驱动的资产、关节与技能复用库' },
      description: {
        en: 'StageCraft maintains versioned pools of reconstructed object meshes, articulated models, and manipulation skills. Entries are promoted or updated only when backed by accumulated rehearsal and physical execution evidence, ready for retrieval in recurring workspaces.',
        zh: '执行框架持续维护重建物体资产、关节模型与操作技能的可复用池；仅当累积的预演与执行证据充分验证其有效性时才入库或升级，支持同类工位与任务的高效检索复用。'
      },
      highlights: {
        en: ['Evidence Promotion', 'Cross-Task Refit', 'Reusable Procedures'],
        zh: ['证据准入机制', '跨场景重配准', '可复用操作技能']
      }
    }
  ];

  var currentLang = 'en';
  var activeMethodIdx = 0;
  var activeMethodMode = 'interactive';

  function setMethodMode(mode) {
    var next = mode === 'figures' ? 'figures' : 'interactive';
    activeMethodMode = next;
    var interactiveEl = document.getElementById('method-interactive');
    var figuresEl = document.getElementById('method-figures-panel');
    var hintEl = document.getElementById('method-mode-hint');

    if (interactiveEl) interactiveEl.hidden = next !== 'interactive';
    if (figuresEl) figuresEl.hidden = next !== 'figures';

    document.querySelectorAll('[data-method-mode]').forEach(function (btn) {
      var active = btn.getAttribute('data-method-mode') === next;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-selected', active ? 'true' : 'false');
    });

    if (hintEl) {
      var key = next === 'figures' ? 'method.modeHintFigures' : 'method.modeHintInteractive';
      hintEl.setAttribute('data-i18n', key);
      var dict = I18N[currentLang] || I18N.en;
      if (dict[key]) hintEl.textContent = dict[key];
    }

    window.dispatchEvent(new CustomEvent('stagecraft:methodmode', { detail: { mode: next } }));
  }

  function pickText(val, lang) {
    if (!val) return '';
    if (typeof val === 'string') return val;
    return val[lang] || val.en || val.zh || '';
  }

  function getMethodTabs() {
    var d = window.STAGECRAFT_DATA;
    if (d && Array.isArray(d.methodTabs) && d.methodTabs.length) {
      return d.methodTabs.map(function (item, idx) {
        var fb = FALLBACK_METHOD_TABS[idx] || FALLBACK_METHOD_TABS[0];
        return {
          id: item.id || fb.id,
          image: item.image || item.asset || item.img || fb.image,
          label: item.label || item.tab || item.name || fb.label,
          title: item.title || item.heading || fb.title,
          description: item.description || item.summary || item.caption || fb.description,
          highlights: item.highlights || item.tags || fb.highlights
        };
      });
    }
    return FALLBACK_METHOD_TABS;
  }

  function applyTranslations(lang) {
    var dict = I18N[lang] || I18N.en;
    document.querySelectorAll('[data-i18n]').forEach(function (el) {
      var key = el.getAttribute('data-i18n');
      if (dict[key] !== undefined) {
        el.textContent = dict[key];
      }
    });
    document.title = lang === 'zh'
      ? 'StageCraft — 先预演，再行动：面向机器人操作的闭环场景重建'
      : 'StageCraft — Rehearse Before You Act';
  }

  function renderMethodSection() {
    var tabsEl = document.getElementById('method-tabs');
    var viewerEl = document.getElementById('method-viewer');
    if (!tabsEl || !viewerEl) return;

    var tabs = getMethodTabs();
    if (activeMethodIdx >= tabs.length) activeMethodIdx = 0;

    tabsEl.innerHTML = tabs.map(function (tab, idx) {
      var active = idx === activeMethodIdx;
      var label = pickText(tab.label, currentLang);
      return (
        '<button type="button" class="method-tab-btn' + (active ? ' is-active' : '') + '"' +
        ' role="tab" aria-selected="' + (active ? 'true' : 'false') + '" data-method-idx="' + idx + '">' +
        '<span class="method-tab-idx">0' + (idx + 1) + '</span>' +
        '<span>' + escapeHtml(label) + '</span>' +
        '</button>'
      );
    }).join('');

    var cur = tabs[activeMethodIdx];
    var title = pickText(cur.title, currentLang);
    var desc = pickText(cur.description, currentLang);
    var zoomLabel = (I18N[currentLang] || I18N.en)['ui.clickZoom'];
    var chips = Array.isArray(cur.highlights)
      ? cur.highlights
      : (cur.highlights && (cur.highlights[currentLang] || cur.highlights.en)) || [];

    var chipsHtml = chips.length
      ? '<div class="method-highlights">' + chips.map(function (c) {
          return '<span class="method-chip">' + escapeHtml(pickText(c, currentLang)) + '</span>';
        }).join('') + '</div>'
      : '';

    viewerEl.innerHTML =
      '<div class="method-viewer-grid">' +
        '<div class="method-figure-wrap zoomable" tabindex="0" role="button"' +
          ' data-lightbox-src="' + escapeAttr(cur.image) + '"' +
          ' data-lightbox-caption="' + escapeAttr(title + ' — ' + desc) + '"' +
          ' aria-label="' + escapeAttr(title) + '">' +
          '<img src="' + escapeAttr(cur.image) + '" alt="' + escapeAttr(title) + '" />' +
          '<span class="zoom-pill">' + escapeHtml(zoomLabel) + '</span>' +
        '</div>' +
        '<div class="method-meta">' +
          '<div class="method-meta-copy">' +
            '<h3 class="method-meta-title">' + escapeHtml(title) + '</h3>' +
            '<p class="method-meta-desc">' + escapeHtml(desc) + '</p>' +
            chipsHtml +
          '</div>' +
        '</div>' +
      '</div>';
  }

  function escapeHtml(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function escapeAttr(str) {
    return escapeHtml(str).replace(/'/g, '&#39;');
  }

  /* Language Controller */
  function setLanguage(lang, emitEvent) {
    var next = lang === 'zh' ? 'zh' : 'en';
    currentLang = next;
    document.documentElement.lang = next;
    document.documentElement.dataset.lang = next;
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch (e) { /* ignore storage restrictions */ }

    document.querySelectorAll('[data-lang-switch]').forEach(function (btn) {
      var active = btn.getAttribute('data-lang-switch') === next;
      btn.classList.toggle('is-active', active);
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    });

    applyTranslations(next);
    renderMethodSection();

    if (emitEvent !== false) {
      window.dispatchEvent(new CustomEvent('stagecraft:langchange', { detail: { lang: next } }));
    }
  }

  /* Lightbox Modal */
  var lastFocusedEl = null;

  function openLightbox(src, caption, alt) {
    var modal = document.getElementById('sc-lightbox');
    var img = document.getElementById('lightbox-img');
    var cap = document.getElementById('lightbox-caption');
    if (!modal || !img || !src) return;

    lastFocusedEl = document.activeElement;
    img.src = src;
    img.alt = alt || caption || 'StageCraft diagram preview';
    if (cap) cap.textContent = caption || '';
    modal.hidden = false;
    document.body.style.overflow = 'hidden';

    var closeBtn = document.getElementById('lightbox-close-btn');
    if (closeBtn) closeBtn.focus();
  }

  function closeLightbox() {
    var modal = document.getElementById('sc-lightbox');
    if (!modal || modal.hidden) return;
    modal.hidden = true;
    document.body.style.overflow = '';
    if (lastFocusedEl && typeof lastFocusedEl.focus === 'function') {
      lastFocusedEl.focus();
    }
  }

  function initLightbox() {
    document.addEventListener('click', function (e) {
      if (e.target.closest('[data-lightbox-close]')) {
        closeLightbox();
        return;
      }
      var trigger = e.target.closest('[data-lightbox-src]');
      if (!trigger) return;
      var src = trigger.getAttribute('data-lightbox-src');
      var capKey = trigger.getAttribute('data-lightbox-caption-key');
      var caption = capKey
        ? ((I18N[currentLang] || I18N.en)[capKey] || '')
        : (trigger.getAttribute('data-lightbox-caption') || '');
      var img = trigger.querySelector('img');
      openLightbox(src, caption, img ? img.alt : caption);
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        closeLightbox();
        return;
      }
      if ((e.key === 'Enter' || e.key === ' ') && document.activeElement) {
        var trigger = document.activeElement.closest('[data-lightbox-src]');
        if (trigger && trigger === document.activeElement) {
          e.preventDefault();
          trigger.click();
        }
      }
    });
  }

  /* Scroll Spy */
  function initScrollSpy() {
    var links = Array.prototype.slice.call(document.querySelectorAll('.nav-link[data-section]'));
    if (!links.length) return;
    var sections = links
      .map(function (a) { return document.getElementById(a.getAttribute('data-section')); })
      .filter(Boolean);

    function updateActive() {
      var scrollPos = window.scrollY + 120;
      var activeId = '';
      for (var i = 0; i < sections.length; i++) {
        if (sections[i].offsetTop <= scrollPos) {
          activeId = sections[i].id;
        }
      }
      links.forEach(function (a) {
        a.classList.toggle('is-active', a.getAttribute('data-section') === activeId);
      });
    }

    window.addEventListener('scroll', updateActive, { passive: true });
    updateActive();
  }

  /* BibTeX Sync & Copy */
  function initBibtex() {
    var codeEl = document.getElementById('bibtex-content');
    var btn = document.getElementById('copy-bibtex-btn');
    if (window.STAGECRAFT_DATA && window.STAGECRAFT_DATA.meta && window.STAGECRAFT_DATA.meta.bibtex && codeEl) {
      codeEl.textContent = window.STAGECRAFT_DATA.meta.bibtex;
    }
    if (!btn || !codeEl) return;

    btn.addEventListener('click', function () {
      var text = codeEl.textContent.trim();
      var done = function () {
        var span = btn.querySelector('span');
        var dict = I18N[currentLang] || I18N.en;
        btn.classList.add('is-copied');
        if (span) span.textContent = dict['bibtex.copied'];
        clearTimeout(btn._copyTimer);
        btn._copyTimer = setTimeout(function () {
          btn.classList.remove('is-copied');
          if (span) span.textContent = (I18N[currentLang] || I18N.en)['bibtex.copy'];
        }, 2000);
      };

      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () {
          fallbackCopy(text);
          done();
        });
      } else {
        fallbackCopy(text);
        done();
      }
    });
  }

  function fallbackCopy(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.setAttribute('readonly', '');
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) { /* noop */ }
    document.body.removeChild(ta);
  }

  /* Public API for peer scripts */
  window.StageCraftUI = {
    openLightbox: openLightbox,
    closeLightbox: closeLightbox,
    getLang: function () { return currentLang; },
    setLang: function (lang) { setLanguage(lang, true); }
  };
  window.openStageCraftLightbox = openLightbox;

  /* Bootstrap */
  document.addEventListener('DOMContentLoaded', function () {
    var saved = 'en';
    try {
      var stored = localStorage.getItem(STORAGE_KEY);
      if (stored === 'zh' || stored === 'en') saved = stored;
    } catch (e) { /* noop */ }

    document.querySelectorAll('[data-lang-switch]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        setLanguage(btn.getAttribute('data-lang-switch'), true);
      });
    });

    document.querySelectorAll('[data-method-mode]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        setMethodMode(btn.getAttribute('data-method-mode'));
      });
    });

    var tabsEl = document.getElementById('method-tabs');
    if (tabsEl) {
      tabsEl.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-method-idx]');
        if (!btn) return;
        activeMethodIdx = Number(btn.getAttribute('data-method-idx')) || 0;
        renderMethodSection();
      });
    }

    setMethodMode('interactive');
    initLightbox();
    initScrollSpy();
    initBibtex();
    setLanguage(saved, true);
  });
})();
