<h1 align="center">StageCraft</h1>

<p align="center"><strong>Rehearse Before You Act: Closed-Loop Scene Reconstruction for Robotic Manipulation</strong></p>

<p align="center">
  <a href="README_zh.md">中文</a> &nbsp;｜&nbsp; English
</p>

<p align="center">
<img src="https://img.shields.io/badge/python-3.11+-5be.svg" alt="Python 3.11+">
<a href="./LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue.svg" alt="License: Apache-2.0"></a>
<a href="https://arxiv.org/abs/2612.04330"><img src="https://img.shields.io/badge/arXiv-2612.04330-b31b1b.svg" alt="arXiv"></a>
<a href="https://github.com/yy-yi/StageCraft/pulls"><img src="https://img.shields.io/badge/PR-welcome-55EB99.svg" alt="PRs welcome"></a>
<a href="https://github.com/yy-yi/StageCraft/stargazers"><img src="https://img.shields.io/github/stars/yy-yi/StageCraft?style=flat&logo=github&cacheSeconds=60" alt="GitHub Stars"></a>
<a href="https://colalab.net/projects/stagecraft/"><img src="https://img.shields.io/badge/Website-StageCraft-FB8C2E?style=flat&logo=googlechrome&logoColor=white" alt="Project Page"></a>
</p>

<p align="center">
<a href="https://colalab.net/projects/stagecraft/">🌐 Project Page</a> &nbsp;｜&nbsp;
<a href="https://arxiv.org/abs/2612.04330">📄 arXiv Paper</a> &nbsp;｜&nbsp;
<a href="https://colalab.net/projects/stagecraft/assets/stagecraft-paper-en.pdf">📑 Paper PDF</a> &nbsp;｜&nbsp;
<a href="#benchmark-results">📊 Benchmark Results</a> &nbsp;｜&nbsp;
<a href="#citation">📝 Citation</a>
</p>

> ⭐ If StageCraft helps your research, please click the "Star" button in the upper right corner. It keeps us going!

![StageCraft paper overview with camera observations, reconstructed scenes, and benchmark comparisons](docs/figures/stagecraft-teaser.png)

## 📝 Introduction

StageCraft lets a robot **rehearse a motion before acting**. From three camera views, the agent builds an editable articulated 3D scene in a resettable Isaac sandbox, tests a candidate motion, and reviews its outcome before sending vetted, velocity-guarded trajectories to the source robot in RoboDojo. This repository contains the implementation and all 46 task entries used in the paper.

<a id="benchmark-results"></a>

## 📊 Reproduce the paper tables

From the project root, run the following with Python 3.11 or later. The summary reads the included CSVs and requires only the standard library.

```bash
python experiments/summarize.py
```

| Aggregation | Success | Mean terminal score (/100) |
|---|---:|---:|
| Each of the 46 entries weighted equally | 21/46 (45.65%) | 54.02 |
| Each of the four capabilities weighted equally | 44.79% | 53.91 |
| Entries weighted by the benchmark’s planned evaluation counts | 44.12% | 53.38 |

All entries use layout 0 and seed 0. Of the 25 unsuccessful entries, 11 earned partial credit and 14 scored zero. The weighted row extrapolates from these same 46 trials. The summary also reads the released matched-pair tables for native steps and motion-command counts. [Per-trial results and comparison tables](experiments/robodojo_results/)

![Elapsed-time distributions and native versus sandbox control steps for the 46 task entries](docs/figures/robodojo-runtime.png)

*Successful episodes took a median of 88.8 minutes. Unsuccessful episodes took 133.2 minutes. Each point in the right panel represents one episode.*

## 🚀 Environment setup

### Install StageCraft

