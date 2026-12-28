# 配方字段对照表

按需查阅第 1 节训练参数、第 2 节数据集、第 3 节多阶段和第 4 节采样。下文路径相对于 `training_ui/`，其中 `core/`、`datasets/`、`training/`、`sampling/` 位于 `diffsynth_webui/` 内。

## 1. 从 Studio 脚本建立配方

`diffsynth_webui/training/recipes.py` 的 `_load_all()` 在导入时扫描 `model_configs/*/*/default.json`。优先复制同类任务、相同阶段结构的配方，以 `_load_recipe()` 核对所需键。重复名称或错误配置可能影响全部模型，修改后启动新进程验证。普通变体无需手工登记 Python 配方或前端选项。

先展开 shell 变量，区分 ModelScope 下载、启动器参数与训练参数。WebUI 由 `training/worker.py` 执行 Python 训练命令，工作目录为有效 Studio 根目录。遇到多进程、特殊启动器或非 LoRA 脚本时，先核实是否能表达其行为。

### 1.1 标识和模型装载

| 字段 | 填写方式 |
|---|---|
| `family` | 复用已有家族键。新家族用稳定的目录名和同值家族键供 UI 分组。 |
| `name` | 使用全局唯一的变体名称，与任务持久化的 `model_type` 对应。更新已有配方时保留其标识，仍要支持读取原有任务。 |
| `generation_type` | 取 `image`、`video` 或 `audio`，决定数据集类型及默认采样后缀。音视频以视频作为主数据集时用 `video`，音频通过附加字段表达。 |
| `source_script` | Studio 根目录下的 `examples/<架构>/model_training/lora/<脚本>.sh` 相对路径。 |
| `train_script` | 从同一根目录起算的 Python 训练入口相对路径。 |
| `defaults.model_paths` | 将示例 `--model_id_with_origin_paths` 中每个模型项拆为一行，保留模型 ID、文件模式、子目录和顺序。行字段为 `model_id`、`file_pattern`、`local_path`、`fp8`、`nf4`、`exclude_modules`。发布配方的本地路径通常留空。 |

`commands.py` 以每行的非空 `local_path` 优先，合并本地项为 JSON 数组形式的 `--model_paths`，其余远程项传入 `--model_id_with_origin_paths`。FP8 通过 `--fp8_models` 传递，NF4 和排除模块进入 `--quant_options`。以 Studio 脚本验证量化选项，尤其要区分预量化文件与训练时量化。直接调用 `build_command()` 验证时，传入任务真实使用的 `model_paths`，前端负责将配方的模型行复制到任务配置。

### 1.2 训练默认值与 CLI 对照

| Studio 参数或语义 | WebUI 配方 | 核对点 |
|---|---|---|
| `--lora_rank`、`--lora_target_modules` | `defaults.lora_rank`、`defaults.lora_target_modules`、`defaults.enable_custom_lora_target` | 自定义开关关闭时使用配方目标。脚本传空字符串表示自动匹配时保留它，`commands.py` 会保留 `--lora_target_modules ""`。 |
| `--lora_base_model`、`--remove_prefix_in_ckpt` | `training_args.lora_base_model`、`training_args.remove_prefix_in_ckpt` | 与 LoRA 挂载位置及验证脚本兼容。 |
| `--max_pixels`、`--min_pixels` | `defaults.resolution_mode: "max_pixels"`、`max_pixels`、可选 `min_pixels` | 检查实际预览中的像素预算。UI 会从选择的尺寸计算 `max_pixels`。 |
| 固定 `--height`、`--width` | `defaults.resolution_mode: "hw"`、`height`、`width` | `commands.py` 在固定模式传尺寸。音频配方会禁用该区。 |
| `--num_frames` | `defaults.num_frames` | 视频任务用，核对帧数约束与数据预处理。 |
| `--dataset_repeat`、`--num_epochs`、`--learning_rate` | `defaults.dataset_repeat`、`num_epochs`、`learning_rate` | 新配方保留示例默认值，测试时通过任务值缩小。 |
| `--customized_optimizer` | `defaults.optimizer` | 例如 `"torch.optim.AdamW"`。检查 UI 所选值和训练入口支持的优化器。 |
| `--gradient_accumulation_steps`、`--dataset_num_workers` | `training_args.gradient_accumulation`、`dataset_num_workers` | 配方的梯度累积键是 `gradient_accumulation`。 |
| `--find_unused_parameters`、`--use_gradient_checkpointing` | `training_args.find_unused_parameters`、`use_gradient_checkpointing` | JSON 用布尔值，`commands.py` 仅为 true 的布尔项生成开关。 |
| 其他训练参数，如 `tokenizer_path` | 经训练入口支持后，放在 `training_args` 或实际受支持的 `stages` 覆盖项 | 公共额外参数由 `commands.py` 转成 `--<key> <value>`，相对路径以 Studio 根目录解析。阶段重建对部分参数另有规则。 |

