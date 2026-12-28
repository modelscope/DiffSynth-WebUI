<div align="center">

# DiffSynth-WebUI

**Diffusion 模型可视化训练工作台**

数据集管理 · AI 自动标注 · 可视化训练配置 · 实时监控 · 训练后采样

基于 [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio) 构建

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Node.js](https://img.shields.io/badge/node-20%2B-green)](https://nodejs.org/)
[![Discord](https://badgen.net//discord/members/Mm9suEeUDc)](https://discord.gg/Mm9suEeUDc)

[English](./README.md) · [简体中文](./README_zh.md)

</div>

<p align="center">
  <img src="https://github.com/user-attachments/assets/c3dfa4d9-e7da-47eb-976a-267100835251" alt="DiffSynth-WebUI" width="100%">
</p>

用浏览器完成 Diffusion LoRA 微调的完整流程：**不写训练脚本、不改 YAML、不用记命令行参数**。
每次运行的配置都会完整保存，可复现、可对比、可随时重跑。

## 功能特性

- **数据集管理** — 创建图像 / 视频 / 音频数据集，导入文件，维护 `metadata.jsonl` 与扩展字段
- **AI 自动标注** — 接入任意 OpenAI 兼容的多模态模型，批量生成或改写样本描述
- **可视化训练配置** — 按模型架构选择训练配方，配置 LoRA、分辨率、Epoch、优化器等
- **训练后采样** — 训练结束自动用最新 Checkpoint 生成样本，直接验证效果
- **实时监控** — 任务状态、启动命令、实时日志、Loss 曲线
- **产物管理** — 在线预览与下载 Checkpoint、样本、日志

<details>
<summary>界面预览</summary>

**数据集与自动标注**

![数据集页面与 AI 自动标注](https://github.com/user-attachments/assets/7b69a05c-0af1-4d07-ae48-68e2515787ba)

**样本扩展字段**

![为样本添加 edit_image 等扩展字段](https://github.com/user-attachments/assets/16ad71fd-c08d-4c9c-9be9-fb615a0269cb)
  

**训练配置**

![新建训练任务的配置页面](https://github.com/user-attachments/assets/b3399b0e-d623-4b67-a1af-20321a603a4c)

**训练任务监控**

![查看训练loss曲线和保存结果](https://github.com/user-attachments/assets/b7e3737b-934b-49f0-bd54-bec0e4f76395)

</details>

## 快速开始

### 安装

> **前置要求**：Node.js ≥ 20（用于构建 Web 前端，可用 `node -v` 检查）

```bash
git clone --recurse-submodules https://github.com/modelscope/DiffSynth-WebUI.git
cd DiffSynth-WebUI
pip install -e DiffSynth-Studio/
pip install -e .
```

### 启动 WebUI

Linux：

```bash
bash training_ui/launch.sh
```

Windows：
```powershell
powershell -ExecutionPolicy Bypass -File .\training_ui\launch_windows.ps1
```

首次启动时，脚本会在缺少 `node_modules` 时安装前端依赖，并构建 Next.js 前端。

默认访问地址：

```text
http://127.0.0.1:8100/dashboard
```

如需修改端口：

```bash
NEXT_PORT=9000 BACKEND_PORT=9001 bash training_ui/launch.sh
```

> 训练任务在独立进程中运行，**关闭浏览器或退出启动脚本都不会中断训练**，重新运行启动脚本即可继续查看任务状态。

### 快速跑通第一个 LoRA

1. **启动并打开** `http://127.0.0.1:8100/dashboard`
2. **Training Datasets → Create Dataset**，选 Image，导入几十张图片
3. 点击 **Auto-Caption** 批量生成描述（需先在 Settings 里配置标注模型），或手动填写 Prompt
4. **New Task**：选模型 → 选 GPU → 选刚建的数据集 → 其余保持默认
5. 点 **Create Task**，进入任务详情页看日志与 Loss 曲线
6. 训练完成后在页面底部下载 `*.safetensors`并查看采样结果

完整选项说明见下方[使用指南](#使用指南)。

## 使用指南

推荐按以下顺序完成首次训练。

### 第一步：配置存储与运行选项

进入 **Settings** 页面，检查以下配置：

| 配置 | 说明 | 默认值 |
| --- | --- | --- |
| Dataset Directory | 数据集及其元数据的保存目录 | `training_ui/data/datasets` |
| Training Output Directory | 任务日志、Checkpoint 和样本的保存目录 | `training_ui/data/outputs` |
| Model Storage Directory | 下载模型的基础目录 | `models` |
| Model Download Source | 模型下载来源：ModelScope 或 Hugging Face | ModelScope |
| Attention Implementation | Attention 实现，留空表示自动选择 | 留空 |

如果需要自动生成数据描述，可在 **Captioning Models** 中添加多模态模型。

### 第二步：准备数据集

1. 在 **Training Datasets** 中输入数据集名称并选择媒体类型。
2. 选择 **Training Template**。**Target Model** 会列出该模板支持的模型。保留 **Any model** 使用模板的默认字段，选择具体模型则使用该模型的字段。选择 **General** 可查看当前媒体类型的全部模型。在 **Dataset format** 中查看字段说明和示例。
3. 点击 **Create Dataset → Import data**，选择下表中的一种方式导入数据。

| 导入方式 | 用途 |
|---|---|
| Files | 上传一个或多个媒体文件，或为已有样本补齐缺失的辅助媒体和提示词 |
| Folder | 上传包含媒体文件和可选标注的本地文件夹 |
| Studio example | 先选择具体的 **Target Model**，再通过 ModelScope SDK 下载该模型和模板对应的 DiffSynth-Studio 示例训练数据集 |

**Files**

默认情况下，每个目标媒体文件创建一条独立样本。已有样本时，可在 **Import as** 中选择辅助媒体字段或 `prompt`，分别上传媒体文件或 UTF-8 编码的 TXT 文件。系统按文件名匹配，忽略扩展名，只补齐缺失的输入。

**Folder**

选择以下三种目录组织方式之一。

- **Media files** 每个符合目标类型的媒体文件对应一条样本。可在 `001.jpg` 旁放置 `001.txt` 提供提示词。若还有需要手动填写的必填辅助字段，请在预览时确认将这些媒体作为训练目标导入，之后再补齐其他字段。
- **Field folders** 将同一字段的所有文件放入以字段名命名的目录，按文件名匹配，忽略扩展名。例如，`image/001.png`、`edit_image/001.jpg` 和可选的 `prompt/001.txt` 组成一条样本。只需提供目标媒体目录，未匹配到目标的辅助文件会跳过。多张参考图可放入 `edit_image/001/`，按文件名排序。
- **Metadata** 在根目录提供一个 `metadata.csv`、`metadata.json` 或 `metadata.jsonl`。使用 **Dataset format** 中的字段名，通过相对路径引用媒体文件。文件名和目录结构可自行安排。

同一目标路径只能对应一条样本。若同一目录下的目标文件仅扩展名不同（如 `001.png` 和 `001.jpg`），请使用 **Metadata** 导入。

导入后，可在 **Grid** 浏览样本，在 **Table** 修改提示词，在 **Editor** 逐条编辑样本，或在 **Metadata** 查看、编辑和导出 `metadata.jsonl`。使用 **Auto-Caption** 自动生成提示词。**Training Readiness** 会自动统计无效样本和空提示词，点击对应项即可筛选样本。

> 磁盘上的目录结构见[数据集格式](#数据集格式)。

### 第三步：创建训练任务

进入 **Tasks**，点击 **New Task**：

1. **Task Information**：填写任务名称并选择 GPU
2. **Model**：选择 Model Architecture 和 Target Model
3. **Model Paths**：使用默认模型仓库，或填写本地模型路径；部分模型可以启用 FP8
4. **LoRA Settings**：选择默认 LoRA 目标模块，或启用自定义目标并设置 Rank
5. **Dataset**：选择数据集、重复次数和分辨率
6. **Training**：设置 Epochs、Learning Rate、Optimizer；需要时填写恢复训练的 Checkpoint
7. **Sampling**：为支持训练后采样的模型添加 Prompt 和其他输入条件
8. 查看 **Launch Command**，确认最终命令后创建任务

分辨率支持两种模式：

- `max_pixels`：使用输入高宽的乘积限制总像素数，例如 `1024 * 1024 = 1048576 px`。
- `height × width`：固定训练输入的高和宽。

创建任务时可以选择立即启动，也可以保存后在任务列表中手动启动。同一个任务可以多次运行，每次运行会创建独立的输出目录。

### 第四步：监控训练

打开任务详情页，可以查看：

- 当前状态与运行时间
- 实际启动命令和完整任务配置
- 实时训练日志
- Loss 曲线
- 当前运行生成的 Checkpoint、最终样本和其他文件

训练运行中可以手动停止任务；停止后可以修改配置并重新启动

### 第五步：使用训练产物

默认输出结构如下：

```text
training_ui/data/outputs/
└── <task-id>_<task-name>/
    └── <run-timestamp>/
        ├── training_config.json
        ├── train.log
        ├── loss.csv
        ├── step-*.safetensors
        └── final_samples/
```

- `training_config.json`：本次运行的用户配置、解析结果和实际命令
- `train.log`：训练标准输出和错误日志
- `loss.csv`：按 `step,key,value` 保存训练指标
- `*.safetensors`：训练得到的模型文件
- `final_samples/`：训练完成后生成的验证样本

## 数据集格式

每个数据集是 `Dataset Directory` 下的一个独立目录。Metadata 和 Studio example 导入保留原始相对路径。Field folders 和编辑器上传的扩展媒体保存在 `_fields/<去掉扩展名的目标相对路径>/<字段名称>/<原始文件名>`。例如 `cats/001.png` 对应 `_fields/cats/001/`。在编辑器中移除或替换媒体并保存后，系统会清理不再使用的目标和附件，保留仍被其他样本引用的文件。同一字段目录内的文件重名时，请先重命名再上传。

```text
training_ui/data/datasets/<dataset-name>/
├── metadata.jsonl
├── 001.jpg
├── 002.jpg
└── _fields/
    └── 002/                          # 样本名（不含扩展名）
        └── edit_image/               # 扩展字段名
            └── input_image.jpg
```

metadata.jsonl 每行一条样本：
```text
{"image": "001.jpg", "prompt": "a cat sitting on a sofa"}
{"image": "002.jpg", "prompt": "make the sofa red", "edit_image": "_fields/002/edit_image/input_image.jpg"}
```

**无需手动裁剪或缩放** —— 训练时会按配置的分辨率自动处理

## 支持的模型系列

### 图像生成模型
- Anima
- Boogu-Image
- ERNIE-Image
- Fibo 2.0
- FLUX.1
- FLUX.2
- FLUX.3
- HiDream-O1-Image
- HiUni
- Ideogram 4
- JoyAI-Image
- Krea 2
- Ming-Image
- MiniMax-H3-Image
- MOSS-Image
- Qwen-Image
- Qwen-Image 2.1
- SenseNova-U1
- Stable Diffusion
- Stable Diffusion XL
- Z-Image

### 视频生成模型
- LingBot-Video
- LTX-2
- MiniMax-H3
- MOVA
- Qwen-Video-Edit
- Wan

### 音频生成模型
- ACE-Step

> 模型本身的能力、显存需求与训练技巧请参考 [DiffSynth-Studio 文档](https://diffsynth-studio-doc.readthedocs.io/zh-cn/latest/)


## 关于 DiffSynth-Studio

DiffSynth-WebUI 与 [DiffSynth-Studio](https://github.com/modelscope/DiffSynth-Studio) 由同一团队维护：
Studio 负责模型实现与训练框架，WebUI 负责把整套训练流程搬进浏览器。
如果你更习惯命令行和 Python 脚本，直接使用 DiffSynth-Studio 即可。

本仓库已包含完整的 DiffSynth-Studio 代码，上游更新会持续同步合并，**安装本仓库即可，无需另外安装**。
