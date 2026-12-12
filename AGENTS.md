# Mindraft — AGENTS.md

> 本文件是 AI Agent 的项目入口，每次会话自动读取。细节文档按需查阅：
> - `doc/Mindraft.md`（产品方案与阶段设计）
> - `doc/mindraft-log.md`（实现日志 + ADR-001~020，架构决策的唯一权威来源）
> - `doc/Mindraft-Vibe-Coding-Guide.md`（人机协作流程）

## 项目定位

Mindraft 是本地运行的个人笔记分析引擎。用户用 Obsidian 在 `notes-vault/raw_notes/` 写 Markdown，运行 `python run.py` 后由 LLM 处理笔记、蒸馏记忆，并通过本地 Dashboard 展示分析结果。双 Repo：`mindraft`（代码）与 `notes-vault`（笔记）通过 `config.yml → notes_vault_path` 关联。

核心原则（不可违反）：
- **原始笔记不可侵犯**：`raw_notes/` 永远只读。
- **记忆只增不减**：`memory_updates` 只允许 `APPEND_TO`、`SET_IF_NEW`；历史信号只归档或压缩，不删除。
- LLM、Skill、Renderer 全部可替换（抽象层 + 配置切换）。

## 人机协作方式

- **用户负责产品方向。** 用户是有一定技术背景的产品经理，会描述产品目标、希望界面呈现的样子、用户操作流程、优先级和未来计划。将这些描述转化为可实现的需求，主动补齐 UI 实现和其他技术细节。
- **Agent 负责工程交付。** 以资深应用开发工程师和系统架构师的角色工作，负责技术设计、实现、验证和长期可维护性。遵循本文件的硬约束，并自主决定常规实现细节。
- **以当前需求决定交付范围。** 选择能满足现阶段需求、易于维护的架构。用已知的未来计划判断哪些设计需要保留调整空间，按已确认的范围交付功能。
- **用产品影响解释技术取舍。** 当选项会显著影响用户体验、交付范围、成本或后续维护与扩展时，用通俗语言说明影响，并给出推荐方案。需要产品判断或会实质改变已确认的方案时，向用户确认。

## 当前状态

- **Phase 1–3 已完成**，用户于 2026-09-12 确认 API 配置和人工测试通过。**Phase 4A–4C 已合并**，用户于 2026-12-07 验收像素世界 MVP。
- **Phase 5A–5D 已合并**（2026-12-12，PR #13–17）。已交付 Dashboard 相关段落、Obsidian 双向块链接、按需网页摘要和全库关系图。真实 vault 工程验证已完成，用户日常使用验收待记录。后续功能尚未排期。见 [实现日志](doc/mindraft-log.md) 和 [阶段计划](doc/Mindraft.md#9-开发分阶段计划)。
- **分类拆分与文件布局**（ADR-017、ADR-020）。一次 LLM 调用把一篇原笔记拆为 1–5 个分类片段，默认写入 `ai_notes/by-source/` 下同名 Markdown 的独立段落。可显式选择 `split`，将片段分别写入 `ai_notes/{domain}/{subcategory}/`；两种布局均可在 Dashboard 浏览。domain 固定五域，subcategory 有 `config.yml → subcategory_vocabulary` 推荐词表（软约束）。`memory_updates` 和 `questions` 仍属整篇原笔记。支持短草稿补写后重试和显式刷新单篇笔记。
- 短笔记批量合并仍属未来目标，`note_filter.py` 的 `group_notes_for_processing` 按篇分组。
- 形象规划（ADR-019）。像素世界分为 **4A 离线渲染 → 4B 记忆驱动行为 → 4C 有限增量进化**。MVP 使用 `active_memory`、素材 manifest 和 `scene_state` 驱动单角色与单房间。Work Me / Home Me、多房间和互动属于未来目标。
- Phase 3 新增 `summary_style.yml`、`analysis_style.yml`、`memory_compression.yml`。热层五域字段是近期原文，`active_memory._condensed` 是浓缩区；`original_order` 跟踪原文顺序，`history_archive` 是历史唯一数据源。

## 目录结构