动态注册权重架构时检查 `training_args.extra_model_config_file`。格式为本地 JSON 路径或 `<model_id>:<origin_file_pattern>`，多项用逗号分隔。`resolve_extra_model_config_file()` 在任务值缺失或为 null 时读取配方默认值，显式空串清除默认值。每条训练命令只传一次。采样由 `sampling/worker.py` 在构建 Pipeline 前注册。验证两个入口使用同一份配置。

## 2. 数据集与 extra_inputs

### 2.1 从实际训练数据推导字段

沿着 `示例启动参数 → metadata 一条真实记录 → train.py 中的数据加载器和转换 → 训练模块取值 → Pipeline 消费` 逐个确认字段。每套任务记录原始键、输入形状、是否必填、由谁加载、传给谁、缺失时如何处理。采样接口和示例中偶然出现的列不能单独证明可训练。

| 判断 | 配置动作 |
|---|---|
| 哪个媒体是监督目标 | 用 `generation_type` 表示主媒体，决定 `image`、`video` 或 `audio`。有音轨的视频要核对是否另需 `input_audio`，音轨存在不等于训练会自动使用 |
| 模型需要什么条件 | 看直接索引、缺省分支、`parse_extra_inputs`、数据集算子与实际损失路径。必须由用户提供的条件写 `required: true`。有可用默认值时才允许缺省。`nullable` 用于必须保留 null 的字段 |
| 文件、文本还是参数 | 需要读文件的键用具体媒体类型，跨媒体才用 `media`。文本、数值或结构化参数分别用 `text`、`number`、`json`。核对类型与训练代码一致，尤其是布尔值、对象和嵌套引用 |
| 标量还是列表 | 只有加载器与模型均接受列表时才设 `multiple: true`。`max_count` 需要实现依据。示例仅有一个文件不能证明最多一个。单图和多图编辑使用各自的模板 |
| 从目标媒体派生还是用户上传 | 按训练代码决定。Wan2.2-I2V-A14B 的 `fields: []` 配合 `defaults.derived_extra_inputs: ["input_image"]`，训练从首帧派生。其他模型若读取独立参考图，需列入 `fields` 并配置文件加载 |
| 派生逻辑能否共用 | `derived_extra_inputs`、固定 `extra_inputs`、模型行和训练阶段按整份配方生效。若模板之间需要不同的固定行为，先找可复用配置，确需独立选择时拆分变体 |

### 2.2 为每种训练方式声明 dataset_schemas

每个配方使用非空 `dataset_schemas` 数组，第一项是默认值。即使只有一种训练方式也使用数组。相同权重和训练参数仅因字段不同而产生多种任务时，复用同一配方，每种模板写一项。相同模板键只会匹配首项。需要改变训练入口、模型行或固定参数时分别判断是否拆分变体。

参考 `model_configs/flux2/FLUX.2-klein-base-4B/default.json`。它同时支持 `text_to_image`、`image_edit` 和 `multi_edit`。以下为多图编辑的单个数组元素。单图编辑去掉 `multiple`，模板和示例目录也要相应更新。

```json
{
  "template": "multi_edit",
  "dataset": "DiffSynth-Studio/diffsynth_example_dataset",
  "include": "qwen_image/Qwen-Image-Edit-2511/*",
  "fields": [
    {"name": "edit_image", "type": "image", "required": true, "multiple": true}
  ]
}
```