From the root of the StageCraft checkout, create a Python 3.11 environment with [uv](https://github.com/astral-sh/uv). The first two commands install the project and its Python tools. The last command checks the installed CLI.

```bash
uv sync --frozen --python 3.11
source .venv/bin/activate
stagecraft --version
```

With GNU `patch` on your path, you can already inspect the paper configuration for one task. The output identifies the selected protocol, model, layout, and seed. This configuration check runs on CPU and requires no API credential.

```bash
python experiments/run_robodojo.py --task hang_mugs --check
```

### Prepare the simulation and depth environments

A live episode uses a Linux host with two available NVIDIA GPUs. Prepare the following external runtimes and weights before starting. Use the Python environment supplied by each simulator so that its CUDA and physics libraries match.

| Runtime | What to install |
|---|---|
| Source robot | Install RoboDojo with its official evaluation client, benchmark assets, and compatible XPolicyLab checkout. The host uses NumPy, SciPy, Pillow, PyYAML, Requests, MCP 1.x and Uvicorn. The XPolicyLab bridge needs `msgpack-numpy` on both sides and `websockets>=13` on the policy server. [RoboDojo](https://github.com/RoboDojo-Benchmark/RoboDojo) · [XPolicyLab](https://github.com/XPolicyLab/XPolicyLab) |
| Rehearsal sandbox | Prepare the EVA-SIM scene backend in an Isaac Sim Python environment with cuRobo and OpenUSD. Obtain the ARX X5 and D405 assets from the EVA-RSI checkout. |
| Perception | Install Depth Anything 3 in its own GPU environment and download the `DA3NESTED-GIANT-LARGE-1.1` weights. Supply the SAM 3 checkpoint and its runtime for object segmentation. [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) |
| Agent | Install the Codex CLI and PRoot on the host. Set up access to a Responses-compatible endpoint serving GPT-6 Astra. |

Set the paths below in the shell that will launch the episode. Replace the examples with absolute paths on your host.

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

Install the robot and camera USDs with the OpenUSD-enabled interpreter. The installer checks that the six arm joints, two finger joints, and wrist camera resolve. Then verify that the depth worker can import DA3 and see CUDA.

```bash
"$STAGECRAFT_SIM_PYTHON" assets/robots/arx_x5_dual/install_assets.py /path/to/eva-rsi
"$STAGECRAFT_DA3_PYTHON" -c 'import torch, depth_anything_3; assert torch.cuda.is_available()'
```

### Connect the model

Set the base URL supplied by your model provider. In Bash, enter the key at the hidden prompt or inject `STAGECRAFT_API_KEY` through your existing secret manager.

```bash
export STAGECRAFT_API_BASE_URL=https://your-endpoint.example/v1
export STAGECRAFT_MODEL=gpt-6-astra
read -rsp 'Model API key: ' STAGECRAFT_API_KEY
echo
export STAGECRAFT_API_KEY
```

The launcher finds `codex` and `proot` on `PATH`. Use `STAGECRAFT_CODEX_BIN` or `STAGECRAFT_PROOT` for an explicit executable path. If your Codex deployment requires a local model catalog, set `STAGECRAFT_CODEX_CATALOG` to its path.

## 🤖 Run a RoboDojo episode

Start with the paper's `hang_mugs` task at layout 0, seed 0. GPU 0 runs the source simulator and rehearsal sandbox. GPU 1 runs DA3. Select another idle pair with `--gpu` and `--depth-gpu`.

```bash
python experiments/run_robodojo.py --task hang_mugs --gpu 0 --depth-gpu 1
```

To inspect the full task list and then run all 46 entries serially on the same pair:

```bash
python experiments/run_robodojo.py --all --check
python experiments/run_robodojo.py --all --gpu 0 --depth-gpu 1
```

The launcher prints the batch directory under `work_dirs/paper-runs/`. Open `<batch>/<task>/launcher.log` for the process output and `<batch>/<task>/logs/` for the episode records. Each task has its own assets and cache. Use `--output DIR` for another output root or `--config host.local.py` for host-specific overrides. The bundled results reproduce the paper tables; a fresh model-driven run can follow a different trajectory.

## 🧪 Experiment protocol

![Stacking bowls in RoboDojo: a bowl slips in rehearsal, the agent resets the sandbox, shortens the transfer, and executes the revised motion](docs/figures/method-sandbox-gate.png)

*In this recorded stacking attempt, the bowl slips during a long transfer. The agent resets the sandbox and tries a shorter path. The last view shows the revised motion on the source robot.*

The paper uses GPT-6 Astra at high reasoning effort, three calibrated RGB views, DA3-estimated depth at processing resolution 504, the task’s full Direct EEF recipe, and seven built-in skills available on demand. Each task starts with an empty store for learned experience. Historical trials span three runtime revisions; the launcher selects the revision recorded for each task.

| Protocol | Paper entries | Recorded behavior |
|---|---:|---|
| `initial-atomic` | 10 | Separate approach and observation from reviewed manipulation segments |
| `fine-actions` | 23 | Additional review for handoff and fine contact actions |
| `ready-atomic` | 13 | Same fine-action review with atomic publication of sandbox readiness |

[Protocol selection](experiments/protocols/instances.csv) · [Paper evaluation configuration](configs/launch/evaluation/robodojo.py) · [Scene and action implementation](src/pyrualean/scene/) · [Task guidance](assets/evaluations/) · [Built-in skills](assets/skills/builtin/)

## 🙏 Thanks

We thank the [PyRUA-Lean contributors](https://github.com/DAGroup-PKU/PyRUA-Lean) for the robot programming interface that StageCraft builds on. Upstream attribution and license terms are included in [NOTICE](NOTICE) and [LICENSE](LICENSE). RoboDojo, XPolicyLab, the simulator, and model weights are distributed under their respective terms.

<a id="citation"></a>

## 📝 Citation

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