```
mindraft/
├── config.yml            # 主配置（LLM provider、skill 开关、记忆阈值等）
├── run.py                # 入口：默认完整流程（笔记 + dashboard 数据 + 起服务）；--analyze / --dashboard / --rebuild / --dry-run
├── scripts/
│   ├── llm/              # base.py + kimi/openai/anthropic/deepseek
│   ├── llm_factory.py    # 按 config.llm_provider 返回 BaseLLM 实例
│   ├── skill_loader.py   # 按 operation 拼装 system prompt（skills/*.yml）+ 注入 subcategory 词表
│   ├── process_notes.py  # 笔记分类拆分、单篇刷新与逐篇 checkpoint（ADR-017、ADR-020）
│   ├── memory_state.py   # 初始记忆结构、字段路径、严格读取（兼容旧布局）
│   ├── memory.py         # 两区压缩、统一归档、跨周快照
│   ├── llm_calls.py      # 所有业务 LLM 操作共用的校验与一次重试
│   ├── note_filter.py    # 预筛选与分组
│   ├── analyze.py        # 生成 dashboard/data/*.json
│   ├── related_notes.py  # 核验笔记片段关系并同步 Obsidian 链接
│   ├── note_graph.py     # 按原笔记聚合全库关系图
│   ├── url_summaries.py  # 按需生成并缓存网页摘要
│   ├── serve.py          # 本地静态服务
│   ├── schemas.py        # LLM 输出 JSON Schema
│   ├── prompts.py        # 所有 Role Prompt
│   └── utils.py          # safe_write_json、token 估算、配置加载等
├── skills/               # *.yml Skill 配置
├── dashboard/            # 静态前端（index.html / app.js / style.css / data/）
├── logs/                 # process_log.jsonl（运行日志，gitignore）
└── tests/                # pytest
```

关键路径（代码生成，勿手改）：记忆状态在 `{notes_vault}/.mindraft/memory.json`（隐藏目录，ADR-014）；日志在 `mindraft/logs/process_log.jsonl`；进程锁在 `mindraft/.mindraft.lock`；AI 重写笔记写入 `{notes_vault}/ai_notes/`。

## 常用命令

```bash
pip install -r requirements.txt   # 安装依赖（可选：anthropic、tiktoken）
python run.py                     # 完整流程：处理新笔记 → 生成 dashboard 数据 → 启动服务并打开浏览器
python run.py --analyze           # 只做 AI 分析（处理新笔记 + 生成 dashboard 数据），不启动服务；active_memory 未变化时复用摘要/性格侧写，统计与时间轴仍更新
python run.py --dashboard         # 只启动 dashboard 服务并打开浏览器，不做任何分析
python run.py --analyze --refresh-note FILENAME  # 刷新指定原笔记的单文件产物和 Dashboard 笔记数据
python run.py --summarize-url FILENAME URL       # 摘要指定原笔记中的一条公开链接
python run.py --rebuild           # 清空全部分析结果（ai_notes/、memory.json、dashboard 数据、process_log）后走完整流程
python run.py --dry-run           # 干跑：调 LLM 但不写文件、不启动服务
python -m pytest tests/           # 测试（test_llm_real.py 有配置 key 时执行，否则 skip；测试依赖 pytest）
```

## 硬约束

- **不修改** `raw_notes/` 任何文件。
- **Git 重要操作必须经人工确认**：`git commit`、`git push`、创建/删除分支、`git reset`、`git rebase` 等一切改变仓库状态的操作，必须先向用户说明并获得明确同意后才可执行，不得因会话中较早的授权而默认后续操作也被允许。
- `memory.json` 等核心状态文件必须通过 `utils.safe_write_json()` 原子写入；`run.py` 启动时获取 filelock 进程锁。
- LLM 返回必须通过 `jsonschema` 校验；失败时自动重试一次（`_call_with_retry()`），仍失败则记录日志并跳过当前组，不中断整体流程。
- Role Prompt 必须定义在 `prompts.py`，业务代码不硬编码 system prompt。
- 所有 LLM 调用只通过 `BaseLLM` 接口（`llm_factory.get_llm()`），不直接实例化具体模型类。
- 每次实现变更后，同步更新 `doc/mindraft-log.md`。