- `template` 使用 `diffsynth_webui/datasets/schema.py` 的 `TEMPLATES` 键，媒体类型须匹配。带遮罩编辑归入 `image_edit`，图像 ControlNet 使用 `image_control`。优先复用同任务模板。`Any model` 使用稳定的模板默认值，新增模型不用改已有模板。新任务确需新模板时选常用字段布局，核对目录接口和界面。
- `fields` 描述模型实际读取的字段。主媒体和 `prompt` 已隐含，文生图通常填 `[]`。模型的字段列表独立于模板默认辅助字段，需完整列出。按 Studio 读取逻辑选 `image/video/audio/media/text/number/json`，指定 `required`、`multiple` 及真实的 `max_count` 限制。覆盖主媒体可仅指定变化属性，如分层模型的 `image`。补齐说明与页面示例的步骤见 [主流程第 5 节](../SKILL.md)。
- `dataset` 是 ModelScope 数据集 ID，`include` 是该任务示例子目录加 `/*`。`datasets/importing.py` 按具体模型和模板调用 `snapshot_download`。核对目录中唯一的 `metadata.csv`、`metadata.json` 或 `metadata.jsonl`、字段、媒体路径与真实文件。可复用格式相同的示例。若没有匹配的官方数据，先确认能否复用同任务的已验证数据。无法核实时标记未验证，禁止编造下载地址或为通过检查伪造字段。用户选 `Any model` 时无法加载 Studio example。
- `training_layout()` 按任务模型选结构。单模板取该模型默认项，多模板下显式训练模板须兼容。`general` 按非空字段匹配数、多参考图偏好、缺失必填项数依次选择，同分取靠前项。切换模板保留原始数据。`datasets/training.py` 将训练记录投影到生效字段，`snapshot()` 检查数据并写入运行目录的 `metadata.jsonl`。检查快照，避免额外字段泄漏或必需输入被丢弃。
- 检查 `datasets/validation.py` 的跨样本要求。可选字段有值时通常需要整批提供，`prompt`、`lyrics` 及允许 null 的可选项例外。分层堆栈、结构化 `references` 等特殊输入按对应代码和训练脚本检查。

对于没有现成模板的新任务，先比较同类模型的用户输入组合。选择最常用的一组作为 `TEMPLATES` 中的默认字段，同频时保留已有布局。只在任务语义确实不同且无法复用时添加稳定模板键、英文标题和主媒体类型，检查实际模型的 `fields` 与默认项分别生效。不要因一份配方改变通用模板或已有数据。

### 2.3 区分媒体加载和 Pipeline 条件

1. `training_args.data_file_keys` 沿用基础值 `image,video,audio,edit_image`，保留模型专用的文件键，例如 `input_audio`。确认 Studio 数据加载器处理这些键，避免把数值、文本或自动派生参数误列为文件。
2. 默认保留 `defaults.extra_inputs: null` 或省略。`training/commands.py` 从投影后的行提取键，排除 `image,video,audio,prompt`。`edit_image` 和 `input_audio` 还必须在文件键中。合并 `defaults.derived_extra_inputs` 并去重。由首尾帧派生的 `input_image`、`end_image` 无需用户上传。
3. 特殊配方的 `defaults.extra_inputs` 空字符串禁用参数，非空字符串固定覆盖推断。仅在训练入口确有需要时采用。不要在 `training_args.extra_inputs` 重复声明。用文生图、单图和多图分别核对命令，后两者都可使用 `--extra_inputs edit_image`，差异在快照的单值和列表。

## 3. 训练阶段

