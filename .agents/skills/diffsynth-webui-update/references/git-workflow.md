# 同步 WebUI 内置的 DiffSynth-Studio

从 WebUI 根目录执行。完成本页第 1、2 节后返回 [主流程](../SKILL.md) 第 2 节，沿用同一终端。默认更新到官方默认分支最新提交。仅分析时不 fetch、不初始化或切换子模块。

## 1. 记录更新前的版本和配方

```bash
WEBUI=$(pwd -P)
PIN="$WEBUI/DiffSynth-Studio"
STUDIO="$PIN"
BASE=$(git rev-parse HEAD:DiffSynth-Studio)
git status --short --branch
git submodule status -- DiffSynth-Studio
git config -f .gitmodules --get submodule.DiffSynth-Studio.url
git ls-files --stage -- DiffSynth-Studio
```

- `BASE` 是 WebUI HEAD 记录的 gitlink，默认用它计算新增范围。`git ls-files --stage -- DiffSynth-Studio` 显示暂存区版本，模式应为 `160000`。`git submodule status` 的 `-` 表示未初始化，`+` 表示工作区与索引中的提交不同。
- 若未初始化，检查 `.gitmodules` 的地址，执行 `git submodule update --init --recursive -- DiffSynth-Studio`。这一步只取回父仓库指定的版本。
- `BEFORE` 是此刻实际检出的提交。记录与 `BASE`、暂存区的差异。`DIFFSYNTH_STUDIO_ROOT` 可指向另一个仓库，本次命令显式指定内置子模块，不修改用户永久环境变量。子模块未初始化时不要用父仓库的 HEAD 冒充 Studio HEAD。

```bash
test "$(git -C "$PIN" rev-parse --show-toplevel)" = "$PIN" &&
    BEFORE=$(git -C "$PIN" rev-parse HEAD)
git -C "$PIN" status --short --branch
```

确认根目录正确后保存报告。它反映实际工作区的 `BEFORE`，可能与 `BASE` 不同。保留已有改动和未发布的提交。检查退出码和原有错误，避免把已有问题归因于本次升级。

```bash
WORK=$(mktemp -d)
DIFFSYNTH_STUDIO_ROOT="$STUDIO" python .agents/skills/diffsynth-webui-update/scripts/check_recipes.py --report > "$WORK/before.txt"
grep -E '^(Studio:|ERROR |No direct|Checked )' "$WORK/before.txt"
```

## 2. 获取并核实目标

默认取官方远程 HEAD。用户指定分支或标签时将 `REF` 改为完整引用。指定 SHA 时获取包含该提交的上游引用，确认指定 SHA 在其历史内，再以指定 SHA 为 `TARGET`。不改写用户远程配置。

```bash
REF=HEAD
unset TARGET
git -C "$PIN" fetch https://github.com/modelscope/DiffSynth-Studio.git "$REF" &&
    TARGET=$(git -C "$PIN" rev-parse 'FETCH_HEAD^{commit}') &&
    git -C "$PIN" log -1 --format='%H %s' "$TARGET"
```

若 fetch 失败，检查网络和引用，不能沿用旧的 FETCH_HEAD。可继续本地静态检查，但报告中明确标注未对齐。若目标与 `BEFORE` 相同，无需重复切换，仍执行脚本覆盖检查。

确认子模块干净，且当前提交可快进至目标、没有需保留的工作时，检出已核实的 SHA。用户指定回退或分叉版本时按目标单独处理。子模块含嵌套依赖时同步相应版本。

```bash
git -C "$PIN" merge-base --is-ancestor "$BEFORE" "${TARGET:?fetch failed}" &&
    git -C "$PIN" switch --detach "$TARGET" &&
    test "$(git -C "$PIN" rev-parse HEAD)" = "$TARGET" &&
    STUDIO="$PIN"
git diff HEAD --submodule=log -- DiffSynth-Studio
```

如果本地状态不允许切换，保留原工作树。在已取得目标 SHA 后可单独验证该版本。临时 worktree 只用于联调，不能视为完成子模块更新。

```bash
git -C "$PIN" worktree add --detach "$WORK/studio-target" "${TARGET:?fetch failed}" &&
    STUDIO="$WORK/studio-target"
```

检查 Python 来源时从仓库外执行，避免当前目录遮蔽目标包。依赖不齐时继续静态核对，说明未完成运行时验证。

```bash
(cd "$WORK" && PYTHONPATH="$STUDIO${PYTHONPATH:+:$PYTHONPATH}" python -c 'import diffsynth; print(diffsynth.__file__)')
```

## 3. 交付

在内置子模块上确认 `git -C "$PIN" rev-parse HEAD` 与已验证目标相等。仅修改工作树时，`git diff HEAD --submodule=log -- DiffSynth-Studio` 应反映版本差异或显示原本已对齐。只有提交父仓库的 gitlink 后，其他用户拉取到的固定版本才会变化。

若用户要求提交，仅暂存相关配置、字段说明、前端、文档及必要的 `DiffSynth-Studio` 指针。核对 `git diff --cached --check`、`git diff --cached --submodule=log -- DiffSynth-Studio` 和索引中的 SHA。按授权执行推送、PR 或合并。清理本次创建的临时 worktree 前确认干净且不再使用，再执行 `git -C "$PIN" worktree remove "$WORK/studio-target"`。
