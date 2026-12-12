# Mindraft

Mindraft 是本地运行的个人笔记分析引擎。你在 Obsidian 或其他编辑器中写 Markdown，Mindraft 通过 LLM 将原始笔记按类别拆分、重写，持续积累记忆，并在本地 Dashboard 展示摘要、性格侧写与成长时间轴。

```text
raw_notes/*.md → 分类重写的 ai_notes/ → 增量记忆与历史归档 → 本地 Dashboard
```

当前已完成 Phase 1–3：笔记处理、Dashboard、两区记忆压缩和跨周快照。

**Phase 4 像素世界 MVP** 已接入离线单房间渲染（4A）、记忆驱动行为（4B）和有限增量进化（4C），于 2026-12-07 通过用户验收。具体边界和验收见 [像素世界实现计划](doc/Mindraft.md#pixel-world-mvp)。Work Me / Home Me、多房间与互动作为未来目标，短笔记批处理继续延后。

分类浏览、默认单文件布局和日记续写已上线。**Phase 5 笔记关联与链接增强**于 2026-12-12 全部合并，包含 Dashboard 相关段落、Obsidian 双向链接、按需网页摘要和全库关系图。见 [笔记关联设计](doc/Mindraft.md#55-笔记关联关系)。

## Dashboard 像素房间

安装下文的 Python 依赖后，从项目根目录运行 `python run.py --dashboard`。顶部导航可在「概览」「分类笔记」和「关系图」之间切换。概览先展示「窗边工作室」，紧接着是每日一句，向下可查看五域观察、性格侧写和记忆档案。界面首次打开时跟随系统外观。点击右上角的太阳或月亮图标切换主题，浏览器会记住设置。窄屏上按阅读顺序纵向排列。

有可播放的分析场景时，工作室标为「记忆驱动」。场景尚未生成或无法播放时，Dashboard 会尝试播放「离线示例」。播放和暂停使用工作室右下角的图标，切到其他标签页时也会暂停，回到 Dashboard 后继续播放。系统开启「减少动态效果」时，场景默认暂停。

示例素材随仓库提供，展示无需 API key、笔记、分析输出或外网。将 `config.yml` 中的 `pixel_world.enabled` 设为 `false` 可关闭场景生成，重启服务后也会隐藏 Dashboard 上的工作室。离线示例也可通过 [独立预览](http://127.0.0.1:8765/world-preview.html) 查看。如果修改过 `dashboard_port`，请用相应端口。

默认运行和 `python run.py --analyze` 会利用近期记忆安排角色动作。Option A 工作室从书桌和茶桌起步，目录包含地面家具、桌面物件与墙饰。记忆持续反映某个新习惯时，导演可以选择一件相关素材。系统通过空槽、桌面或墙面锚点安排位置，并在预设地面槽位无法容纳时，按物件占地检查可用地面和走路路线。每次分析最多新增一件，已有物件继续保留。房间没有合适位置时仍可更新行为。

成功状态和演化记录一起保存在 vault 的 `.mindraft/scene_state.json`。Dashboard 读取 `dashboard/data/scene.json`。场景输入相同时复用原场景，此时 `--analyze` 可以从状态恢复缺失或损坏的导出，跳过导演调用。可以用 `--dry-run` 试跑并验证导演输出，场景状态和导出均保持原样。导演更新失败时保留上一次成功场景。

从旧工作室切换到 Option A 时，如果愿意重新开始房间演化，运行 `python run.py --reset-world`。这条命令清空场景状态、场景演化记录和 Dashboard 的场景导出。下次运行 `python run.py --analyze` 或默认流程时，导演会根据现有记忆生成新场景。原始笔记、记忆和已生成的笔记分析继续用于新工作室。

渲染使用仓库随附的 [KAPLAY 3001.0.19](dashboard/vendor/kaplay-3001.0.19/README.md)。

[今日手记截图（桌面、移动端和降级状态）](doc/screenshots/field-journal/)

场景、素材清单及 v1 JSON Schema 位于 `dashboard/fixtures/`、`dashboard/assets/` 和 `dashboard/world/schema/`。素材来源和许可见 [素材说明](dashboard/assets/README.md)。

```bash
python -m pytest -q tests/test_world_contract.py tests/test_scene.py
node --test tests/world/scene.test.mjs
```

浏览器验证使用 Playwright。下列命令会启动本地服务并注入合成数据，在 800px 和 1200px 验证 Dashboard 和独立预览。测试覆盖新增物件交互、暂停恢复、素材缺失时的离线降级及渲染器连续更新。可加 `--soak` 验证连续播放 10 分钟。有本机 Chrome 时可用 `--channel chrome` 跳过 Chromium 下载。

```bash
python -m pip install playwright
python -m playwright install chromium
python -m tests.world.browser_smoke --output /tmp/mindraft-world-screenshots
```

## Dashboard 分类笔记

从顶部导航进入「分类笔记」（`/notes.html`），选择领域和子类，按日期从新到旧浏览，每页最多 50 条。点击「打开分类段落」进入阅读页，查看当前段落、相关笔记和同篇其他段落。返回分类列表时会恢复筛选条件和页码。没有可靠日期的笔记排在有日期的笔记之后，按既有处理顺序显示。

`python run.py --dashboard` 可以直接浏览已有 AI 笔记。分类视图会用已有的元数据索引，索引缺失或是旧版本时会临时读取生成文件的 frontmatter。浏览无需模型调用，也无需写入 vault。

`config.yml` 中的 `ai_note_layout` 默认使用 `single_file`。每篇新处理的原笔记会在 `ai_notes/by-source/` 生成一份同名 Markdown。分类笔记和最近笔记会链接到具体段落。生成文件在 `ai_notes/` 内移动或改名后，原段落链接仍可使用。设为 `split` 可为每个片段生成一份文件。两种布局可以在同一 Dashboard 中浏览。

切换配置只影响之后首次处理的笔记。已有笔记可通过 `--rebuild` 按当前布局重新生成，该命令同时重新生成分析记忆。

补齐短草稿后，下次常规分析会自动重新筛选这篇笔记。已经分析过的日记仍沿用首次处理记录。保存续写内容后，可用原始文件名单独刷新已有的单文件笔记。

```bash
python run.py --analyze --refresh-note 2026-12-11.md
```

刷新会更新该篇生成 Markdown 和 Dashboard 的笔记内容与分类统计。分类和标题能唯一匹配的段落沿用原链接。新增或删除段落时，旧 ID 不会重新分配。刷新沿用首次分析积累的记忆和标签计数。原文与上次生成时相同则直接复用产物。

较早的单文件产物在首次手动刷新时补记原文指纹。拆分布局的存量文件仍可浏览。旧版本把跳过的草稿和成功的笔记记在同一清单里，这些旧记录沿用原行为。草稿自动重试适用于新版记录的跳过项。

### Dashboard 与 Obsidian 相关笔记

在段落阅读页，正文下方的「相关笔记」列出关联理由和目标段落。常规分析从标题、摘要和正文节选选出候选，再核对共同项目、事件或明确延续的证据。已有单文件笔记会参与分析，后续运行复用未变化的关联结果。

常规分析也会把已核验的关联同步到单文件生成 Markdown。在 Obsidian 中打开 `ai_notes/by-source/` 下的生成笔记，点击段落开头的「相关笔记」链接即可跳到另一篇笔记的对应段落，关系两端都可跳转。

在 Dashboard 中，移动生成文件后仍可从现有段落链接定位。Obsidian 链接中的文件路径会在下次分析同步时更新。修改任一段落后，Dashboard 会暂时隐藏旧关系，下次常规分析会重新核对。

### Dashboard 笔记关系图

从 Dashboard 顶部的「关系图」查看全库笔记。每篇原始笔记对应一个节点，未关联的节点用空心圆显示。悬停可预览笔记日期、分类和段落摘要，点击节点可固定详情。触屏上轻点节点，也可用「定位笔记」选择。画布支持拖动和缩放。

点击一条边可查看两篇笔记之间的所有已核验理由，再从详情打开具体段落。未分析的笔记也可定位，分析后会显示已有摘要。从段落点「查看关系图」会定位到该篇笔记。

### 摘要一篇链接文章

先分析笔记，再指定原笔记的文件名和其中的一条公开网页链接。

```bash
python run.py --summarize-url 2026-12-12.md 'https://peps.python.org/pep-0008/'
```

摘要和来源链接会写在对应单文件生成笔记的开头，可在 Obsidian 中阅读。每份生成笔记显示最近一次成功生成的网页摘要。同一个 URL 再次使用时会复用缓存。无法读取网页时，终端会显示原因，已有摘要保留。可加 `--dry-run` 验证流程，业务文件保持原样。

## 环境要求

- Python 3.10 或以上（代码使用 `match` 和 `X | Y` 类型语法）。
- 一个笔记目录；可直接使用已有的 Obsidian vault，无需将它放进代码仓库。
- 一个支持的 LLM provider 的 API key：DeepSeek、Kimi、OpenAI 或 Anthropic。
- 浏览器。Dashboard 使用静态 HTML/CSS/JS，无需 Node.js 或前端构建。

以下命令适用于 macOS / Linux 的 bash 或 zsh。请在 **mindraft 项目根目录**执行，程序默认从当前目录读取 `config.yml`。

## 首次安装

进入已下载或克隆的项目目录，然后创建并激活虚拟环境：

```bash
cd /path/to/mindraft
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install pytest
```

`/path/to/mindraft` 替换为实际路径。`pytest` 是测试依赖，目前未列入 `requirements.txt`，所以需要单独安装。

只有用到对应功能时才安装可选依赖：

```bash
# llm_provider: anthropic
python -m pip install anthropic

# token_estimation: tiktoken
python -m pip install tiktoken
```

每次打开新终端，都需要重新执行 `source .venv/bin/activate`。退出虚拟环境使用 `deactivate`。

## 配置笔记目录与模型

编辑 `config.yml` 中的以下配置，保留文件中的其余设置：

```yaml
notes_vault_path: ~/Developer/notes-vault
llm_provider: deepseek
llm_model: deepseek-v4-flash
llm_reasoning_effort: none

dashboard_port: 8765
```

`llm_model` 应填写所选 provider 账号可用的模型名称；上面展示的是仓库当前配置。`llm_reasoning_effort` 仅用于 DeepSeek。

笔记目录结构如下。请自行创建 `raw_notes/`，并在其中保存 Markdown 文件；其他路径由程序生成：

```text
notes-vault/
├── raw_notes/              # 原始 Markdown，Mindraft 永远只读
│   ├── 2026-09-12.md
│   └── project-review.md
├── ai_notes/               # 默认在 by-source/ 中按原笔记生成 Markdown
└── .mindraft/
    └── memory.json         # 当前记忆、标签、处理记录与历史归档
```

当前只扫描 `raw_notes/` 直接包含的 `*.md`，不递归扫描子目录。文件按文件名排序处理；日期格式文件名便于保持时间顺序。

### 配置 API key

可以在当前终端直接导出对应环境变量，例如：

```bash
export DEEPSEEK_API_KEY='替换为你的真实 API key'
```

也可以使用项目提供的 `.env.example`。如果还没有 `.env`，复制后编辑：

```bash
cp .env.example .env
```

填好所选 provider 的 key 后，在运行程序的**同一终端**加载：

```bash
set -a
source .env
set +a
```

**程序不会自动加载 `.env`。** 虚拟环境激活也不会加载 API key；`set -a` 让文件中的变量导出给 Python 子进程。每次新开终端需要重新加载，除非你已通过 shell 配置导出这些变量。

| `llm_provider` | 环境变量 |
| --- | --- |
| `deepseek` | `DEEPSEEK_API_KEY` |
| `kimi` | `KIMI_API_KEY` |
| `openai` | `OPENAI_API_KEY` |
| `anthropic` | `ANTHROPIC_API_KEY` |

只需配置实际使用的 provider。`.env` 已被 Git 忽略；不要把真实 key 写进受版本控制的 `config.yml`。

分析会将当前笔记及热层记忆发送给所选 LLM provider。本地运行指本地保存数据和提供 Dashboard，并不意味着模型推理离线。

## 日常运行

完成首次配置后，新开终端时按下面的顺序运行。如果 key 已由 shell 导出，可省略加载 `.env` 的三行：

```bash
cd /path/to/mindraft
source .venv/bin/activate
set -a
source .env
set +a
python run.py
```

默认流程为：处理新笔记 → 更新记忆与 Dashboard 数据 → 启动本地服务器并打开浏览器。默认地址为 [http://localhost:8765](http://localhost:8765)，端口可在 `config.yml` 修改。

服务器运行期间保持终端打开，按 **Ctrl+C** 停止。它只监听本机地址。新增笔记不会自动触发分析；写完后再次运行分析命令，刷新 Dashboard 即可。

### 常用命令

下面的命令均在已激活虚拟环境的项目根目录执行：

| 命令 | 行为 |
| --- | --- |
| `python run.py` | 处理新笔记、生成 Dashboard 数据、启动服务并打开浏览器 |
| `python run.py --analyze` | 处理新笔记并生成数据，完成后退出，不启动服务 |
| `python run.py --summarize-url FILENAME URL` | 为指定笔记中的一条公开网页链接生成摘要 |
| `python run.py --dashboard` | 仅启动服务展示已有数据，不调用 LLM；无需 API key |
| `python run.py --dry-run` | 调用 LLM，在内存中模拟处理和分析，不保存业务数据、不启动服务 |
| `python run.py --help` | 查看命令说明 |

可以保持一个 `--dashboard` 终端运行，在另一个已激活环境并加载 key 的终端执行 `--analyze`，完成后刷新页面。

`--dry-run` **仍会调用真实 API 并可能产生费用**，也会产生运行日志和使用进程锁；它不修改原笔记、AI 笔记、记忆状态或 Dashboard 数据。请检查终端是否出现 error/fallback，而不只看退出码。

`active_memory` 不变且数据文件有效时，普通分析会复用摘要与性格侧写；统计、标签和时间轴仍更新。缺文件或上次生成失败时会重新生成。

### 从头重建（会清空已有分析结果）

`--rebuild` 会删除 `ai_notes/`、记忆状态（包括历史归档）、场景状态、AI 笔记索引、关联记录、网页摘要缓存、Dashboard JSON 数据及处理日志，然后重新分析原始笔记并启动服务。需要保留历史时，应先备份整个笔记目录。普通更新应使用 `--analyze`。

```bash
python run.py --rebuild

# 重建后退出，不启动服务器
python run.py --rebuild --analyze
```

不能将 `--rebuild` 与 `--dry-run` 或 `--dashboard` 组合；`--dashboard` 也不能与 `--analyze` 或 `--dry-run` 组合。

## 运行测试

### 离线回归测试（不调用真实 API）

从新终端执行：

```bash
cd /path/to/mindraft
source .venv/bin/activate
python -m pip install pytest
python -m pytest tests/ --ignore=tests/test_llm_real.py
```

这些测试使用 mock LLM 和临时笔记目录，不需要 API key，也不会重建你的真实 vault。覆盖笔记拆分、记忆更新与压缩、失败恢复、周归档、Dashboard 缓存及本地 HTTP 路由。

### 全量测试（包含真实 API 测试）

```bash
cd /path/to/mindraft
source .venv/bin/activate
set -a
source .env
set +a
python -m pytest tests/
```

真实测试使用 `config.yml` 所选 provider 和模型：

- 当前进程没有对应 key，或 key 仍是 `${...}` 占位符时，真实 API 测试标记为 `skipped`。
- key 已加载时，会执行真实文本与 JSON 调用，可能产生费用。
- key 不正确、网络故障或模型不可用时，真实测试会失败；不会因错误 key 自动跳过。

### 单独验证 API 或某个模块

以下命令同样需要先执行 `source .venv/bin/activate`；真实 API 测试还需要加载 key。

```bash
# 仅运行真实 API 测试；-rs 显示跳过原因
python -m pytest tests/test_llm_real.py -v -rs

# 仅测试记忆压缩与归档，不调用真实 API
python -m pytest tests/test_memory.py -v

# 运行单个用例
python -m pytest tests/test_memory.py::test_compression_failure_is_noop_and_retries -v
```

验证完整真实处理链路可使用 `python run.py --dry-run`；真实 API smoke 测试本身只验证模型接口，不代表实际笔记的生成质量。

## 数据与处理约定

- 一篇原笔记可拆分成 1–5 篇 AI 笔记，归入 `work`、`life`、`growth`、`wellbeing`、`identity` 五域。
- 每个 tag 在一篇原笔记内只计一次，累计至少 3 篇后成为活跃标签。
- 已处理文件按文件名记录，不会因为原文被编辑而自动重新处理。预筛选跳过的短笔记、空笔记也会记为已处理。
- 热层保留近期观察和较早观察的浓缩文本；压缩前完整热层进入 `history_archive`。token 阈值是软目标，并非硬上限。
- 周快照在跨周运行时生成，无需周末定时运行；时间轴显示截至归档时的累计笔记数。
- 核心 JSON 原子保存；普通笔记写入失败会回滚本次产物。但强制终止进程恰好发生在 Markdown 与记忆写入之间时，仍可能留下孤立 AI 笔记。

| 位置 | 用途 |
| --- | --- |
| `{notes_vault}/raw_notes/` | 用户维护的原始笔记 |
| `{notes_vault}/ai_notes/` | 自动生成的分类笔记 |
| `{notes_vault}/.mindraft/memory.json` | 记忆、历史归档与处理状态；建议随 vault 备份 |
| `{notes_vault}/.mindraft/ai_note_index.json` | 近期笔记使用的 frontmatter 缓存，首次分析或缓存缺失时由 `ai_notes/` 重建 |
| `dashboard/data/` | 自动生成的六份分析 JSON，以及可用时的 `scene.json` |
| `logs/process_log.jsonl` | 本次及历史运行日志 |
| `.mindraft.lock` | 防止多个分析进程同时写入的文件锁 |

## 常见问题

| 现象 | 检查方法 |
| --- | --- |
| `ModuleNotFoundError` / 找不到 `pytest` | 先 `source .venv/bin/activate`，再执行依赖安装；使用 `python -m pip` 和 `python -m pytest` 确保使用同一环境 |
| `config.yml` 不存在 | 切换到 mindraft 项目根目录后运行 |
| API 返回 401，或真实测试被 skip | 检查 provider 与变量名是否匹配，并在当前终端执行 `set -a; source .env; set +a`；其他终端设置的 key 不会自动传入当前进程 |
| 没有新笔记被处理 | 检查 `notes_vault_path`、文件是否直接位于 `raw_notes/`、是否为 `.md`、是否过短或已经处理过 |
| Dashboard 尚无数据 | 先运行 `python run.py --analyze`，再运行 `python run.py --dashboard` |
| 摘要或性格侧写显示 fallback | 查看终端和 `logs/process_log.jsonl`，确认 API/模型可用后重跑 `--analyze` |
| 端口已被占用 | 停止已有服务，或修改 `config.yml` 的 `dashboard_port` |
| 另一个 Mindraft 实例正在运行 | 等待分析完成后重试；不要在进程运行时手动删除锁文件 |
| 记忆状态无法读取 | 检查文件或从备份恢复；程序不会用空记忆覆盖损坏文件 |

## 代码与设计文档

```text
run.py                   # CLI 与流程编排
config.yml               # vault 路径、LLM、记忆阈值、skill 开关、服务端口
scripts/process_notes.py # 逐篇处理、分类笔记写入、checkpoint
scripts/memory_state.py  # 记忆字段定义与兼容读取
scripts/memory.py        # 两区压缩、归档与周快照
scripts/analyze.py       # Dashboard 数据与 LLM 摘要生成
scripts/llm/             # 可替换的模型适配器
scripts/llm_calls.py     # 共用的校验与一次重试
scripts/schemas.py       # LLM 输出与状态校验契约
skills/                  # YAML 行为规则
scripts/serve.py         # 本地 Dashboard 与生成笔记服务
dashboard/               # 静态前端
tests/                   # pytest 回归与真实 API 测试
```

- [产品方案与阶段规划](doc/Mindraft.md)
- [实现日志与架构决策](doc/mindraft-log.md)
- [人机协作流程](doc/Mindraft-Vibe-Coding-Guide.md)
- [Agent 项目约束](AGENTS.md)
