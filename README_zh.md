<h1 align="center">StageCraft</h1>

<p align="center"><strong>先预演，再行动：面向机器人操作的闭环场景重建</strong></p>

<p align="center">
  中文 &nbsp;｜&nbsp; <a href="README.md">English</a>
</p>

<p align="center">
<img src="https://img.shields.io/badge/python-3.11+-5be.svg" alt="Python 3.11+">
<a href="./LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License: Apache-2.0"></a>
<a href="https://arxiv.org/abs/2612.04330"><img src="https://img.shields.io/badge/arXiv-2612.04330-b31b1b.svg" alt="arXiv"></a>
<a href="https://github.com/yy-yi/StageCraft/pulls"><img src="https://img.shields.io/badge/PR-welcome-55EB99.svg" alt="PRs welcome"></a>
<a href="https://github.com/yy-yi/StageCraft/stargazers"><img src="https://img.shields.io/github/stars/yy-yi/StageCraft?style=flat&logo=github&cacheSeconds=60" alt="GitHub Stars"></a>
<a href="https://colalab.net/projects/stagecraft/"><img src="https://img.shields.io/badge/Website-StageCraft-FB8C2E?style=flat&logo=googlechrome&logoColor=white" alt="项目主页"></a>
</p>

<p align="center">
<a href="https://colalab.net/projects/stagecraft/">🌐 项目主页</a> &nbsp;｜&nbsp;
<a href="https://arxiv.org/abs/2612.04330">📄 arXiv 论文</a> &nbsp;｜&nbsp;
<a href="https://colalab.net/projects/stagecraft/assets/stagecraft-paper-en.pdf">📑 论文 PDF</a> &nbsp;｜&nbsp;
<a href="#benchmark-results">📊 评测结果</a> &nbsp;｜&nbsp;
<a href="#citation">📝 引用</a>
</p>

> ⭐ 如果 StageCraft 对你的研究有帮助，欢迎点击右上角的 "Star" 按钮支持我们，这是我们持续前进的动力！

![StageCraft 论文总览：相机观测、重建三维场景与基准评测对比](docs/figures/stagecraft-teaser.png)

## 📝 简介

StageCraft 让机器人在真正行动前**先在三维仿真沙箱中预演动作**。智能体从三路标定相机观测出发，在可重置的 Isaac 沙箱中构建可编辑的含关节三维场景，对候选动作进行预演、审查与修正，仅将通过审查与速度护栏检验的轨迹下发至 RoboDojo 目标机器人执行。本仓库包含 StageCraft 的完整实现以及论文中评测的全部 46 个任务实例。

<a id="benchmark-results"></a>

## 📊 复现论文表格

在项目根目录下使用 Python 3.11 及以上版本运行以下命令即可汇总仓库内附带的 CSV 评测记录（仅依赖 Python 标准库）：

```bash
python experiments/summarize.py
```

| 统计口径 | 成功率 | 终局平均得分 (/100) |
|---|---:|---:|
| 46 个任务实例等权平均 | 21/46 (45.65%) | 54.02 |
| 四类能力宏平均（等权） | 44.79% | 53.91 |
| 按基准计划评测次数加权 | 44.12% | 53.38 |

所有任务实例均采用 `layout 0` 与 `seed 0`。在 25 个未完全成功的实例中，有 11 个获得部分得分、14 个得分为 0；加权行基于上述 46 次评测结果外推计算。该脚本同时读取已发布的原生控制步数与运动指令次数配对表。详见 [单任务结果与对比数据表](experiments/robodojo_results/)。

![46 个任务实例的运行耗时分布与原生/沙箱控制步对比](docs/figures/robodojo-runtime.png)

*成功回合的中位耗时为 88.8 分钟，未成功回合的中位耗时为 133.2 分钟；右图中每个点代表一个独立评测回合。*

## 🚀 环境配置

### 安装 StageCraft