- 单阶段使用 `"stages": [{}]`。任务的 `resume_from_checkpoint` 通过 `--lora_checkpoint` 加载现有 LoRA 文件，仅支持单阶段。它不恢复优化器或训练进度。
- 按脚本实际顺序写 `stages`，共享参数写 `training_args`。`training/commands.py` 的 `_build_staged_command()` 仅重建指定的阶段参数。逐段核对模型子集、量化、offload、task、timestep 边界、processor、epoch 和 repeat。模型子集按原始行位置匹配，修改本地路径后复查。多阶段命令通过 `bash -lc` 串联。
- `ltx2/LTX-2.5-T2AV-splited` 的预处理和训练需要检查缓存交接。`*:data_process` 的下一个阶段以缓存目录为输入，移除 `--dataset_metadata_path`。中间阶段输出到 `stage_1` 等目录，最后阶段写运行根目录。预处理缓存不作为 LoRA 加载。
- `wanvideo/Wan2.2-T2V-A14B` 的两段分别训练不同模块。按对应验证脚本配置 `sampling.pipeline.lora_modules`，该例为 `dit` 对应 `stage: 1`、`dit2` 对应 `stage: 2`。阶段从 1 开始。`sampling/worker.py` 对已标注阶段的模块逐目录选择 checkpoint，末阶段从运行根目录读取。核对实际路径及模块，避免对所有多阶段模型套用双 LoRA。

## 4. 训练后采样

### 4.1 Pipeline 和权重

按 `validate_lora/` 核对实际 Pipeline、LoRA 加载和返回值。纯训练配方可省略 `sampling`。检查 `training/recipes.py` 的 `_normalize_sampling()`，类名或模块名缺失会使采样配置变为空。配置能解析还要核实对应模块确实可导入。

| 字段 | 配置与运行时行为 |
|---|---|
| `sampling.pipeline.class`、`module` | 复用 `PIPELINE_MODULES`，或在配方中显式给出可导入的模块路径。 |
| `pipeline.configs` | tokenizer、processor 等独立配置写为 `"tokenizer_config": ["owner/model", "tokenizer/"]`。显式禁用时可用 `null`，前提是 Studio 接受对应值。 |
| `pipeline.models` | 省略时从训练权重行重建采样模型列表。训练和采样权重不同时，显式列出各 `[model_id, file_pattern]`，worker 按此二元组匹配用户的本地路径覆盖。 |
| `pipeline.dtype`、`from_pretrained`、`model_profile`、`model_config_overrides`、`vram_reserve_gb` | 沿用支持的 offload profile 或逐权重覆盖。检查最终规范化的 `from_pretrained`，含 dtype、设备、独立配置和额外加载参数。worker 可能按任务模型路径重建其中的 `model_configs`。 |
| `pipeline.lora_modules` | 默认从 `training_args.lora_base_model` 推导，alpha 为 1。需要指定时使用 `[{"module":"dit","alpha":1}]` 等实际配置。执行器按属性名取得模块，逐个加载本次训练 checkpoint。 |
| `sampling.output_extension`、`pipeline.output_fps` | 图像、视频、音频通常分别为 `.jpg`、`.mp4`、`.wav`，可按已支持的保存格式覆盖。视频核对 FPS、返回值的帧与音频结构，以及音频采样率来源。 |

### 4.2 表单输入和调用参数

- `sampling.input_schema` 按表单顺序列出字段。常用 `name`、`type`、`default`，可明确 `label`、`required`、`multiple`。常用类型包括 `number`、`string`、`string_list`、`image`、`video`、`audio`。如编辑采样，可用 `{"name":"edit_image","type":"image","required":true}`，并核对相应 Pipeline 参数名和输入形状。
- 采样请求自带非空 `prompt`。当前新任务的纯文本采样行尝试从数据集取 prompt。有媒体 schema 时由用户添加采样行并上传条件。上传路径保存为任务目录内的相对路径，worker 解析后才交给执行器。
- `pipeline.call_defaults` 用于固定推理参数。执行器加入请求的 prompt，再应用 schema 字段与适配器转换，最后按 `__call__` 签名筛选参数。图像可按 schema 的 `preprocess: "resize"` 调整尺寸，视频会读帧，音频在通用媒体路径下仍是上传文件路径。需要波形、帧批次、ControlNet 或多参考输入时，核对现有 adapter 的参数名和转换结果，再决定是否扩展。

检查 `sampling/inputs.py`、`sampling/executor.py` 的实际处理。训练和采样输入分别配置，训练模板不会自动生成采样表单。按验证脚本核对媒体类型、尺寸、帧率、音轨及保存格式。