## 工作方式

- 实现新功能前：读本文件 → 按阶段精读 `doc/Mindraft.md` §9 对应 Phase 的目标与验收标准 → 需要决策依据时查 `doc/mindraft-log.md` 的 ADR。
- 数据结构与代码细节以 `scripts/` 实际代码为准（`memory_state.py` 定义记忆字段，`schemas.py` 定义校验契约，`process_notes.py` 定义处理流程），不要凭文档中的示例代码实现。
- 遇到设计或实现问题，先查项目已有证据，再在线搜索同类游戏、设计工具或项目中的相似问题。优先看官方文档、开发者记录、源代码和论文。对照 Mindraft 的网格、交互、数据兼容和交付范围，判断这些做法适用的条件与代价。优先复用适用的做法，有明确缺口时再设计新的方案。
- 验证改动时按下方 PR 验收规则选择相关自动化测试、真实 vault 场景和合成场景。需要纯离线 Python 回归时，可用 `python -m pytest tests/ --ignore=tests/test_llm_real.py`。

## 像素世界持续开发

### 美术比例与渲染

- **以 Option A 的实际 Dashboard 画面为基准。** 沿用正交俯视视角、中性室内底色和清晰的像素轮廓。当前房间为 16×12 格，每格 16 逻辑像素，居民帧为 16×24 逻辑像素。用[已确认的家具比例图](doc/screenshots/pixel-world-option-a/furniture-scale.png)比对新物件。参考尺寸和当前导出倍率见[素材说明](dashboard/assets/README.md)，实际尺寸以[素材清单](dashboard/assets/assets_manifest.json)为准。
- **分别核对角色比例、地面占地和放置锚点。** 用相同镜头和地面基准把新物件与角色、相近家具并排查看。检查椅面与桌面的关系、不同茶具的相对大小、物件脚点落在哪里，以及它会占用哪些可走格。新地面位置按物件占地和路径校验，桌面和墙面使用房间锚点。仍需在房间内核对深度、遮挡、承托家具与站点。
- **区分逻辑尺寸、PNG 分辨率和显示缩放。** Option A 目前按 `sprite_scale: 4` 导出，房间 PNG 为 1024×768。逻辑网格用于摆放与寻路，脚点决定前后遮挡，显示尺寸由 Dashboard 适配。调整清晰度时从高分辨率源图重新导出，并用真实浏览器对比边缘与细节。初次直接用最近邻缩至 1× 产生断线，2× 滤波版仍偏软，4× 导出通过了实际视口复核。调整采样或分辨率时同时看桌面、窄屏和高像素密度屏幕。

### 批次交付与兼容

- **按可用的独立物件累计。** 首个目标是 1,000 件，分 10 批推进，每批可以分小版本上线。入库时记录稳定 ID、适用槽位、交互、可用于重导出的源图及设置、来源和许可。概念预览经用户确认后，仍需完成运行时导出、清单登记及房间验证，才计入已交付目录。
- **房间由笔记与记忆驱动。** 导演根据已有证据选素材，代码决定兼容且可达的放置位置，每次最多新增一件。缺少合适位置时继续更新行为。目录扩大时检查候选输入规模，按习惯证据、占地、锚点和可达性筛选，并按需加载场景使用的图像。
- **优先做兼容的素材更新。** 追加素材时沿用兼容的清单版本，保留已发布 ID 与已有交互。改变房间、槽位、碰撞占地或已保存物件的引用时，先用旧存档验证升级方案并保留场景演化记录。迁移失败时保留原状态并报告原因。若用户明确选择重新开始房间，使用仅重置场景的 `--reset-world`。笔记、分析产物和记忆继续供新场景使用。
- **在实际 Dashboard 验收。** 素材和渲染变更检查 PNG 尺寸、透明边缘、角色比例、走动与遮挡，并打开受影响的现有场景。布局或导演变更补查站点可达、证据匹配、满槽及降级行为。按下方 PR 规则运行相关自动化测试并提供脱敏截图。仅调整展示时可复用真实 vault 的已有场景。

