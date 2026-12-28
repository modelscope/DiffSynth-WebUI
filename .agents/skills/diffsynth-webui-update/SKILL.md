---
name: diffsynth-webui-update
description: 将 DiffSynth-WebUI 的 Studio 子模块同步至官方最新版本，根据新增或修改的 LoRA 训练脚本（model_training/lora/*.sh）更新模型配方、数据集模板、字段说明、训练后采样、前端和中英文支持列表，并验证接入结果。
---

# 更新 DiffSynth-WebUI 支持的训练模型

默认依次完成六步。第 1、2 步确定本次要接入哪些脚本，第 3–5 步逐个模型落实配置，第 6 步统一验收。

用户指定模型或版本时以指定范围为准。仅更新子模块时执行第 1 步和第 6 步的兼容性检查。仅分析时使用现有源码，跳过版本切换、文件修改和训练。

## 1. 更新 Studio 子模块

在 DiffSynth-WebUI 根目录使用 WebUI 的 Python 环境。按 [子模块更新说明](references/git-workflow.md) 第 1、2 节记录旧版本和配方报告，获取官方默认分支的最新提交，更新内置 `DiffSynth-Studio` 并核实 SHA。保留用户工作区的已有改动。

**本步结果**为更新前 WebUI 固定的提交 `BASE`、已核实的目标提交 `TARGET`、实际使用的源码目录 `STUDIO` 和临时报告目录 `WORK`。后续命令沿用同一终端。若只能使用外部源码验证，交付时说明内置子模块尚未更新。

## 2. 列出需要新增或修改的训练配方

从 `examples/<model-architecture-name>/model_training/lora/<训练脚本>.sh` 查找 LoRA 训练示例。区分以下三类文件。

| Studio 文件 | 用途 |
|---|---|
| `model_training/lora/*.sh` | 发现模型变体，读取训练命令、权重和数据集。配方的 `source_script` 指向它 |
| `model_training/train.py` | 核实参数默认值、数据读取和训练逻辑。配方的 `train_script` 指向 Shell 命令实际调用的 Python 入口 |
| `model_training/validate_lora/*.py` | 确认训练完成后如何加载 LoRA 和生成样本 |

运行 [配方检查脚本](scripts/check_recipes.py) 比较 `BASE` 和 Studio 当前提交。仅分析时可在已初始化的仓库中省略 `--base "$BASE"` 做全量检查。

```bash
CHECK=.agents/skills/diffsynth-webui-update/scripts/check_recipes.py
export DIFFSYNTH_STUDIO_ROOT="${STUDIO:-$PWD/DiffSynth-Studio}"
python "$CHECK" --base "$BASE"
```

- `CHANGE A` 表示新增脚本。查找相同 `source_script`、权重和任务，决定新增还是复用。
- `CHANGE M` 表示脚本已修改。逐项比较现有配方，保留无关的用户配置。
- `CHANGE D` 表示脚本已移除。结合 `git diff -M` 核实是否改名，检查已有任务依赖后再处理。
- `No direct source_script match` 表示尚未直接匹配的脚本。区分本次新增和历史缺口。检查工具会跳过明确暂缓接入的脚本。

没有可靠比较基线时，全量核对脚本和配方。若公共训练入口、数据加载器或 Pipeline 有变化，也要复查受影响的现有模型。即使配方检查暂时失败，仍可用 Git 和源码定位变更。

**本步结果**是一份接入清单，每项写明脚本、对应配方、处理方式和理由。只对需要新增或修改的项继续第 3–5 步。

## 3. 根据 Studio 示例编写训练配置

每份配方放在 `training_ui/model_configs/<family>/<variant>/default.json`。[recipes.py](../../../training_ui/diffsynth_webui/training/recipes.py) 自动发现这些文件。新配方使用全局唯一的 `name`，更新已有配方时保留原名。

1. **确定配方数量**。权重、训练入口和固定参数相同，仅输入字段不同的任务共用一份配方。需要分别选择的不同权重或量化变体单独配置。区分互斥的示例与前后依赖的训练阶段。
2. **填写参数**。以 `.sh` 中的显式参数为准，缺省值查 Python 入口及公共参数解析器。同类配方用于参考结构。按 [训练参数对照表第 1 节](references/webui.md) 配置模型行、LoRA 目标、分辨率、帧数、学习率、训练轮数等。解释与示例有意保留的差异。
3. **配置阶段**。单阶段使用 `"stages": [{}]`。多阶段对照 [阶段说明第 3 节](references/webui.md) 核实权重子集、缓存交接及输出路径。[LTX-2.5](../../../training_ui/model_configs/ltx2/LTX-2.5-T2AV-splited/default.json) 展示预处理与训练，[Wan2.2](../../../training_ui/model_configs/wanvideo/Wan2.2-T2V-A14B/default.json) 展示两个模块分别训练。
4. **配置训练后采样**。按 [采样说明第 4 节](references/webui.md) 对照验证脚本，核对 Pipeline、输入、LoRA 挂载模块、checkpoint 和输出类型。只为实际训练出 LoRA 的阶段加载对应权重。无法确认采样路径时说明限制。

优先复用现有逻辑。若接入需要较大的专用适配，说明缺少的能力及影响，先完成其他可独立接入的模型。

## 4. 为每种训练任务设计 dataset_schemas

按 [数据集字段判定流程第 2 节](references/webui.md) 对照示例数据、Python 数据加载器和模型实际读取的字段。每份配方都用非空 `dataset_schemas` 数组，第一项为默认模板。

| 配置 | 需要确定的内容 |
|---|---|
| `template` | 从 [TEMPLATES](../../../training_ui/diffsynth_webui/datasets/schema.py) 选择与任务及主媒体匹配的模板。仅在现有模板无法表达时新增 |
| `fields` | 主媒体与 `prompt` 默认已有。列全模型需要的辅助字段，区分必填、可选、单值、列表和自动派生项 |
| `dataset`、`include` | 指向 ModelScope 示例数据集及其子目录。核对实际 metadata、媒体路径与字段格式 |

例如 [FLUX.2-klein-base-4B](../../../training_ui/model_configs/flux2/FLUX.2-klein-base-4B/default.json) 共用一份配方，三个模板生成不同的训练记录。

| 模板 | 训练快照中的 `edit_image` | 训练命令 |
|---|---|---|
| `text_to_image` | 无 | 省略 `--extra_inputs` |
| `image_edit` | 单张图片路径 | `--extra_inputs edit_image` |
| `multi_edit` | 有序图片路径列表 | `--extra_inputs edit_image` |

`training_args.data_file_keys` 保留基础文件键和模型专用媒体键。`defaults.extra_inputs` 默认留为 `null` 或省略，由训练快照推断。检查自动派生项不要求用户上传。

## 5. 更新前端和中英文支持列表

| 本次变化 | 修改位置与要求 |
|---|---|
| 新模型家族 | 在 [任务页](../../../training_ui/nextjs_app/frontend/src/app/tasks/new/page.tsx) 的 `MODEL_FAMILY_LABELS` 注册正式显示名。已有家族的新变体通过 `GET /api/recipes` 自动列出 |
| 新数据集字段 | 在 [datasets/schema.py](../../../training_ui/diffsynth_webui/datasets/schema.py) 的 `DESCRIPTIONS` 添加简洁英文解释，保留字段原名。仅特定模型语义不同时用局部 `description` |
| 通用示例无法正确表示新字段 | 在 [schema.ts](../../../training_ui/nextjs_app/frontend/src/features/datasets/schema.ts) 补充 `exampleValues` 或 `examplePrompts`，核对 JSONL 和 Folder 两种示例 |
| 新增或漏列的模型家族 | 按媒体类型同步 [英文 README](../../../README.md#supported-model-families) 和 [中文 README](../../../README_zh.md#支持的模型系列)。沿用家族粒度，避免重复列出变体 |

## 6. 验证并交付

**逐个配方检查**。将下面的名称替换为配方的 `name`。安装前端依赖后加 `--frontend`，调用 [前端检查脚本](scripts/check_frontend.cjs) 核对家族显示名、JSONL 及 Folder 示例。

```bash
python "$CHECK" --frontend FLUX.2-klein-base-4B
```

对照原始 `.sh` 检查命令和快照。`full` 覆盖所有输入，有额外可选字段时 `required` 只填必填项。报告中的 `<dataset>` 和 `<run>` 表示临时路径。占位文件只用于离线验证，不证明媒体可解码或模型能训练。

**验证实际界面和运行结果**。在隔离目录中按任务和资源范围检查以下内容。

- Training Datasets 能选到对应模板和模型。检查字段说明、Studio example 的导入、预览和保存。
- New Task 的默认值正确，命令预览与训练脚本一致。修改前端时在 `training_ui/nextjs_app/frontend` 执行 `npm run typecheck`。
- 有真实数据和算力时执行短训练，检查 `metadata.jsonl`、`training_config.json`、日志、checkpoint 和采样产物。分别报告训练与采样结果。

**全量复查**。对比更新前后的报告，确认每个新增脚本都有处理结论。缺少前端依赖时去掉 `--frontend` 并说明未验证项。没有可靠基线时省略 `--base "$BASE"`。

```bash
python "$CHECK" --frontend --base "$BASE"
python "$CHECK" --report > "$WORK/after.txt"
diff -u "$WORK/before.txt" "$WORK/after.txt"
git diff --check
git status --short --untracked-files=all
```

逐项确认报告差异，区分已有问题与本次引入的问题。按 [子模块交付检查](references/git-workflow.md) 核对实际提交。交付时列出版本变化、脚本与配方对应关系、模板和采样支持、验证范围及未完成项。仅在用户授权范围内提交或推送。
