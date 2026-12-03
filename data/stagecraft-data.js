/* StageCraft — Verified Bilingual Benchmark & Showcase Dataset */
window.STAGECRAFT_DATA = {
  "meta": {
    "brand": "StageCraft",
    "title": {
      "en": "Rehearse Before You Act: Closed-Loop Scene Reconstruction for Robotic Manipulation",
      "zh": "先预演，再行动：面向机器人操作的闭环场景重建"
    },
    "subtitle": {
      "en": "Closed-Loop Scene Reconstruction for Robotic Manipulation",
      "zh": "面向机器人操作的闭环场景重建"
    },
    "date": {
      "en": "November 2026",
      "zh": "2026 年 11 月"
    },
    "affiliation": {
      "en": "Colab, Beihang University",
      "zh": "北京航空航天大学 Colab"
    },
    "authors": [
      {
        "name": "Yang Yi",
        "affil": "1",
        "equal": true
      },
      {
        "name": "Heqing Yang",
        "affil": "1",
        "equal": true
      },
      {
        "name": "Haojun Xu",
        "affil": "1",
        "equal": false
      },
      {
        "name": "Linjiang Huang",
        "affil": "1",
        "equal": false
      },
      {
        "name": "Si Liu",
        "affil": "1",
        "equal": false
      }
    ],
    "pdfs": {
      "en": "assets/stagecraft-paper-en.pdf"
    },
    "teaser": "assets/stagecraft-teaser.png",
    "runtimeFigure": "assets/robodojo-runtime.png",
    "bibtex": "@misc{yi2026rehearseactclosedloopscene,\n      title={Rehearse Before You Act: Closed-Loop Scene Reconstruction for Robotic Manipulation},\n      author={Yang Yi and Heqing Yang and Haojun Xu and Linjiang Huang and Si Liu},\n      year={2026},\n      eprint={2612.04330},\n      archivePrefix={arXiv},\n      primaryClass={cs.RO},\n      url={https://arxiv.org/abs/2612.04330},\n}",
    "arxiv": "https://arxiv.org/abs/2612.04330",
    "github": "https://github.com/yy-yi/StageCraft",
    "projectUrl": "https://colalab.net/projects/stagecraft/"
  },
  "kpis": [
    {
      "id": "sr-lift",
      "value": "2.2x",
      "tone": "cobalt",
      "label": {
        "en": "Macro SR Lift vs. Base",
        "zh": "相对底座宏平均成功率提升"
      },
      "detail": {
        "en": "20.36% -> 44.79% over GPT-6 Astra",
        "zh": "相对 GPT-6 Astra 由 20.36% 提升至 44.79%"
      }
    },
    {
      "id": "arm-moves",
      "value": "-55.7%",
      "tone": "emerald",
      "label": {
        "en": "Direct Arm Moves",
        "zh": "直接机械臂移动指令降幅"
      },
      "detail": {
        "en": "13.2 vs. 29.8 vs. Agent-as-Policy (17 shared)",
        "zh": "17 个共同成功实例上 13.2 对 29.8（Agent-as-Policy）"
      }
    },
    {
      "id": "sandbox-share",
      "value": "61.6%",
      "tone": "amber",
      "label": {
        "en": "Steps in Sandbox",
        "zh": "沙箱预演步数占比"
      },
      "detail": {
        "en": "55,722 sandbox vs. 34,753 native steps",
        "zh": "55,722 沙箱步对 34,753 原生步"
      }
    },
    {
      "id": "overall-sr",
      "value": "45.65%",
      "tone": "cobalt",
      "label": {
        "en": "Overall SR (46 instances)",
        "zh": "整体成功率（46 实例）"
      },
      "detail": {
        "en": "21/46 solved, 54.02/100 native score (DA3)",
        "zh": "46 实例完成 21 项，原生均分 54.02/100（DA3）"
      }
    },
    {
      "id": "memory-steps",
      "value": "-12.0%",
      "tone": "emerald",
      "label": {
        "en": "Memory Native Steps",
        "zh": "记忆任务原生控制步降幅"
      },
      "detail": {
        "en": "681 vs. 774 on jointly solved memory tasks",
        "zh": "共同完成的记忆任务上 681 步对 774 步"
      }
    }
  ],
  "alignmentScenes": [
    {
      "id": "classify_objects",
      "name": {
        "en": "Classify Objects",
        "zh": "物品分类 (classify_objects)"
      },
      "realImage": "assets/teaser-alignment/classify-real.jpg",
      "simImage": "assets/teaser-alignment/classify-sim.jpg",
      "realLabel": {
        "en": "Execution environment",
        "zh": "执行环境"
      },
      "simLabel": {
        "en": "Self-Built 3D Sim",
        "zh": "自建三维仿真"
      },
      "caption": {
        "en": "High-view alignment on a cluttered tabletop: masks and DA3 metric depth lift each object and container into a calibrated PhysX scene.",
        "zh": "复杂桌面多物体场景的头部视角对齐：结合实例分割掩码与 DA3 估计深度，将各物体与容器精准重建至标定 PhysX 沙箱。"
      }
    },
    {
      "id": "store_laptop_and_headphones",
      "name": {
        "en": "Store Laptop & Headphones",
        "zh": "收纳笔记本与耳机 (store_laptop_and_headphones)"
      },
      "realImage": "assets/teaser-alignment/laptop-real.jpg",
      "simImage": "assets/teaser-alignment/laptop-sim.jpg",
      "realLabel": {
        "en": "Execution environment",
        "zh": "执行环境"
      },
      "simLabel": {
        "en": "Self-Built 3D Sim",
        "zh": "自建三维仿真"
      },
      "caption": {
        "en": "Articulated multi-object reconstruction preserving laptop hinge geometry, headphones pose, and drawer extents in robot coordinates.",
        "zh": "含关节多物体场景重建：在机器人坐标系下精确还原笔记本铰链姿态、耳机位置与桌面收纳空间几何。"
      }
    }
  ],
  "rehearsalDemo": {
    "gate": {
      "id": "stack_bowls_gate",
      "title": {
        "en": "Sandbox Rehearsal Gate (stack_bowls)",
        "zh": "沙箱预演门控（叠碗任务）"
      },
      "subtitle": {
        "en": "Catching a slipped bowl during long transit, resetting cleanly in simulation, revising the trajectory, and transferring the verified segment to the robot.",
        "zh": "在沙箱中拦截长程搬运时的碗体滑落、瞬时复位检查点并缩短路径重试，仅将审查通过的片段派发至真实环境。"
      },
      "steps": [
        {
          "id": "failed",
          "stepNum": 1,
          "tone": "crimson",
          "badge": {
            "en": "Rehearsal Catches Drop",
            "zh": "预演拦截滑落"
          },
          "title": {
            "en": "1. Failed Rehearsal Caught",
            "zh": "1. 预演暴露碗体滑落"
          },
          "image": "assets/rehearsal-grid/stack-bowls-failed.jpg",
          "caption": {
            "en": "Long-transit rollout slips the left bowl inside PhysX. Scoped review rejects the candidate before touching the robot.",
            "zh": "长程搬运预演中左侧碗体在 PhysX 内滑落；限定范围审查拒绝导出，未向真实机器人发送任何指令。"
          }
        },
        {
          "id": "reset",
          "stepNum": 2,
          "tone": "amber",
          "badge": {
            "en": "Instant Sandbox Reset",
            "zh": "沙箱瞬时复位"
          },
          "title": {
            "en": "2. Non-Refunding Checkpoint Reset",
            "zh": "2. 检查点零干扰重置"
          },
          "image": "assets/rehearsal-grid/stack-bowls-reset.jpg",
          "caption": {
            "en": "Sandbox restores the saved sandbox state cleanly without rewinding the physical world, clearing the trial for motion revision.",
            "zh": "沙箱瞬间恢复至已保存的初始状态而不影响源环境，清空失败试验以便立即修改动作规划。"
          }
        },
        {
          "id": "passed",
          "stepNum": 3,
          "tone": "emerald",
          "badge": {
            "en": "Rehearsal Passes Gate",
            "zh": "审查通过门控"
          },
          "title": {
            "en": "3. Revised Shorter-Transit Rollout",
            "zh": "3. 修正短路径预演通过"
          },
          "image": "assets/rehearsal-grid/stack-bowls-passed.jpg",
          "caption": {
            "en": "Revised trajectory carries the bowl stably above the center bowl, passing scoped review and arm velocity-limit checks.",
            "zh": "缩短搬运路径后碗体稳妥悬停于目标碗正上方，顺利通过限定范围审查与机械臂速度上限检验。"
          }
        },
        {
          "id": "source",
          "stepNum": 4,
          "tone": "cobalt",
          "badge": {
            "en": "Verified Real Execution",
            "zh": "受保护实体执行"
          },
          "title": {
            "en": "4. Guarded Source Dispatch",
            "zh": "4. 源环境核验后安全执行"
          },
          "image": "assets/rehearsal-grid/stack-bowls-source.jpg",
          "caption": {
            "en": "Single-use token passes source-identity and rate checks; robot reproduces the verified alignment directly on hardware.",
            "zh": "单次候选令牌核验源观测身份与控制频率后下发，真实环境复现左侧碗对准中央碗的预期结果。"
          }
        }
      ]
    },
    "feedback": {
      "id": "bowls_wrist_feedback",
      "title": {
        "en": "Closed-Loop Wrist Feedback (bowls)",
        "zh": "腕部观测闭环纠偏（叠碗）"
      },
      "subtitle": {
        "en": "Camera-matched wrist views reveal pose and scale drift from earlier distant depth estimates and update the simulation for the next cycle.",
        "zh": "相机匹配的近距腕部视图揭示此前远距深度估计的碗体位姿与尺寸偏差，并驱动下一轮闭环精准更新仿真。"
      },
      "steps": [
        {
          "id": "sim-k",
          "stepNum": 1,
          "tone": "cobalt",
          "badge": {
            "en": "Cycle k · Planned Sim",
            "zh": "第 k 轮 · 仿真预演"
          },
          "title": {
            "en": "Planned in Sim (k)",
            "zh": "仿真预演视角 (k)"
          },
          "image": "assets/iterative-scene/bowls-sim-k.jpg",
          "caption": {
            "en": "Planned wrist pose centers the target bowl in the prior reconstructed simulation built from distant head views.",
            "zh": "基于此前远距头部观测重建的仿真中，规划的腕部姿态将目标碗居中对齐。"
          }
        },
        {
          "id": "obs",
          "stepNum": 2,
          "tone": "amber",
          "badge": {
            "en": "Mismatch Detected",
            "zh": "近距观测发现偏差"
          },
          "title": {
            "en": "Source Wrist Observation",
            "zh": "源环境腕部实拍"
          },
          "image": "assets/iterative-scene/bowls-obs.jpg",
          "caption": {
            "en": "At the identical robot state, close-range wrist RGB exposes an offset bowl position and scale relative to the prior model.",
            "zh": "执行到同一机械臂状态后，近距腕部实拍暴露出真实碗体的位置偏移与尺寸误差。"
          }
        },
        {
          "id": "sim-next",
          "stepNum": 3,
          "tone": "emerald",
          "badge": {
            "en": "Cycle k+1 · Updated Sim",
            "zh": "第 k+1 轮 · 纠偏更新"
          },
          "title": {
            "en": "Updated Sim (k+1)",
            "zh": "闭环更新后仿真 (k+1)"
          },
          "image": "assets/iterative-scene/bowls-sim-next.jpg",
          "caption": {
            "en": "Local scene refinement re-aligns bowl pose and dimensions to the new wrist observation before planning the grasp.",
            "zh": "局部场景精修依据最新腕部观测重新对齐碗体位姿与几何尺寸，为后续精确抓取提供可靠沙箱。"
          }
        }
      ]
    }
  },
  "methodTabs": [
    {
      "id": "architecture",
      "image": "assets/eva-env-rsi-architecture.png",
      "label": {
        "en": "Full Architecture",
        "zh": "整体闭环架构"
      },
      "title": {
        "en": "Observe-Reconstruct-Rehearse-Transfer Loop",
        "zh": "“观测—重建—预演—传递”闭环总览"
      },
      "description": {
        "en": "Calibrated RGB views, Depth Anything 3 metric depth, instance masks, and proprioception initialize an editable articulated OpenUSD/PhysX sandbox. Candidate 14-DoF bimanual motions are rehearsed, reviewed, and velocity-checked before transfer to the execution environment (simulator or physical robot). The figure shows the benchmark simulator.",
        "zh": "从标定多视角 RGB、Depth Anything 3 估计深度、实例掩码与本体感知出发构建可编辑含关节 OpenUSD/PhysX 沙箱；14 自由度双臂候选运动先经预演、审查和速度检查，再送入执行环境（仿真或实体机器人）。图中示例来自基准仿真环境。"
      },
      "highlights": {
        "en": [
          "Training-Free",
          "DA3 Metric Depth",
          "14-DoF Bimanual Sandbox"
        ],
        "zh": [
          "无需任务训练",
          "DA3 米制深度",
          "14 自由度双臂沙箱"
        ]
      }
    },
    {
      "id": "scene-construction",
      "image": "assets/method-scene-construction.png",
      "label": {
        "en": "Scene Construction & Update",
        "zh": "场景重建与更新"
      },
      "title": {
        "en": "Articulated Scene Authoring & Closed-Loop Pose Refinement",
        "zh": "含关节三维场景构建与闭环自适应同步"
      },
      "description": {
        "en": "Prompted segmentation back-projects masked pixels into world coordinates to fit planes, rigid objects, and articulated cabinets. Each new source observation decides between zero-step sandbox reuse (within 2 cm alignment) and targeted rebuild.",
        "zh": "提示式分割将有效深度反投影至世界坐标系以拟合支撑面、刚体与含关节容器；每次新观测依据位姿偏差在零步沙箱复用（偏差在 2 cm 以内）与局部重建间自适应切换。"
      },
      "highlights": {
        "en": [
          "OpenUSD Kinematic Check",
          "Zero-Step Reuse Gate",
          "Wrist-View Refinement"
        ],
        "zh": [
          "OpenUSD 运动学校验",
          "零步复用门控",
          "腕部观测局部精修"
        ]
      }
    },
    {
      "id": "sandbox-gate",
      "image": "assets/method-sandbox-gate.png",
      "label": {
        "en": "Sandbox Rehearsal Gate",
        "zh": "沙箱预演门控"
      },
      "title": {
        "en": "Scoped Self-Review, Reset & Velocity-Guarded Dispatch",
        "zh": "限定范围自审、检查点重置与速度门控下发"
      },
      "description": {
        "en": "Every sandbox rollout marks an effect pending until reviewed with explicit scope and measurements. Failed rollouts trigger non-refunding checkpoint reset; passing segments emit a single-use token bound to source identity, control rate, and arm velocity bounds.",
        "zh": "每次沙箱试验后必须提交带范围与数值度量的审查结论：失败即触发不返还预算的检查点重置并修正；通过则签发绑定源观测身份、控制频率与速度上限的单次执行令牌。"
      },
      "highlights": {
        "en": [
          "Instant Sandbox Reset",
          "Single-Use Token",
          "Velocity Limit Guard"
        ],
        "zh": [
          "零代价瞬时重置",
          "单次执行令牌",
          "机械臂速度上限护栏"
        ]
      }
    },
    {
      "id": "skill-governance",
      "image": "assets/method-skill-governance.png",
      "label": {
        "en": "Asset & Skill Governance",
        "zh": "资产与技能治理"
      },
      "title": {
        "en": "Canonical Asset Pool & Three-Tier Skill Memory",
        "zh": "规范化资产池与三级技能治理机制"
      },
      "description": {
        "en": "Validated OpenUSD scenes and objects are canonicalized for 6-DoF pose refitting across layouts. Skills follow three tiers: run-frozen Tier 1 snapshots, Tier 2 proposals requiring CPU checks plus at least 4/5 independent world replays, and scrubbed Tier 3 episodic notes.",
        "zh": "经验证的 OpenUSD 场景与物体经规范化归档，支持跨布局三维位姿配准复用；技能采用三级治理：第 1 级运行期冻结快照、第 2 级需通过 CPU 检查与至少 4/5 独立复现的提案，以及隔离脱敏的第 3 级回合笔记。"
      },
      "highlights": {
        "en": [
          "6-DoF Asset Refit",
          "4/5+ Replay Promotion",
          "3-Tier Provenance"
        ],
        "zh": [
          "跨布局位姿重配准",
          "4/5+ 独立复现准入",
          "三级证据隔离"
        ]
      }
    }
  ],
  "table1": {
    "caption": {
      "en": "Native outcomes by capability on 46 RoboDojo instances (DA3 RGB depth, layout 0, seed 0).",
      "zh": "46 个 RoboDojo 实例按能力统计的原生评测结果（DA3 估计深度，布局 0，种子 0）。"
    },
    "rows": [
      {
        "id": "Generalization",
        "capability": {
          "en": "Generalization",
          "zh": "泛化"
        },
        "entries": 24,
        "solved": 12,
        "partial": 5,
        "zero": 7,
        "sr": 50.0,
        "score": 55.83
      },
      {
        "id": "Precision",
        "capability": {
          "en": "Precision",
          "zh": "精确操作"
        },
        "entries": 8,
        "solved": 3,
        "partial": 2,
        "zero": 3,
        "sr": 37.5,
        "score": 43.13
      },
      {
        "id": "Long-Horizon",
        "capability": {
          "en": "Long-Horizon",
          "zh": "长程"
        },
        "entries": 8,
        "solved": 2,
        "partial": 4,
        "zero": 2,
        "sr": 25.0,
        "score": 50.0
      },
      {
        "id": "Memory",
        "capability": {
          "en": "Memory",
          "zh": "记忆"
        },
        "entries": 6,
        "solved": 4,
        "partial": 0,
        "zero": 2,
        "sr": 66.67,
        "score": 66.67
      }
    ],
    "micro": {
      "label": {
        "en": "All entries (micro)",
        "zh": "全部条目（微平均）"
      },
      "entries": 46,
      "solved": 21,
      "partial": 11,
      "zero": 14,
      "sr": 45.65,
      "score": 54.02
    },
    "macro": {
      "label": {
        "en": "Capability macro",
        "zh": "四项能力宏平均"
      },
      "sr": 44.79,
      "score": 53.91
    },
    "steps": {
      "nativeTotal": 34753,
      "sandboxTotal": 55722,
      "sandboxPct": 61.6,
      "medianMinSolved": 88.8,
      "medianMinFailed": 133.2
    }
  },
  "table2": {
    "caption": {
      "en": "Published RoboDojo benchmark results and StageCraft mini set. Best per column in bold, second-best underlined.",
      "zh": "RoboDojo 公开结果与 StageCraft 小规模评测。每列最优以粗体标出，次优以下划线标出。"
    },
    "footnote": {
      "en": "*PyRUA-Lean is marked in RoboDojo records for deviating from the updated agent protocol. Macro averages weight all 4 capabilities equally.",
      "zh": "*PyRUA-Lean 在 RoboDojo 评测记录中注明与更新后的智能体协议存在差异。宏平均对四项能力等权。"
    },
    "columns": [
      {
        "key": "gen",
        "label": {
          "en": "Gen. SR",
          "zh": "泛化"
        }
      },
      {
        "key": "prec",
        "label": {
          "en": "Prec. SR",
          "zh": "精度"
        }
      },
      {
        "key": "longHor",
        "label": {
          "en": "Long-hor. SR",
          "zh": "长程"
        }
      },
      {
        "key": "mem",
        "label": {
          "en": "Mem. SR",
          "zh": "记忆"
        }
      },
      {
        "key": "macroSr",
        "label": {
          "en": "Macro SR",
          "zh": "宏平均成功率"
        }
      },
      {
        "key": "macroScore",
        "label": {
          "en": "Macro Score",
          "zh": "宏平均得分"
        }
      }
    ],
    "rows": [
      {
        "id": "motubrain-2",
        "method": "Motubrain 2.0",
        "track": {
          "en": "WAM",
          "zh": "WAM"
        },
        "trackGroup": "policy",
        "gen": 39.17,
        "prec": 35.83,
        "longHor": 35.75,
        "mem": 52.89,
        "macroSr": 40.91,
        "macroScore": 49.95,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "era0-preview",
        "method": "Era0-Preview",
        "track": {
          "en": "VLA",
          "zh": "VLA"
        },
        "trackGroup": "policy",
        "gen": 36.06,
        "prec": 31.83,
        "longHor": 38.42,
        "mem": 53.89,
        "macroSr": 40.05,
        "macroScore": 46.23,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 2,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "vpp2",
        "method": "VPP2",
        "track": {
          "en": "WAM",
          "zh": "WAM"
        },
        "trackGroup": "policy",
        "gen": 29.5,
        "prec": 35.17,
        "longHor": 37.0,
        "mem": 55.56,
        "macroSr": 39.31,
        "macroScore": 47.93,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "worldscape-r2si",
        "method": "WorldScape-R2SI",
        "displayHtml": "WorldScape-R<sup>2</sup>SI",
        "track": {
          "en": "Agent + WAM",
          "zh": "Agent + WAM"
        },
        "trackGroup": "agent",
        "gen": 35.83,
        "prec": 15.5,
        "longHor": 34.25,
        "mem": 63.67,
        "macroSr": 37.31,
        "macroScore": 45.93,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "gpt6-astra",
        "method": "GPT-6 Astra",
        "track": {
          "en": "Agent",
          "zh": "Agent"
        },
        "trackGroup": "agent",
        "gen": 30.5,
        "prec": 4.0,
        "longHor": 8.25,
        "mem": 38.67,
        "macroSr": 20.36,
        "macroScore": 27.63,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "deepseek-v41-flash",
        "method": "DeepSeek V4.1 Flash",
        "track": {
          "en": "Agent",
          "zh": "Agent"
        },
        "trackGroup": "agent",
        "gen": 1.67,
        "prec": 0.0,
        "longHor": 0.0,
        "mem": 1.67,
        "macroSr": 0.84,
        "macroScore": 2.12,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "gpt55",
        "method": "GPT-5.5",
        "track": {
          "en": "Agent",
          "zh": "Agent"
        },
        "trackGroup": "agent",
        "gen": 0.0,
        "prec": 0.0,
        "longHor": 0.0,
        "mem": 1.67,
        "macroSr": 0.42,
        "macroScore": 0.7,
        "ranks": {
          "gen": 0,
          "prec": 0,
          "longHor": 0,
          "mem": 0,
          "macroSr": 0,
          "macroScore": 0
        }
      },
      {
        "id": "pyrua-lean",
        "method": "PyRUA-Lean*",
        "track": {
          "en": "Agent",
          "zh": "Agent"
        },
        "trackGroup": "agent",
        "gen": 43.17,
        "prec": 38.25,
        "longHor": 43.75,
        "mem": 68.33,
        "macroSr": 48.37,
        "macroScore": 53.94,
        "ranks": {
          "gen": 2,
          "prec": 1,
          "longHor": 1,
          "mem": 1,
          "macroSr": 1,
          "macroScore": 1
        },
        "isFlagged": true
      },
      {
        "id": "stagecraft",
        "method": "StageCraft",
        "isOurs": true,
        "track": {
          "en": "Agent (mini set)",
          "zh": "Agent（小规模）"
        },
        "trackGroup": "agent",
        "gen": 50.0,
        "prec": 37.5,
        "longHor": 25.0,
        "mem": 66.67,
        "macroSr": 44.79,
        "macroScore": 53.91,
        "ranks": {
          "gen": 1,
          "prec": 2,
          "longHor": 0,
          "mem": 2,
          "macroSr": 2,
          "macroScore": 2
        }
      }
    ]
  },
  "table3": {
    "caption": {
      "en": "Real-environment motion command invocations per episode on RoboDojo across public agent references.",
      "zh": "RoboDojo 公开智能体基线的单回合真实环境运动指令调用汇总对比。"
    },
    "headers": {
      "method": {
        "en": "Method",
        "zh": "方法"
      },
      "scope": {
        "en": "Scope",
        "zh": "统计范围"
      },
      "actionCalls": {
        "en": "Action / API calls",
        "zh": "动作/API 调用"
      },
      "armMove": {
        "en": "Arm-move (move/goto)",
        "zh": "机械臂移动 (move/goto)"
      }
    },
    "paired": [
      {
        "id": "vs-aap",
        "method": {
          "en": "StageCraft vs. Agent-as-Policy",
          "zh": "StageCraft 对 Agent-as-Policy"
        },
        "baselineName": {
          "en": "Agent-as-Policy",
          "zh": "Agent-as-Policy"
        },
        "scope": {
          "en": "17 shared",
          "zh": "17 共同成功"
        },
        "actionCalls": {
          "en": "23.6 vs. 38.5",
          "zh": "23.6 对 38.5"
        },
        "armMove": {
          "en": "13.2 vs. 29.8",
          "zh": "13.2 对 29.8"
        },
        "scAction": 23.6,
        "baseAction": 38.5,
        "scMove": 13.2,
        "baseMove": 29.8,
        "moveReductionPct": 55.7
      },
      {
        "id": "vs-gpt6",
        "method": {
          "en": "StageCraft vs. GPT-6 Astra (direct)",
          "zh": "StageCraft 对 GPT-6 Astra（直接控制）"
        },
        "baselineName": {
          "en": "GPT-6 Astra (direct)",
          "zh": "GPT-6 Astra（直接）"
        },
        "scope": {
          "en": "2 shared",
          "zh": "2 共同成功"
        },
        "actionCalls": {
          "en": "26.5 vs. 162.0",
          "zh": "26.5 对 162.0"
        },
        "armMove": {
          "en": "12.5 vs. 162.0",
          "zh": "12.5 对 162.0"
        },
        "scAction": 26.5,
        "baseAction": 162.0,
        "scMove": 12.5,
        "baseMove": 162.0,
        "moveReductionPct": 92.3
      },
      {
        "id": "vs-pi05",
        "method": {
          "en": "StageCraft vs. pi0.5 + GPT-6 Astra",
          "zh": "StageCraft 对 pi0.5 + GPT-6 Astra"
        },
        "baselineName": {
          "en": "pi0.5 + GPT-6 Astra",
          "zh": "pi0.5 + GPT-6 Astra"
        },
        "scope": {
          "en": "4 shared",
          "zh": "4 共同成功"
        },
        "actionCalls": {
          "en": "25.8 vs. 68.5",
          "zh": "25.8 对 68.5"
        },
        "armMove": {
          "en": "14.0 vs. 68.5",
          "zh": "14.0 对 68.5"
        },
        "scAction": 25.8,
        "baseAction": 68.5,
        "scMove": 14.0,
        "baseMove": 68.5,
        "moveReductionPct": 79.6
      }
    ],
    "overall": [
      {
        "id": "sc",
        "isOurs": true,
        "method": {
          "en": "StageCraft (ours)",
          "zh": "StageCraft（本文）"
        },
        "scope": {
          "en": "46 episodes",
          "zh": "46 回合"
        },
        "actionCalls": "25.0 / 27.5",
        "armMove": "13.4 / 15.2",
        "solvedMove": 13.4,
        "allMove": 15.2,
        "solvedAction": 25.0,
        "allAction": 27.5
      },
      {
        "id": "aap",
        "method": {
          "en": "Agent-as-Policy",
          "zh": "Agent-as-Policy"
        },
        "scope": {
          "en": "46 matched",
          "zh": "46 配对"
        },
        "actionCalls": "41.4 / 49.3",
        "armMove": "32.5 / 39.6",
        "solvedMove": 32.5,
        "allMove": 39.6,
        "solvedAction": 41.4,
        "allAction": 49.3
      },
      {
        "id": "gpt6",
        "method": {
          "en": "GPT-6 Astra (direct)",
          "zh": "GPT-6 Astra（直接控制）"
        },
        "scope": {
          "en": "50 episodes",
          "zh": "50 回合"
        },
        "actionCalls": "144.5 / 154.6",
        "armMove": "144.5 / 154.6",
        "solvedMove": 144.5,
        "allMove": 154.6,
        "solvedAction": 144.5,
        "allAction": 154.6
      },
      {
        "id": "pi05",
        "method": {
          "en": "pi0.5 + GPT-6 Astra",
          "zh": "pi0.5 + GPT-6 Astra"
        },
        "scope": {
          "en": "50 episodes",
          "zh": "50 回合"
        },
        "actionCalls": "51.2 / 75.5",
        "armMove": "51.2 / 75.5",
        "solvedMove": 51.2,
        "allMove": 75.5,
        "solvedAction": 51.2,
        "allAction": 75.5
      },
      {
        "id": "hexashell",
        "method": {
          "en": "HexaShell (no skills / skills)",
          "zh": "HexaShell（无 skill / 带 skill）"
        },
        "scope": {
          "en": "1,020 all",
          "zh": "1,020 全部"
        },
        "actionCalls": "161.6 / 134.3",
        "armMove": "~66-69 / ~55-58",
        "solvedMove": 56.5,
        "allMove": 67.5,
        "isRange": true
      }
    ],
    "memorySteps": {
      "sharedCount": 4,
      "stagecraftAvg": 681,
      "agentAsPolicyAvg": 774,
      "reductionPct": 12.0
    }
  },
  "tasks": [
    {
      "task": "arrange_largest_number",
      "family": "arrange_largest_number",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 745,
      "sandboxSteps": 997,
      "minutes": 88.8,
      "pairedMove": {
        "stagecraftActions": 21,
        "stagecraftMoves": 11,
        "baselineActions": 36,
        "baselineMoves": 28
      }
    },
    {
      "task": "arrange_largest_number_random",
      "family": "arrange_largest_number",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "partial",
      "score": 30,
      "nativeSteps": 1049,
      "sandboxSteps": 1976,
      "minutes": 138.0
    },
    {
      "task": "build_tower",
      "family": "build_tower",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 30,
      "nativeSteps": 1049,
      "sandboxSteps": 1283,
      "minutes": 144.5
    },
    {
      "task": "classify_objects",
      "family": "classify_objects",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 771,
      "sandboxSteps": 1084,
      "minutes": 124.9,
      "pairedMove": {
        "stagecraftActions": 32,
        "stagecraftMoves": 14,
        "baselineActions": 50,
        "baselineMoves": 44
      }
    },
    {
      "task": "cover_blocks",
      "family": "cover_blocks",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 465,
      "sandboxSteps": 863,
      "minutes": 82.1,
      "pairedMove": {
        "stagecraftActions": 32,
        "stagecraftMoves": 18,
        "baselineActions": 37,
        "baselineMoves": 29
      },
      "memoryStepPair": {
        "stagecraftSteps": 465,
        "baselineSteps": 499
      }
    },
    {
      "task": "deposit_coin",
      "family": "deposit_coin",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 261,
      "sandboxSteps": 382,
      "minutes": 47.8
    },
    {
      "task": "fasten_screws",
      "family": "fasten_screws",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 1891,
      "sandboxSteps": 2068,
      "minutes": 230.8,
      "pairedMove": {
        "stagecraftActions": 58,
        "stagecraftMoves": 36,
        "baselineActions": 49,
        "baselineMoves": 36
      }
    },
    {
      "task": "fill_egg_holder",
      "family": "fill_egg_holder",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 10,
      "nativeSteps": 699,
      "sandboxSteps": 973,
      "minutes": 108.3
    },
    {
      "task": "fill_pen_holder",
      "family": "fill_pen_holder",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 1099,
      "sandboxSteps": 1785,
      "minutes": 174.7
    },
    {
      "task": "fold_clothes",
      "family": "fold_clothes",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 484,
      "sandboxSteps": 798,
      "minutes": 59.0,
      "pairedMove": {
        "stagecraftActions": 17,
        "stagecraftMoves": 10,
        "baselineActions": 27,
        "baselineMoves": 22
      }
    },
    {
      "task": "fold_clothes_random",
      "family": "fold_clothes",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 495,
      "sandboxSteps": 895,
      "minutes": 133.2
    },
    {
      "task": "hang_mugs",
      "family": "hang_mugs",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 15,
      "nativeSteps": 799,
      "sandboxSteps": 2650,
      "minutes": 170.2
    },
    {
      "task": "hang_mugs_random",
      "family": "hang_mugs",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 799,
      "sandboxSteps": 1398,
      "minutes": 115.7
    },
    {
      "task": "imitate_sorting_sequence",
      "family": "imitate_sorting_sequence",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 1233,
      "sandboxSteps": 1523,
      "minutes": 113.0,
      "pairedMove": {
        "stagecraftActions": 33,
        "stagecraftMoves": 21,
        "baselineActions": 63,
        "baselineMoves": 49
      },
      "memoryStepPair": {
        "stagecraftSteps": 1233,
        "baselineSteps": 1404
      }
    },
    {
      "task": "insert_key",
      "family": "insert_key",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 15,
      "nativeSteps": 299,
      "sandboxSteps": 555,
      "minutes": 60.8
    },
    {
      "task": "insert_tubes",
      "family": "insert_tubes",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 487,
      "sandboxSteps": 693,
      "minutes": 115.4,
      "pairedMove": {
        "stagecraftActions": 36,
        "stagecraftMoves": 20,
        "baselineActions": 26,
        "baselineMoves": 21
      }
    },
    {
      "task": "make_kong",
      "family": "make_kong",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 599,
      "sandboxSteps": 1160,
      "minutes": 96.9
    },
    {
      "task": "make_toast",
      "family": "make_toast",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 1399,
      "sandboxSteps": 2908,
      "minutes": 216.6
    },
    {
      "task": "make_toast_random",
      "family": "make_toast",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "partial",
      "score": 25,
      "nativeSteps": 1399,
      "sandboxSteps": 2288,
      "minutes": 144.9
    },
    {
      "task": "match_and_pick_from_conveyor",
      "family": "match_and_pick_from_conveyor",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 465,
      "sandboxSteps": 603,
      "minutes": 44.2,
      "pairedMove": {
        "stagecraftActions": 8,
        "stagecraftMoves": 7,
        "baselineActions": 46,
        "baselineMoves": 26
      },
      "memoryStepPair": {
        "stagecraftSteps": 465,
        "baselineSteps": 607
      }
    },
    {
      "task": "organize_table",
      "family": "organize_table",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 75,
      "nativeSteps": 999,
      "sandboxSteps": 1509,
      "minutes": 220.9
    },
    {
      "task": "pack_objects_into_box",
      "family": "pack_objects_into_box",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 50,
      "nativeSteps": 1299,
      "sandboxSteps": 1989,
      "minutes": 193.8
    },
    {
      "task": "pack_objects_into_box_random",
      "family": "pack_objects_into_box",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 1135,
      "sandboxSteps": 1519,
      "minutes": 93.5,
      "pairedMove": {
        "stagecraftActions": 26,
        "stagecraftMoves": 15,
        "baselineActions": 91,
        "baselineMoves": 71
      }
    },
    {
      "task": "play_Xylophone",
      "family": "play_Xylophone",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 499,
      "sandboxSteps": 654,
      "minutes": 102.1
    },
    {
      "task": "play_stacking_toy",
      "family": "play_stacking_toy",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 1191,
      "sandboxSteps": 1371,
      "minutes": 258.9
    },
    {
      "task": "play_tic_tac_toe",
      "family": "play_tic_tac_toe",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 75,
      "nativeSteps": 1099,
      "sandboxSteps": 1364,
      "minutes": 123.1
    },
    {
      "task": "plug_in_charger",
      "family": "plug_in_charger",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 399,
      "sandboxSteps": 436,
      "minutes": 72.7
    },
    {
      "task": "pour_balls_into_vase",
      "family": "pour_balls_into_vase",
      "capability": "Precision",
      "capabilityZh": "精确操作",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 599,
      "sandboxSteps": 1122,
      "minutes": 109.7
    },
    {
      "task": "pour_liquid_into_cup",
      "family": "pour_liquid_into_cup",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 399,
      "sandboxSteps": 1304,
      "minutes": 92.0
    },
    {
      "task": "pour_liquid_into_cup_random",
      "family": "pour_liquid_into_cup",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 254,
      "sandboxSteps": 841,
      "minutes": 62.3
    },
    {
      "task": "press_by_number",
      "family": "press_by_number",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 443,
      "sandboxSteps": 668,
      "minutes": 78.4
    },
    {
      "task": "push_T",
      "family": "push_T",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 222,
      "sandboxSteps": 252,
      "minutes": 51.9,
      "pairedMove": {
        "stagecraftActions": 13,
        "stagecraftMoves": 9,
        "baselineActions": 11,
        "baselineMoves": 7
      }
    },
    {
      "task": "push_T_random",
      "family": "push_T",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 483,
      "sandboxSteps": 780,
      "minutes": 90.8,
      "pairedMove": {
        "stagecraftActions": 28,
        "stagecraftMoves": 11,
        "baselineActions": 8,
        "baselineMoves": 6
      }
    },
    {
      "task": "put_bottles_into_dustbin",
      "family": "put_bottles_into_dustbin",
      "capability": "Long-Horizon",
      "capabilityZh": "长程",
      "variant": "standard",
      "solved": false,
      "status": "partial",
      "score": 40,
      "nativeSteps": 699,
      "sandboxSteps": 1319,
      "minutes": 110.7
    },
    {
      "task": "sort_nesting_dolls_by_size",
      "family": "sort_nesting_dolls_by_size",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 939,
      "sandboxSteps": 1290,
      "minutes": 102.4,
      "pairedMove": {
        "stagecraftActions": 29,
        "stagecraftMoves": 15,
        "baselineActions": 61,
        "baselineMoves": 49
      }
    },
    {
      "task": "sort_nesting_dolls_by_size_random",
      "family": "sort_nesting_dolls_by_size",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 964,
      "sandboxSteps": 1451,
      "minutes": 100.1
    },
    {
      "task": "stack_blocks",
      "family": "stack_blocks",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 402,
      "sandboxSteps": 485,
      "minutes": 50.1,
      "pairedMove": {
        "stagecraftActions": 10,
        "stagecraftMoves": 6,
        "baselineActions": 19,
        "baselineMoves": 15
      }
    },
    {
      "task": "stack_blocks_random",
      "family": "stack_blocks",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 470,
      "sandboxSteps": 666,
      "minutes": 50.8,
      "pairedMove": {
        "stagecraftActions": 12,
        "stagecraftMoves": 6,
        "baselineActions": 24,
        "baselineMoves": 19
      }
    },
    {
      "task": "stack_bowls",
      "family": "stack_bowls",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 492,
      "sandboxSteps": 981,
      "minutes": 66.8,
      "pairedMove": {
        "stagecraftActions": 11,
        "stagecraftMoves": 7,
        "baselineActions": 16,
        "baselineMoves": 13
      }
    },
    {
      "task": "stack_bowls_random",
      "family": "stack_bowls",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 724,
      "sandboxSteps": 1070,
      "minutes": 90.9,
      "pairedMove": {
        "stagecraftActions": 14,
        "stagecraftMoves": 8,
        "baselineActions": 31,
        "baselineMoves": 26
      }
    },
    {
      "task": "store_laptop_and_headphones",
      "family": "store_laptop_and_headphones",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 799,
      "sandboxSteps": 1463,
      "minutes": 156.6
    },
    {
      "task": "store_laptop_and_headphones_random",
      "family": "store_laptop_and_headphones",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "partial",
      "score": 20,
      "nativeSteps": 799,
      "sandboxSteps": 1127,
      "minutes": 161.0
    },
    {
      "task": "swap_T",
      "family": "swap_T",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 399,
      "sandboxSteps": 610,
      "minutes": 70.5
    },
    {
      "task": "swap_blocks",
      "family": "swap_blocks",
      "capability": "Memory",
      "capabilityZh": "记忆",
      "variant": "standard",
      "solved": true,
      "status": "solved",
      "score": 100,
      "nativeSteps": 560,
      "sandboxSteps": 715,
      "minutes": 77.3,
      "pairedMove": {
        "stagecraftActions": 22,
        "stagecraftMoves": 10,
        "baselineActions": 59,
        "baselineMoves": 45
      },
      "memoryStepPair": {
        "stagecraftSteps": 560,
        "baselineSteps": 586
      }
    },
    {
      "task": "sweep_blocks",
      "family": "sweep_blocks",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "standard",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 999,
      "sandboxSteps": 2393,
      "minutes": 203.2
    },
    {
      "task": "sweep_blocks_random",
      "family": "sweep_blocks",
      "capability": "Generalization",
      "capabilityZh": "泛化",
      "variant": "random",
      "solved": false,
      "status": "zero",
      "score": 0,
      "nativeSteps": 999,
      "sandboxSteps": 1461,
      "minutes": 136.1
    }
  ],
  "executionVideo": {
    "src": "assets/stagecraft-execution-demo.mp4",
    "poster": "assets/stagecraft-execution-poster.jpg",
    "duration": 48.0,
    "resolution": "1280x720",
    "fps": 30,
    "sizeMB": 6.11,
    "title": {
      "en": "End-to-End Execution Workflow",
      "zh": "端到端执行工作流实录"
    },
    "subtitle": {
      "en": "Real DA3 RoboDojo & Isaac Sim recordings: online 3D reconstruction, catching and resetting unsafe trials in sandbox, verified gate transfer, and solved multi-task rollouts.",
      "zh": "基于真实 DA3 RoboDojo 与 Isaac Sim 评测实录：在线三维重建、沙箱拦截失败并零代价重置、安全门控放行与多任务端到端完成。"
    },
    "chapters": [
      {
        "id": "reconstruct",
        "start": 0,
        "end": 10,
        "tone": "cobalt",
        "tag": "2.5x",
        "title": {
          "en": "Observe & Reconstruct 3D Scene",
          "zh": "观测与三维场景重建"
        },
        "caption": {
          "en": "Head + dual wrist RGB and DA3 metric depth reconstruct an editable OpenUSD sandbox (classify_objects) with 1:1 kinematic and geometric alignment.",
          "zh": "基于头部与双腕 RGB 及 DA3 米制深度在线重建可编辑 OpenUSD 物理沙箱（classify_objects），实现 1:1 运动学与几何对齐。"
        }
      },
      {
        "id": "rehearse-reset",
        "start": 10,
        "end": 24,
        "tone": "amber",
        "tag": "3x",
        "title": {
          "en": "Sandbox Rehearsal — Catch & Reset",
          "zh": "沙箱预演 — 拦截失败并重置"
        },
        "caption": {
          "en": "In stack_bowls, two unsafe bowl transits (dropped & tipped) are caught and instantly reset in the sandbox at zero physical cost before Trial 3 passes the Tri-Gate.",
          "zh": "在 stack_bowls 任务中，两次不安全轨迹（滑落与倾倒）在沙箱内被即时拦截并零物理代价重置，直至第 3 次预演通过三重安全门控。"
        }
      },
      {
        "id": "gate-execute",
        "start": 24,
        "end": 36,
        "tone": "emerald",
        "tag": "1.5x",
        "title": {
          "en": "Verified Gate -> Guarded Execution",
          "zh": "安全门控放行 -> 受保护实体执行"
        },
        "caption": {
          "en": "Synchronized self-built sandbox plan vs. guarded real-robot execution on stack_bowls, completing all three stacked bowls cleanly (Score 100/100).",
          "zh": "自建沙箱已验证规划与受控机器人执行逐帧同步对比，在 stack_bowls 任务上平稳完成三碗叠放（100/100 满分）。"
        }
      },
      {
        "id": "solved-rollouts",
        "start": 36,
        "end": 48,
        "tone": "teal",
        "tag": "1.7×–2.5×",
        "title": {
          "en": "End-to-End Solved Rollouts",
          "zh": "端到端成功任务回放"
        },
        "caption": {
          "en": "Fluid, uninterrupted real-robot rollouts through 100/100 completion on deformable garment folding (fold_clothes, 1.7×) and multi-object bimanual sorting (classify_objects, 2.5×).",
          "zh": "流畅完整的真机端到端满分回放：双臂柔性衣物折叠（fold_clothes，1.7×）与多物体双臂分类入盒（classify_objects，2.5×），均以 100/100 完整收官。"
        }
      }
    ]
  }
};