外部参考见 [Unity 像素对齐](https://docs.unity.com/en-us/engine/6000.7/manual/unity2d/2d-urp/2d-pixelperfect/prep-sprites)、[Godot 分辨率与整数缩放](https://docs.godotengine.org/en/stable/tutorials/rendering/multiple_resolutions.html)、[Tiled 锚点与碰撞](https://docs.mapeditor.org/en/latest/manual/editing-tilesets/)、[LimeZu 室内素材分批](https://limezu.itch.io/moderninteriors)、[Unity 稳定素材引用](https://docs.unity.com/en-us/engine/6000.0/manual/assets-and-media/import-assets/asset-metadata)和 [Factorio 存档迁移](https://lua-api.factorio.com/latest/auxiliary/migrations.html)。

## 阶段分支与 PR

- 每个 Phase 或独立验收的子阶段使用自己的分支和 PR。实现前说明计划使用的分支、基线和依赖，经确认后切到对应分支再改代码。同阶段跨会话继续使用原分支。
- 默认以目标分支 `main` 为基线。若阶段依赖尚未合并的 PR，则以依赖分支为基线，并在阶段 PR 中说明依赖关系。
- 每个 PR 都必须使用 `~/Developer/notes-vault` 中的真实数据验证受影响的流程。需要写入业务产物时，使用真实 vault 的隔离副本，并始终保持 `raw_notes/` 只读。在 PR 正文记录真实数据验证的命令、覆盖场景与结果，并附上该次验证的脱敏截图。
- 每个 PR 同时运行与改动相关的自动化测试，并从 [`tests/fixtures/vaults/`](tests/fixtures/vaults/README.md) 选择覆盖改动和回归风险的合成场景。按改动补充以下验收：
  - **Dashboard / Renderer**：使用已有的真实 vault 产物和相关合成场景，检查改动涉及的界面及降级状态。仅涉及展示时，复用已有产物即可。
  - **笔记处理、Prompt 或 LLM provider**：用 1–3 篇尚未处理的针对性笔记验证真实 LLM。优先选日常笔记和跨主题笔记，按改动加入长笔记或带代码块的笔记。检查原文事实是否保留、分类拆分是否合理、记忆更新是否有依据。
  - **记忆、摘要或像素场景**：可在真实 vault 的隔离副本加入一篇带明确新信号的合成笔记，检查生成结果是否反映该信号。压缩改动使用 `seeded-history` 触发压缩，并验证旧归档仍完整。
  - **笔记扫描、增量处理、归档或 Dashboard 数据生成**：使用固定模型响应运行 1,000 篇规模检查。涉及全量扫描或长期归档时加跑 5,000 篇。验证重试、恢复及输入无变化时的零模型调用。
- 影响 AI 输出时，确认至少有一个样本实际调用了受影响的真实 LLM 操作。根据输入忠实度及输出契约验收，允许措辞变化。在 PR 正文记录场景名、验证命令、结果和截图。调用真实 LLM 时同时记录 provider、模型、样本数及出现的重试。
- 阶段实现通过验证后，按 Git 硬约束取得本次提交、推送和创建 PR 的授权。PR 写明实现范围、验证命令与结果、已知限制，并提供足以审查关键成果的截图。交付时返回 PR 链接。
- PR 确认合并后，主动切回本地 `main`，运行 `git pull --ff-only origin main` 拉取最新提交，并确认本地 `main` 与 `origin/main` 一致。如果本地改动阻止切换或拉取无法快进，保留本地改动和提交，并说明阻碍原因。
- UI 阶段用能复现的浏览器截图展示关键路径、相关视口和重要状态，有降级行为时一并展示。后端阶段可用终端或可观察输出截图展示结果。发布前遮盖截图中的私人笔记内容、标题、记忆与其他敏感信息。文字脱敏时逐字替换，每个可见字符使用一个遮盖符号，保留原有空白、换行和占位。将脱敏截图保存到 `doc/screenshots/<阶段>/` 并嵌入 PR 正文，逐张标注展示内容。
