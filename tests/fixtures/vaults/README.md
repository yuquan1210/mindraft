# Mindraft 回归测试 vault

五组小数据可复制到隔离的测试环境中，由现有的 `run.py` 和 Dashboard 读取。长期 vault 按需生成，用于检查数据量增长后的行为。内容、日期、标题、文件名、链接和记忆均为合成。设计参考真实 vault 的结构统计，例如日期文件名、中文为主夹带英文、段落和条目混排、短到长的笔记以及偶尔出现的代码块。

## 按改动选择场景

| 测试 vault | 适合验证 | 可检查的结果 |
| --- | --- | --- |
| `empty` | 首次打开、无数据、离线世界 | 在全新隔离环境直接运行 `--dashboard`，显示分析空状态和离线示例。分析空 vault 时不应调用场景导演或写入场景状态。 |
| `everyday-mixed` | 正常笔记处理、五域分类、Dashboard、记忆驱动场景 | 四篇笔记均进入处理，每篇产出 1–5 篇合法分类片段。检查来源和 `part`、重复主题、跨域内容是否保留，以及近期笔记和生成场景是否正常显示。 |
| `capture-boundaries` | 路径、预筛选、字符边界、Markdown 兼容性 | 默认 20 字符门槛下，`04-at-minimum.md` 和 `06-午后复盘 — café.md` 进入处理。空文件、仅空白、19 字符及仅代码四篇记录为跳过的草稿，补写后会重新筛选。子目录中的 Markdown 和顶层 `.txt` 不进入扫描。 |
| `incremental` | 检查点、重复运行、标签晋升、缓存和场景恢复 | 第一轮只有两篇，第二轮仅处理两篇增量。再次运行不应重复生成既有片段或变更未变化的场景。删掉隔离环境中的 `dashboard/data/scene.json` 后，应从有效状态恢复导出。固定模型响应时，可用连续三篇的同一标签验证晋升阈值。 |
| `seeded-history` | 旧 vault、热区压缩、跨周快照、时间轴与档案显示 | 含四篇已处理笔记、四篇 AI 片段、浓缩记忆和两条既有档案。初始记忆超过默认 1500 token 阈值。使用合法的压缩响应分析后，应保留旧档案并追加压缩条目。跨周运行还应追加周快照。已有 AI 片段可在近期笔记中打开，活跃标签可在档案中看到。 |
| `scale_check` | 长期使用后的小批量增量、检查点恢复、文件扫描、历史和近期笔记 | 默认生成 1,000 篇已处理原始笔记和 3,000 篇 AI 片段，再加入十篇新笔记。验证中途一篇失败后其余继续处理，下次仅补处理失败的笔记。验证旧归档、近期十条、场景导出恢复、短草稿补齐和无变化时的零模型调用。`--single-file` 另验证手动刷新、投影恢复和相关笔记结果复用。 |

真实模型生成的标签、分类数量、语句和动作可能随运行变化。使用上表的不变量判断回归。在需要精确断言标签计数、缓存调用次数或失败行为时，使用现有的固定响应测试。网络故障、非法导演输出、文件写入失败和渲染降级由现有 Python、Node 与浏览器用例覆盖。

## 在隔离环境复现

在项目根目录激活已装好依赖的虚拟环境。以下命令默认选择 `everyday-mixed`。把 `case_name` 改为上表任一目录名即可。分析命令会调用当前配置的模型。对空 Dashboard 截图时，创建隔离环境后直接运行 `--dashboard`。

```bash
case_name=everyday-mixed
repo_dir="$(pwd -P)"
python_bin="$(command -v python)"
test_root="$(mktemp -d)"
rsync -a --exclude='.git' --exclude='.venv' --exclude='__pycache__' \
  --exclude='.env' --exclude='logs/' --exclude='/.mindraft.lock' \
  --exclude='/dashboard/data/' "$repo_dir/" "$test_root/mindraft/"
cp -R "$repo_dir/tests/fixtures/vaults/$case_name" "$test_root/vault"
cd "$test_root/mindraft"

"$python_bin" - "$test_root/vault" <<'PY'
from pathlib import Path
import sys
import yaml

path = Path("config.yml")
config = yaml.safe_load(path.read_text(encoding="utf-8"))
config["notes_vault_path"] = sys.argv[1]
path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
PY

"$python_bin" run.py --dry-run
"$python_bin" run.py --analyze
```

用 `incremental` 时，首次分析后执行下面的命令，再重复运行一次 `--analyze` 验证缓存。只有测试副本会接收增量笔记。

```bash
cp "$test_root/vault/next_notes/"*.md "$test_root/vault/raw_notes/"
"$python_bin" run.py --analyze
"$python_bin" run.py --analyze
```

```bash
"$python_bin" run.py --dashboard
```

## 长期增长检查

在项目根目录运行。程序在临时目录生成合成笔记、片段和历史，用固定 LLM 响应执行现有 `--analyze` 入口。每个阶段会输出用时，便于在同一环境比较 PR 前后表现。1,000 篇用于常规的数据处理回归。涉及全量扫描、长期归档或 Dashboard 查询时，可加跑 5,000 篇。

```bash
python -m tests.fixtures.vaults.scale_check --notes 1000
python -m tests.fixtures.vaults.scale_check --notes 5000
```

这些结果反映本地文件、状态与投影的处理耗时。首次批量导入与长时间使用后处理少量新笔记是两种负载。若 PR 影响首次导入，可在隔离副本保留全部原笔记并从空状态验证。大批量验证宜使用固定模型响应，少量样本可单独验证真实模型输出质量。

## PR 验收记录

每个 PR 都使用隔离的真实 vault 数据验证受影响的流程，同时从本表选择覆盖改动和回归风险的合成场景。PR 正文记录真实与合成场景、命令、观察结果和限制，并逐张嵌入验证截图。截图中的真实笔记内容按 `AGENTS.md` 等长脱敏。