在仓库根目录下使用 [uv](https://github.com/astral-sh/uv) 创建 Python 3.11 环境。前两条命令用于安装项目及工具链，最后一条命令验证命令行工具是否可用：

```bash
uv sync --frozen --python 3.11
source .venv/bin/activate
stagecraft --version
```

只要环境中可用 GNU `patch`，即可直接在 CPU 上检查单个任务的论文评测配置（输出所选协议、模型、布局与随机种子，无需 API 密钥）：

```bash
python experiments/run_robodojo.py --task hang_mugs --check
```

### 准备仿真与深度估计环境

运行在线回合需要配备两张可用 NVIDIA GPU 的 Linux 主机。请在启动前准备好以下外部运行时与模型权重，并分别使用对应仿真器自带的 Python 环境以保证 CUDA 与物理引擎库版本一致：

| 组件 | 安装说明 |
|---|---|
| 源机器人环境 | 安装 RoboDojo 官方评测客户端、基准资产及兼容版本的 XPolicyLab。宿主机需安装 NumPy、SciPy、Pillow、PyYAML、Requests、MCP 1.x 与 Uvicorn；XPolicyLab 通信桥两端需安装 `msgpack-numpy`，策略服务端需 `websockets>=13`。[RoboDojo](https://github.com/RoboDojo-Benchmark/RoboDojo) · [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab) |
| 预演沙箱 | 在包含 cuRobo 与 OpenUSD 的 Isaac Sim Python 环境中部署 EVA-SIM 场景后端，并从 EVA-RSI 仓库获取 ARX X5 与 D405 资产。 |
| 感知模块 | 在独立的 GPU 环境中安装 Depth Anything 3 并下载 `DA3NESTED-GIANT-LARGE-1.1` 权重；同时准备用于物体分割的 SAM 3 权重与运行环境。[Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) |
| 智能体运行时 | 在宿主机安装 Codex CLI 与 PRoot，并配置支持 Responses 接口的 GPT-6 Astra 模型服务端点。 |

在启动评测的 Shell 中导出以下环境变量（将示例路径替换为本机绝对路径）：

```bash
export STAGECRAFT_ROBODOJO_ROOT=/path/to/RoboDojo
export STAGECRAFT_XPOLICYLAB_ROOT="$STAGECRAFT_ROBODOJO_ROOT/XPolicyLab"
export STAGECRAFT_ROBODOJO_PYTHON="$STAGECRAFT_ROBODOJO_ROOT/.venv/bin/python"
export STAGECRAFT_SIM_ROOT=/path/to/EVA-SIM
export STAGECRAFT_SIM_PYTHON=/path/to/isaac-env/bin/python
export STAGECRAFT_DA3_ROOT=/path/to/Depth-Anything-3
export STAGECRAFT_DA3_PYTHON=/path/to/da3-env/bin/python
export STAGECRAFT_DA3_MODEL=/path/to/DA3NESTED-GIANT-LARGE-1.1
export STAGECRAFT_SAM3_CHECKPOINT=/path/to/sam3.pt
```

使用支持 OpenUSD 的解释器安装机械臂与相机 USD 资产（脚本会校验 6 个臂关节、2 个夹爪关节及腕部相机），随后确认深度估计环境可正常导入 DA3 且可见 CUDA：

```bash
"$STAGECRAFT_SIM_PYTHON" assets/robots/arx_x5_dual/install_assets.py /path/to/eva-rsi
"$STAGECRAFT_DA3_PYTHON" -c 'import torch, depth_anything_3; assert torch.cuda.is_available()'
```

### 连接模型接口

配置模型服务商提供的 Base URL，并在 Bash 中安全输入或通过密钥管理器注入 `STAGECRAFT_API_KEY`：

```bash
export STAGECRAFT_API_BASE_URL=https://your-endpoint.example/v1
export STAGECRAFT_MODEL=gpt-6-astra
read -rsp 'Model API key: ' STAGECRAFT_API_KEY
echo
export STAGECRAFT_API_KEY
```

启动器默认从 `PATH` 查找 `codex` 与 `proot`，也可通过 `STAGECRAFT_CODEX_BIN` 或 `STAGECRAFT_PROOT` 指定绝对路径；若 Codex 部署需要本地模型目录，可设置 `STAGECRAFT_CODEX_CATALOG`。

## 🤖 运行 RoboDojo 评测回合

以论文中的 `hang_mugs` 任务（`layout 0`、`seed 0`）为例：GPU 0 运行源仿真环境与预演沙箱，GPU 1 运行 DA3，可通过 `--gpu` 与 `--depth-gpu` 指定其他空闲卡对：

```bash
python experiments/run_robodojo.py --task hang_mugs --gpu 0 --depth-gpu 1
```

查看全部任务清单并在同一对 GPU 上串行运行全部 46 个任务实例：

```bash
python experiments/run_robodojo.py --all --check
python experiments/run_robodojo.py --all --gpu 0 --depth-gpu 1
```

启动器会在 `work_dirs/paper-runs/` 下打印批次目录：`<batch>/<task>/launcher.log` 记录进程输出，`<batch>/<task>/logs/` 保存回合日志。每个任务拥有独立资产与缓存，可通过 `--output DIR` 自定义输出根目录或通过 `--config host.local.py` 覆写主机配置。仓库内置数据可精确复现论文表格，重新发起的模型在线运行可能产生不同轨迹。

## 🧪 评测协议

![RoboDojo 叠碗任务预演与修正：长距离搬运时碗体滑脱，智能体复位沙箱、缩短路径并执行修正后动作](docs/figures/method-sandbox-gate.png)

*在该次实录的叠碗尝试中，碗在长距离搬运时发生滑脱；智能体复位沙箱并改用更短路径，最右侧画面展示了修正后的轨迹在源机器人上的执行结果。*

论文评测统一使用高推理强度的 GPT-6 Astra、三路标定 RGB 图像、处理分辨率为 504 的 DA3 估计深度、任务完整 Direct EEF 配方以及 7 项按需调用的内置技能。每个任务启动时经验库均为空。历史评测跨越三个运行时协议版本，启动器会自动匹配各任务记录的对应版本：

| 协议版本 | 论文实例数 | 记录行为 |
|---|---:|---|
| `initial-atomic` | 10 | 将接近与观测动作同经审查的操作片段分离 |
| `fine-actions` | 23 | 针对交接与精细接触动作增加额外审查 |
| `ready-atomic` | 13 | 沿用精细动作审查，并以原子方式发布沙箱就绪状态 |

[协议分配表](experiments/protocols/instances.csv) · [论文评测配置](configs/launch/evaluation/robodojo.py) · [场景与动作实现](src/pyrualean/scene/) · [任务说明](assets/evaluations/) · [内置技能](assets/skills/builtin/)

## 🙏 致谢

感谢 [PyRUA-Lean 贡献者](https://github.com/DAGroup-PKU/PyRUA-Lean) 提供的机器人编程接口，StageCraft 在其基础上构建。上游署名与许可条款详见 [NOTICE](NOTICE) 与 [LICENSE](LICENSE)。RoboDojo、XPolicyLab、仿真器与预训练权重均遵循其各自原始许可协议。

<a id="citation"></a>

## 📝 引用

```bibtex
@misc{yi2026rehearseactclosedloopscene,
      title={Rehearse Before You Act: Closed-Loop Scene Reconstruction for Robotic Manipulation},
      author={Yang Yi and Heqing Yang and Haojun Xu and Linjiang Huang and Si Liu},
      year={2026},
      eprint={2612.04330},
      archivePrefix={arXiv},
      primaryClass={cs.RO},
      url={https://arxiv.org/abs/2612.04330},
}
```
