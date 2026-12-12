# Mindraft — 实现日志

> 供 AI Agent 恢复上下文使用。每次实现中断前更新此文档，每次继续实现时先读取此文档。
> 产品文档：[Mindraft.md](Mindraft.md) · Agent 入口：[../AGENTS.md](../AGENTS.md)

---

## 项目状态

**当前阶段**：Phase 1–3 ✅ 完成，用户于 2026-09-12 确认 API 配置与人工测试通过。Phase 4A.1 独立离线预览（PR #4）、4A.2 Dashboard 集成（PR #5）、4B 记忆驱动行为（PR #7）和 4C 有限增量进化（PR #9）均已合并。用户于 2026-12-07 验收像素世界 MVP（ADR-019）。分类浏览已合并（PR #10），用户于 2026-12-11 确认将单文件布局设为默认（ADR-020）。Phase 5A–5D 于 2026-12-12 全部合并（PR #13–17），真实 vault 工程验证已完成，用户日常使用验收待记录。后续阶段尚未排期，候选项见 [产品方案](Mindraft.md#未来目标不计入当前-mvp)。
**实现方式**：Vibe-coding — AI 实现，人工审查 + 指挥
**最后更新**：2026-12-12

---

## 核心架构决策 (ADR)

### ADR-001：双 Repo 架构

| 项 | 内容 |
|----|------|
| **决策** | 笔记仓库（notes-vault）与产品代码（mindraft）分离为两个 Repo |
| **理由** | 原始笔记与产品代码关注点完全不同；Obsidian 管理笔记，Git 双向同步；两者可独立版本控制 |
| **影响** | 运行时通过 `config.yml → notes_vault_path` 关联两个 Repo |
| **状态** | ✅ 已确认 |

---

### ADR-002：增量蒸馏记忆

| 项 | 内容 |
|----|------|
| **决策** | LLM 每次调用只接收 `active_memory`（默认 1500 token 软阈值，Phase 3 两区结构）+ 当前笔记，不堆积原始笔记全文 |
| **理由** | 避免历史上下文随笔记总数线性增长；实际调用成本仍取决于新笔记长度、压缩结果与重试 |
| **影响** | 历史笔记的信息通过 memory 蒸馏保留，不以原文形式出现 |
| **状态** | ✅ 已确认 |

---

### ADR-003：记忆只增不减

| 项 | 内容 |
|----|------|
| **决策** | `memory_updates` 只允许 `APPEND_TO` 和 `SET_IF_NEW` 两种操作，LLM 返回 DELETE / OVERWRITE 时直接忽略 |
| **理由** | 历史信号永远有价值；矛盾信号本身也是观察数据（标记为"存在矛盾信号"而非删除）；防止 AI 幻觉误删数据 |
| **影响** | `schemas.py` 约束合法 action、字段路径与类型，`apply_memory_updates()` 再次验证并忽略非法更新（ADR-018） |
| **状态** | ✅ 已确认 |

---

### ADR-004：形象进化而非重建

| 项 | 内容 |
|----|------|
| **决策** | avatar 以 `evolve_avatar()`（增量更新）为主，genesis 模式（从头生成）仅在首次运行或明确重置时触发 |
| **理由** | 连续性是用户认同感的来源；每次重建会丢失积累的个性细节，破坏"形象成长"的核心体验 |
| **影响** | `avatar_data.json` 的 `avatar_identity.core_traits` 和 `visual_anchors` 作为稳定锚点不轻易变动 |
| **状态** | ✅ 延续增量进化原则；原 avatar 函数/字段仅为旧设计，Phase 4 改用 scene_state（ADR-019） |

---

### ADR-005：LLM 抽象层

| 项 | 内容 |
|----|------|
| **决策** | 通过 `BaseLLM` 抽象类 + `llm_factory.py` 实现多 LLM 支持，切换模型只需改 `config.yml` 一行 |
| **理由** | 不绑定特定模型；降低迁移成本；支持按需选用最优/最省的模型 |
| **影响** | 所有业务代码只依赖 `BaseLLM`，不直接引用 Kimi / OpenAI 等具体实现 |
| **状态** | ✅ 已确认 |

---

### ADR-006：Skill YAML 配置系统

| 项 | 内容 |
|----|------|
| **决策** | AI 行为规则通过 `.yml` 文件管理，`skill_loader.py` 按 operation 自动拼装 system prompt |
| **理由** | 不改代码即可调整 AI 行为；支持按 operation 精细控制规则组合；方便用户自定义 |
| **影响** | 每次添加新 operation 类型，只需在相应 skill YAML 的 `applies_to` 中声明 |
| **状态** | ✅ 已确认 |

---

### ADR-007：Renderer 插件体系

| 项 | 内容 |
|----|------|
| **决策** | `avatar_data.json` 数据契约固定不变；渲染器（TextCard / PixelWorld，ADR-015 更新）可替换，不影响数据层 |
| **理由** | Phase 4 用 TextCardRenderer，Phase 6–7 增加 PixelWorld 渲染与 AI 导演，不需要改数据结构 |
| **影响** | `avatar_data.json` 的字段结构在 Phase 0 就要最终确定，后续阶段只扩展、不重构 |
| **状态** | ⚠️ 数据/渲染解耦原则保留；Text Card 与 avatar_data 固定契约被 ADR-019 取代，MVP 改用版本化 Scene JSON |

---

### ADR-008：原子写入 + 进程锁

| 项 | 内容 |
|----|------|
| **决策** | `memory.json` 等核心状态文件使用 write-to-temp + rename 原子写入；通过 `filelock` 库实现进程级文件锁 |
| **理由** | 防止写入中途崩溃导致文件损坏；防止并发执行两个 `run.py` 实例导致数据丢失 |
| **影响** | 所有 JSON 文件写入统一通过 `safe_write_json()` 执行；`run.py` 启动时获取锁，锁获取失败则退出 |
| **状态** | ✅ 已确认 |

---

### ADR-009：LLM 输出 JSON Schema 校验

| 项 | 内容 |
|----|------|
| **决策** | 使用 `jsonschema` 库校验所有 LLM 返回的 JSON 结构，校验失败时记录日志并跳过该笔记 |
| **理由** | LLM 可能漏字段、多字段、字段类型不对；没有校验会导致下游逻辑崩溃或数据损坏 |
| **影响** | `schemas.py` 集中定义所有 schema；`chat_json()` 使用原生 JSON 模式 + 兜底解析 |
| **状态** | ✅ 已确认 |

---

### ADR-010：笔记预筛选与批量处理

| 项 | 内容 |
|----|------|
| **决策** | 在调用 LLM 前，由代码预筛选笔记：跳过空文件、低于阈值的短内容、仅含代码无自然语言的笔记；短笔记合并为一批一次 LLM 调用 |
| **理由** | 节省 LLM API 调用次数和 token 消耗；避免对无意义内容浪费处理资源；首次运行大量笔记时显著减少耗时 |
| **影响** | `note_filter.py` 负责预筛选和分组；config.yml 新增 `note_filter` 配置段；被跳过的笔记仍标记为已处理 |
| **状态** | ✅ 已确认 |

---

### ADR-011：逐篇 Checkpoint 断点恢复

| 项 | 内容 |
|----|------|
| **决策** | 每处理完一篇笔记后立即将 `processed_notes` 和 `active_memory` 持久化到 `memory.json`；处理失败时跳过当前组继续下一组 |
| **理由** | 如果一批笔记处理到中途 LLM API 报错，已完成的部分不会丢失；下次运行会从断点继续 |
| **影响** | `memory.json` 的写入频率从"全部处理完一次性写入"变为"每篇写一次"；使用 `safe_write_json()` 保证原子性 |
| **状态** | ✅ 已确认 |

---

### ADR-012：前端配置导出

| 项 | 内容 |
|----|------|
| **决策** | `analyze.py` 在生成 dashboard 数据时，同时将前端需要的配置子集导出为 `dashboard/data/config.json` |
| **理由** | Dashboard 是纯静态 HTML/JS，无法直接读取 Python 的 YAML 配置；前端需要知道当前使用哪个 renderer |
| **影响** | `app.js` 通过 `fetch("data/config.json")` 加载配置；不暴露 API key 等敏感信息 |
| **状态** | ✅ 已确认 |

---

### ADR-013：跨周快照（替代周末快照）

| 项 | 内容 |
|----|------|
| **决策** | 周快照生成由"如果是周末"改为"检测到跨越自然周时自动生成"，独立于记忆压缩 |
| **理由** | 用户不一定在周末运行脚本；Road Map 在早期阶段（未触发压缩时）也需要数据支撑 |
| **影响** | `maybe_generate_weekly_snapshot()` 比较 `last_updated` 与当前日期的 ISO 周数，跨周则生成 |
| **状态** | ⚠️ 已被 ADR-016 取代（周快照并入 `history_archive`，不再写独立 `snapshots/` 文件） |

---

### ADR-014：分析产物存放位置（隐藏目录 + 运行状态归代码仓）

| 项 | 内容 |
|----|------|
| **决策** | `memory.json` 等用户记忆资产留在 notes-vault，但从 `analysis/` 迁入隐藏目录 `.mindraft/`；`process_log.jsonl` 与 `.mindraft.lock` 等纯运行状态迁出 notes-vault，放到 mindraft 项目根目录（`logs/`、`.mindraft.lock`） |
| **理由** | memory 是 per-vault 的用户数据，应随笔记备份/迁移，且避免进入推到 GitHub 的代码仓带来隐私风险；而日志与进程锁用户不关心，放代码仓更合理。隐藏目录让 Obsidian 文件树不被 `analysis/` 干扰 |
| **影响** | 路径统一由 `utils.get_memory_path()` / `get_log_path()` 提供；`run.py` 启动时自动迁移旧 `{vault}/analysis/memory.json`；`config.yml → logging.file` 改为相对 mindraft 根目录；`logs/` 与 `.mindraft.lock` 加入 `.gitignore` |
| **状态** | ✅ 已确认 |

---

### ADR-015：像素世界替代像素画形象（AI 导演 + Kaplay.js）

| 项 | 内容 |
|----|------|
| **决策** | 原 Phase 6「像素画形象」（Replicate API 生成 + seed 重绘）整体替换为「AI 导演的像素小人世界」，并拆分为两个 Phase：Phase 6 渲染基建（素材编目 + Kaplay.js 渲染器 + 剧本执行器，无 AI）、Phase 7 AI 导演与场景进化（Python 侧 LLM 场景生成 + 增量进化）。渲染器命名为 `pixel_world`，原 `pixel_art` / `animated_sprite` / `game` 渲染器规划作废（ADR-007 的数据契约与插件机制不变，仅渲染器集合调整） |
| **理由** | 像素世界与 ADR-007 数据/渲染分离架构同构（场景剧本 JSON 即渲染输入）；形象延续性由「场景状态持久化 + 增量变更」天然保证，比图片重绘更稳；去掉外部图像 API 的不确定性与成本 |
| **约束** | ① LLM 场景生成全部在 Python 侧（`analyze.py`），前端只读 `dashboard/data/scene.json`，不在浏览器调 LLM API（ADR-005 / ADR-012）；② 场景进化遵循 ADR-004：LLM 只输出对当前场景的增量变更，Genesis 全量生成仅限首次/重置；③ LLM 输出经 jsonschema 校验 + `assets_manifest.json` 素材 id 引用校验，失败重试一次后保留旧场景（ADR-009）；④ 场景状态存 `{notes_vault}/.mindraft/scene_state.json`，`safe_write_json()` 原子写入（ADR-008 / ADR-014）；⑤ 像素素材包不提交入库（版权问题），Kaplay.js vendor 到 `dashboard/vendor/` 保证离线可用 |
| **状态** | ⚠️ 像素世界方向保留；阶段编号、依赖、素材分发策略由 ADR-019 更新。原 Phase 6–7 合并至 Phase 4A–4C |

---

### ADR-016：统一归档（周快照并入 history_archive，取代 ADR-013）

| 项 | 内容 |
|----|------|
| **决策** | 取消独立的 `snapshots/YYYY-WXX.json` 文件；`history_archive` 条目增加 `iso_week` 与 `trigger` 两个字段，`trigger ∈ {weekly, compression}`：跨周时追加 `weekly` 条目（纯数据拷贝，零 LLM，热层不变），压缩时追加 `compression` 条目（归档 + 热层浓缩写回）。`roadmap.json` 只从 `history_archive` 单数据源生成 |
| **理由** | 原设计中 `history_archive` 快照与 `snapshots/*.json` 是同构数据的两份存储，roadmap 需要合并去重两类来源；统一后少一套文件、少一个写入时机、少一类合并逻辑；同时保留 ADR-013「早期未触发压缩时 Road Map 也有数据」的初衷（weekly 条目承担） |
| **影响** | `maybe_generate_weekly_snapshot()` 改为向 `history_archive` 追加条目（仍在 analyze 入口执行，不受 memory_hash 跳过影响）；`snapshots/` 目录从设计中删除；roadmap 时间轴节点按 `archived_at` 排序，同一周允许 weekly + compression 两个节点并存，无需去重 |
| **状态** | ✅ 已确认 |

### ADR-017：笔记按类别拆分（一篇原笔记 → 多篇 ai_note）

| 项 | 内容 |
|----|------|
| **决策** | 废弃「原笔记与 ai_note 一一对应」：LLM 一次调用将一篇原笔记按内容类别拆分为 1~5 篇小笔记（schema 硬上限 5），分别写入对应 `domain/subcategory/` 目录。拆分规则：归属单一（每段内容只归最主要类别）+ 必要上下文一两句话带入；只要构成独立主题即可单独成篇（哪怕只有两三句话），不构成独立主题的碎片（约 20 字以下）并入最相关片段。domain 仍固定五域；subcategory 增加 config.yml `subcategory_vocabulary` 推荐词表（软约束：优先选用，词表外允许新建并记录 warning 日志）。`memory_updates` / `questions` 仍属于整篇原笔记（顶层字段），与拆分无关。frontmatter 增加 `part: N/M` 序号 |
| **理由** | 回顾笔记时关注的是内容本身而非归属；一篇笔记常同时涉及健身/工作/兴趣等多个类别，拆分后按目录检索更直接；记忆本来就跨域，memory_updates 无需跟着拆；固定推荐词表统一拆分粒度，避免类别发散，同时保留新主题的扩展空间 |
| **影响** | `PROCESS_NOTE_SCHEMA` 改为 `{notes: [...], questions, memory_updates}`（原单篇结构降为 item）；`write_ai_note()` → `write_ai_notes()` 逐篇写入；`analyze.py` 的 recent_notes 从 source→单篇 1:1 假设改为 1:N 列表（原实现会丢条目）；stats 的 `category_counts` 语义变为小笔记文件数；词表经 `skill_loader` 以占位符 `{subcategory_vocabulary}` 注入 role prompt，业务代码不硬编码；存量 ai_notes 不迁移，`--rebuild` 重建 |
| **状态** | 已实现。ADR-020 保留分类拆分，并计划试用单文件输出 |

---

### ADR-018：核心状态边界与保守去重（2026-09-12 复核）

- 初始记忆字段统一由 `memory_state.py` 定义；`schemas.py` 据此生成 memory_updates 的路径/类型约束，处理和分析共用严格读取。仅缺文件可视作新记忆，坏文件不得降级为空数据覆盖展示。
- 每篇笔记先在副本上应用更新，成功 checkpoint 后再成为下一篇的上下文。可捕获的输出/状态写入失败清理本次新建 ai_notes，并保留旧内存状态。
- 原先字符集合相似度和子串去重会丢弃否定句/新增限定条件，违背 ADR-003。改为仅大小写/空白归一后的精确去重；近似表达留给可归档的压缩阶段处理。
- rebuild、旧状态迁移均放入进程锁内；`--dashboard` 不迁移状态；dry-run 可读取旧布局但不移动文件。
- 不改变既有记忆格式，不自动重建用户 vault。各 Markdown 与 memory.json 仍非跨文件事务：进程被强杀于两者写入间可能留下孤立 AI 笔记；事务日志/重放作为后续可靠性增强项，当前不承诺跨文件 crash 原子性。

---

### ADR-019：像素世界作为唯一 MVP 形象，取消 Text Card 前置层

| 项 | 内容 |
|----|------|
| **日期与依据** | 2026-09-12，用户明确要求像素世界替代 Phase 4 用户形象卡，并将 Work Me / Home Me 移出 MVP，作为未来目标 |
| **MVP 边界** | 单用户、单角色、单房间的记忆驱动像素世界；保留已实现的性格侧写卡片。Work/Home 双画像、多房间、换装、NPC、用户操控和 transformation 均不在本轮 |
| **阶段重排** | 新 Phase 4 分 4A 离线渲染、4B 记忆驱动行为、4C 有限增量进化；吸收原 Phase 6–7。Phase 5 关联/链接增强继续保留，但位于 MVP 后，不是像素世界依赖 |
| **数据与调用** | active_memory + 精简 manifest + 当前可见 scene_state 直接作为导演输入；不生成 avatar_data.json，不实现 TextCardRenderer，不依赖尚不存在的 assess_change_magnitude/evolve_avatar。后端一次逻辑导演调用，失败重试一次；历史不进入上下文 |
| **可实现性收敛** | 固定 16×12 网格、固定角色、最多 8 个预设槽位、最多 12 步白名单动作；代码计算路径、校验循环、分配稳定 id。4B 只改行为；4C 每次最多添一件物件，满槽仅改变行为 |
| **状态语义** | scene_state.json 为权威来源，scene.json 是可重导出的投影；成功状态/hash/演化记录一次原子提交。异常保留旧状态，缺导出无需再调 LLM，坏状态和素材版本不兼容不自动创世 |
| **素材与渲染** | 固定引擎版本、vendor 本地依赖；随仓库提供可分发的最小示例素材并记录来源/许可，外部素材可选。Aseprite 不是必需工具。原“全部素材不入库”的约束取消，避免新 checkout 无法复现 |
| **未来目标** | Work Me / Home Me 是同一用户的多视角，而非本次双人格数据模型。未来开始时再决定契约与表现形式，不预建闲置字段 |
| **状态** | 4A–4C 均已合并。用户于 2026-12-07 验收像素世界 MVP |

---

### ADR-020：分类片段独立于生成文件

| 项 | 内容 |
|----|------|
| **日期与依据** | 2026-12-07，像素世界 MVP 验收后复核笔记处理。现有 vault 中 21 篇原笔记对应 74 个生成文件，用户希望按分类阅读并控制文件增长 |
| **决策** | 保留 ADR-017 的分类拆分和按原笔记提取记忆。分类浏览读取片段索引。片段有稳定的 ID、来源和可解析位置，Phase 5 以片段 ID 建立关系 |
| **实施顺序** | 先用现有生成文件验证分类视图，再小范围试用每篇原笔记生成一份带分类段落的 Markdown。试用后确认默认布局和存量迁移。用日内草稿与续写样本确认刷新需要，避免重放记忆更新 |
| **状态** | 分类浏览已合并，单文件布局于 2026-12-11 确认为默认。切换配置只影响之后首次处理的笔记，用户可显式重建存量。日内续写采用短草稿自动重试与单篇显式刷新，见[阶段与验收标准](Mindraft.md#pre-phase-5-note-processing)。 |

---

## 实现阶段状态

| 阶段 | 状态 | 完成日期 | 核心产物 |
|------|------|---------|---------|
| Phase 0：基础骨架 | ✅ 已完成 | 2026-07-25 | `.gitignore`、`.env.example`、`requirements.txt`、`config.yml`、LLM 抽象层、`run.py` 骨架、基础设施（`utils.py`、`schemas.py`、`prompts.py`） |
| Phase 1：笔记处理核心 | ✅ 已完成 | 2026-07-26 | `process_notes.py`、`note_filter.py`、skill 系统、`memory.json` |
| Phase 2：Dashboard MVP | ✅ 已完成 | 2026-08-05 | `analyze.py`、Dashboard HTML/JS、`serve.py` |
| Phase 3：记忆系统完善 | ✅ 已完成人工验收 | 2026-09-12 | 记忆压缩、统一归档、MBTI 描述、Road Map |
| Phase 4A：离线像素世界竖向原型 | ✅ 4A.2 已合并 | 2026-12-06 | 单角色/房间、素材、场景契约、Dashboard 示例、暂停与降级 |
| Phase 4B：记忆驱动场景行为 | ✅ 已实现并验证 | 2026-12-06 | `scene.py`、导演 role/skill/schema、`scene_state`、缓存、导出与恢复 |
| Phase 4C：有限增量进化 | ✅ 已合并并通过用户验收 | 2026-12-07 | 稳定物件 id、有限新增、演化日志、真实 vault 端到端检查 |
| Phase 5 前：笔记分类浏览与产物整理 | 分类浏览与单文件默认布局已合并，日内续写已实现 | — | 分类浏览、单文件布局、稳定片段 ID、草稿重试、单篇刷新 |
| Phase 5：笔记关联与链接增强 | 5A–5D 均已合并（PR #13–17），真实 vault 工程验证完成，用户日常使用验收待记录 | 2026-12-12 | Dashboard 相关段落、Obsidian 双向块链接、按需网页摘要、全库关系图 |
| Future：多视角形象 | ⬜ 延后 | — | Work Me / Home Me、多房间、多角色、互动等 |


---

## Grilling 记录（持续更新）

> 每次 grilling 会议后追加记录，包括关键决策、待确认想法、延后项。以下为历史记录；其中 Text Card、avatar_data、原 Phase 6–7 编号和双画像契约已由 ADR-019 取代，不作为当前实现依赖。

### 2026-07-26 Phase 1 规划 grilling

**决策结论**

| 决策项 | 结论 |
|---|---|
| 范围边界 | 以 `Mindraft.md` §9 为准；Phase 1 只实现核心笔记处理链路，不提前实现压缩、tag 升级、summary_style、relationships 等 |
| `memory.json` 结构 | 硬编码五域：`work`, `life`, `growth`, `wellbeing`, `identity`，不允许 LLM 新增自定义域 |
| `memory_updates` path | 点号路径，如 `work.ongoing_projects` |
| 非法 action | 静默忽略 + `logger.warning` |
| `ai_notes/` 目录映射 | `ai_notes/{category}/{filename}` |
| 文件名生成 | LLM 生成英文 `title`，系统 slugify，例如 `productive-friday.md` |
| 重复文件名 | 追加数字，例如 `productive-friday-2.md` |
| 覆盖策略 | Phase 1 不覆盖；frontmatter 保留 `source` 字段用于后续映射 |
| Batching | Phase 1 不做，作为未来优化项 |
| 失败语义 | 失败跳过，不标记为已处理，下次重试 |
| 视为失败的情况 | API 异常、JSON 解析失败、schema 校验失败、写入异常、非法 `category` |
| Tags | 进入 `memory.json.tag_candidates`，只累计 `count`，`status: pending`，不升级；格式强制英文小写连字符 |
| `--dry-run` | 调用 LLM，但不写入文件 |
| 测试 | fixture-based mock 测试 + 人工验收 |
| 文档更新 | Phase 1 完成后更新 `Mindraft-AI-Reference.md` 和 `Mindraft-Log.md` |

**延后/待确认想法**

- Batching 短笔记作为未来优化项
- `summary_style.yml` 延后到 Phase 2/3
- `related_notes` 从 Phase 1 schema 移除，延后到 Phase 5
- Tag 升级机制（count ≥ 3 → active）延后到 Phase 3
- Dashboard 可视化可简化（静态列表/卡片替代 Chart.js 柱状图和 CSS Grid 热力图）
- Phase 6 像素画形象作为最后增强项
- URL 抓取、追问交互、关系网络图可视化延后到 Phase 5+ 优化

### 2026-08-03 Phase 2 规划 grilling

**决策结论**

| 决策项 | 结论 |
|---|---|
| 范围边界 | 最小静态 Dashboard MVP：最近笔记列表 + active_memory 五域摘要 + tag_candidates + 每日一句 + 暗色主题 + 本地服务器。不做 Chart.js 字数图、CSS Grid 热力图、形象、记忆压缩、跨周快照。 |
| 数据文件 | 全部写入 `mindraft/dashboard/data/`：`summaries.json`、`stats.json`、`recent_notes.json`、`config.json` |
| 每日一句 + 五域摘要 | 合并为一次 LLM 调用，prompt 硬编码在 `scripts/prompts.py`，返回 JSON 经 schema 校验 |
| 每日一句风格 | 带情绪/叙事色彩，像安静观察者，150 字以内，中文 |
| 五域摘要 | 每域一句自然语言，顺序固定 work/life/growth/wellbeing/identity |
| 最近笔记列表 | 最多 10 篇，按 `memory.json.processed_notes` 顺序，最后处理在前；`processed_at` 取 `ai_notes/` 文件 mtime |
| `stats.json` | 总笔记数 + 五域 category 计数 |
| 主题/响应式 | 只做 dark 主题，桌面优先 |
| `run.py` 默认行为 | 只处理新笔记；`--analyze` 生成数据 + 启动服务器 + 打开浏览器；`--serve` 只启动服务器；`--dry-run` 不写入 |
| `--analyze --dry-run` | 调用 LLM 但不写入文件、不启动服务器、不打开浏览器 |
| LLM 失败 | `summaries.json` fallback，`daily_insight` 显示固定文案，五域摘要为空，Dashboard 仍可启动 |
| 测试 | 全人工验收，不写前端自动化测试 |
| ADR-013 跨周快照 | 延后到 Phase 3，与 Road Map Timeline 一起实现 |
| 文档更新 | 同步更新 `Mindraft.md` §9/§10、`Mindraft-AI-Reference.md` §7 |

### 2026-08-17 Phase 3 规划 grilling

**决策结论**

| 决策项 | 结论 |
|---|---|
| 范围边界 | 以 `Mindraft.md` §9 Phase 3 为准：记忆压缩 + memory_compression.yml + tag 升级 + profile.json（MBTI 描述）+ roadmap.json + analysis_style.yml + Dashboard 两个新卡片 + ADR-013 跨周快照。**不含 Chart.js 字数图 / 活跃日历**（用户确认：非核心，继续延后） |
| 压缩触发时机 | 每篇笔记 checkpoint 后立即检查 token 阈值并压缩（与 §5.3 流程一致，保证 LLM 输入 token 恒定） |
| 压缩后仍超目标 | 接受现状 + 记 warning，下次超阈值再次触发；不做压缩循环 |
| 压缩失败语义 | 归档已完成则保留归档，active_memory 保持未压缩原样，记 error，流程不中断，下次运行重试 |
| Tag 升级 | `count ≥ 3 → status: active`，在 `update_tag_candidates()` 内升级；**只做 Dashboard 展示区分**，不注入 process_note prompt |
| 跨周快照 vs hash 跳过 | `maybe_generate_weekly_snapshot()` 在 analyze 入口执行（纯数据拷贝，零 LLM），**不受 memory_hash 跳过影响**；hash 跳过只控制 LLM 摘要类数据 |
| Road Map 一句话描述 | **模板生成**（从快照字段拼接），不引入新 LLM 调用 |
| roadmap.json 数据源 | 合并 `history_archive` + `snapshots/*.json` 两类，按周排序为时间轴节点 |
| MBTI 描述 LLM 调用 | **并入现有 summaries 那一次调用**（数据源同为 active_memory）；输出拆写 `summaries.json` + `profile.json` 两个文件（文档契约不变） |
| summary_style.yml | Phase 3 建出并与 analysis_style.yml 一起接入 dashboard 摘要调用（改走 skill_loader）；补上 Phase 1 延后项 |
| MBTI 数据源 | 只用 `active_memory`（ADR-002 token 恒定原则）；修正 §6「基于近 4 周笔记」的字面表述 |
| MBTI vs 每日一句定位 | 每日一句 = 当日洞察（≤150 字）；MBTI 描述 = 基于长期记忆的性格画像段落，时间尺度不同 |
| dry-run | 压缩与快照逻辑照常执行（含 LLM 调用），但不写入 memory.json / snapshots / dashboard 数据 |
| 测试 | fixture mock 测试（含调低阈值触发压缩的用例）+ 真实 vault 人工验收 |

**延后/待确认想法**

- Chart.js 字数趋势图、CSS Grid 活跃日历继续延后（Phase 5 候选）
- Tag 升级注入 prompt 引导 LLM 复用 active tags：延后，观察展示区分是否够用
- Road Map 节点描述如需更有叙事感，后期可升级为 LLM 生成

### 2026-08-18 Phase 3 grilling 第二轮

**决策结论**

| 决策项 | 结论 |
|---|---|
| 压缩职责重定义（方案 C） | 归档保正确性（纯拷贝，「只增不减」的落点），压缩只负责热层质量。「不丢信号」不再是验收承诺：测试只断言结构合法 + token ≤ 目标，蒸馏质量靠人工抽查 |
| 压缩写入原子性 | LLM 压缩成功后一次 `safe_write_json` 同时完成「归档追加 + 热层替换」；失败 = memory.json 无任何变化，下次运行重试。**废除 2026-08-17「归档已完成则保留归档」的失败语义**——归档与写回同属一个 memory.json，两次写入会引入「已归档未压缩」中间态与重复归档去重问题 |
| 统一归档 | 见 ADR-016（取代 ADR-013）：`history_archive` 条目加 `iso_week` + `trigger` 字段，`snapshots/` 目录取消，roadmap 单数据源 |
| 热层两区结构 | 原文区（最新 ~300 token，逐字保留，不参与压缩，零漂移由结构保证）+ 浓缩区（子预算 900 token，超预算时整体再浓缩） |
| 压缩批次规则 | 触发（热层 > 1500）时原文区砍到只剩最新 300 token，其余作为一个批次、一次 LLM 调用浓缩完毕；不预估浓缩比、不多轮；仍超目标按既有决策「接受 + warning」 |
| 漂移的定位 | 接受为特性而非缺陷：老内容允许被重复浓缩、缓慢漂移，因为人对自我的认知本就近重远轻。不可能三角（token 硬上限 / 老信号永留上下文 / 文本最多改写一次）牺牲第三者；原文区结构保证每段原文最多经历一次大损失浓缩 |
| token 估算 | 接受粗估，不按 provider 校准：阈值本身是经验值，估算误差与阈值任意性同量级 |
| 缺文件即生成 | analyze 入口检查 `dashboard/data/` 契约文件齐全性，缺任何一个则无视 memory_hash 跳过、强制重新生成（解决 Phase 3 上线后 `profile.json`/`roadmap.json` 首次不会生成的问题） |
| memory_hash 口径 | 只对 `active_memory` 计算，不含 `history_archive`：归档追加不触发 summaries/MBTI 重新生成。理由是 UX 一致性——memory 没变，用户看到的内容就不该变 |
| 可调参数 | 原文区保留 300 / 浓缩区预算 900 / 压缩阈值 1500 均入 `config.yml`，后续按实际漂移速度与调用频率调整 |

**延后/待确认想法**

- 压缩批次大小（300/900/1500）为初值，实现后按真实笔记数据观察调整

---

## 关键约定

### 目录结构约定

```
notes-vault/
├── raw_notes/          ← 原始笔记（Obsidian 写入，绝对不修改）
├── ai_notes/           ← AI 处理结果（按类别存放）
│   ├── work/
│   └── life/
└── .mindraft/          ← 分析产物（隐藏目录，JSON 文件）
    ├── memory.json
    ├── scene_state.json   ← Phase 4B/C 规划
    └── relationships.json ← Phase 5，MVP 后

mindraft/
├── config.yml          ← 主配置文件
├── run.py              ← CLI 入口
├── logs/               ← process_log.jsonl（运行日志，gitignore）
├── .mindraft.lock      ← 进程锁（运行时自动创建，gitignore）
├── scripts/            ← Python 处理脚本
│   ├── llm/            ← LLM 抽象层
│   ├── process_notes.py
│   ├── note_filter.py  ← 笔记预筛选与批量分组
│   ├── analyze.py
│   ├── serve.py
│   ├── schemas.py      ← LLM 返回 JSON Schema
│   ├── prompts.py      ← Base Role 定义
│   └── utils.py        ← 原子写入、进程锁、token 估算、日志
├── skills/             ← AI Skill YAML 配置
└── dashboard/          ← 前端静态文件
```

### 命名约定

| 类别 | 可选值 |
|------|--------|
| LLM 提供者 | `kimi` \| `openai` \| `anthropic` \| `deepseek` |
| 渲染器类型 | `pixel_world`（记忆驱动场景和离线示例） |
| 世界更新 | 4B 行为更新 / 4C 有限物件新增；MVP 不做变化量级评估 |
| Memory 操作 | `APPEND_TO` \| `SET_IF_NEW`（仅这两种，其余忽略） |
| Token 估算 | `char_ratio`（默认）\| `tiktoken` |
| 笔记处理 | `skip`（预筛选跳过）\| `single`（独立处理）\| `batch`（合并处理） |

### 关键文件路径（运行时）

| 文件 | 路径 |
|------|------|
| 主配置 | `mindraft/config.yml` |
| 记忆状态 | `{notes_vault}/.mindraft/memory.json` |
| 像素世界场景状态 | `{notes_vault}/.mindraft/scene_state.json` |
| 关联图谱 | `{notes_vault}/.mindraft/relationships.json` |
| AI 处理日志 | `mindraft/logs/process_log.jsonl` |
| 进程锁 | `mindraft/.mindraft.lock` |
| 前端配置 | `mindraft/dashboard/data/config.json` |
| 像素世界场景剧本 | `mindraft/dashboard/data/scene.json` |

---

## 待解决问题

> 每阶段结束后在此记录待确认问题，确认后标记解决。

Phase 4A 先验证引擎固定版本、最小素材与动作适配、默认示例可复现；这些是实施验收项，不要求先购买素材或实现 Text Card。详见产品方案 §5.6 与 §9。

---

## 实现汇总历史

> 每阶段完成后，AI Agent 在此追加汇总，包括：完成内容、主要决策、遇到的问题、下一阶段建议。

（以下按日期保留实现历史；当前状态以上方阶段表与最新 ADR 为准。）

---

### Phase 0 实现汇总（2026-07-25）

**完成内容**
1. 创建项目基础文件：`.gitignore`、`.env.example`、`requirements.txt`
2. 创建 `config.yml`：配置 notes-vault 路径、LLM provider、API keys、skill 开关、日志与 token 估算等
3. 搭建 LLM 抽象层：`scripts/llm/base.py`（抽象基类 + JSON 兜底解析）、`scripts/llm/kimi.py`、`scripts/llm/openai.py`、`scripts/llm/anthropic.py`、`scripts/llm_factory.py`
4. 创建基础设施 `scripts/utils.py`：配置加载（含 `${ENV}` 占位符解析）、`token_estimate()`、`safe_write_json()` 原子写入、`get_process_lock()` 进程锁、`setup_logging()` 日志初始化
5. 创建 `scripts/schemas.py`：`PROCESS_NOTE_SCHEMA`、`BATCH_PROCESS_SCHEMA`、`validate_llm_output()`
6. 创建 `scripts/prompts.py`：统一 Base Role 定义
7. 创建 `run.py` CLI 入口：支持 `--dry-run`、`--notes-only`、`--analyze`、`--serve` 参数，dry-run 不写入业务状态文件
8. 创建占位模块 `scripts/process_notes.py`、`scripts/analyze.py`、`scripts/serve.py`，确保 run.py 各模式可导入不崩溃
9. 修正 `scripts/llm/kimi.py` 的 base URL 为官方最新地址 `https://api.kimi.com/coding/v1`（同步更新 `doc/Mindraft-Technical.md` 示例）
10. 将验证脚本移入 `tests/` 目录：`tests/test_llm_mock.py`（mock 测试）、`tests/test_llm_real.py`（真实 API 测试）

**验证结果**
- `pip install -r requirements.txt` 成功
- `python run.py --dry-run` 成功执行，控制台与日志文件均有输出，未写入 `memory.json` 等业务状态文件
- 并发测试：第二个 `run.py` 实例被进程锁拒绝，退出码 1
- LLM 抽象层通过 mock 测试：文本对话、JSON 模式、markdown 代码块兜底解析均正常
- 真实 Kimi API 调用测试通过：文本对话与 JSON 模式均返回正常响应

**主要决策**
- `_resolve_env_placeholders()` 对未设置的环境变量保留原样，不强制所有 provider 的 key 必须同时存在，降低多 provider 配置门槛
- `llm_factory.py` 中 Anthropic provider 采用延迟导入，避免未安装 `anthropic` 包时模块级崩溃
- `setup_logging()` 在重复调用时清除旧 handler，防止日志重复输出
- Kimi base URL 确定为 `https://api.kimi.com/coding/v1`（已同步更新代码与 `doc/Mindraft-Technical.md`）

**待确认问题**
1. ✅ `notes_vault_path` 已确认：`~/Developer/GitHub/notes-vault` 正确
2. ✅ 验证脚本已移入 `tests/` 目录
3. ✅ 真实 Kimi API 调用测试通过，Phase 0 可进入人工审查

---

### Phase 1 实现汇总（2026-07-26）

**完成内容**
1. 创建 `skills/` 目录与 Skill 配置：`skills/note_style.yml`、`skills/tagging.yml`。
2. 创建 `scripts/skill_loader.py`：按 operation 与启用开关自动拼装 system prompt。
3. 重写 `scripts/prompts.py` 中 `NOTE_PROCESSOR_ROLE`：明确五域 `active_memory` 结构、合法 `memory_updates` 路径与操作、输出 JSON 格式。
4. 更新 `scripts/schemas.py`：`PROCESS_NOTE_SCHEMA` 增加 `title`、category 改为五域（`work|life|growth|wellbeing|identity`）、`memory_updates.action` 收紧为 enum、`tags` 增加英文小写连字符 pattern；移除 `related_notes`（Phase 5 使用）。
5. 调整 `config.yml`：`note_filter.batch_short_notes` 设为 `false`，明确 Phase 1 不做 batching。
6. 创建 `scripts/note_filter.py`：跳过空文件、过短内容、无自然语言笔记；`group_notes_for_processing` Phase 1 逐篇返回。
7. 扩展 `scripts/utils.py`：新增 `get_nested()` / `set_nested()` / `exists_nested()` 支持点号路径字典访问。
8. 重写 `scripts/process_notes.py`：
   - `create_initial_memory()`：五域硬编码结构。
   - `process_new_notes()`：扫描 → 过滤 → 逐篇 LLM 处理 → schema 校验 → 写入 `ai_notes/` → 应用 `memory_updates` → 更新 `tag_candidates` → 逐篇 checkpoint 持久化 `memory.json`。
   - `apply_memory_updates()`：仅 `APPEND_TO` / `SET_IF_NEW`，非法操作静默忽略并 warning。
   - `write_ai_note()`：按 `ai_notes/{category}/{slug}.md` 写入，重复文件名追加 `-2`、`-3`，不覆盖，frontmatter 含 `source`。
   - `update_tag_candidates()`：累计 `count`，`status` 固定 `pending`。
9. 更新 `run.py`：`--dry-run` 调用 `process_new_notes(dry_run=True)`；`--notes-only` 调用完整处理流程。
10. 创建 `tests/test_process_notes.py`：fixture mock 测试覆盖正常处理、dry-run 不写入、跳过笔记、失败重试四种场景。

**验证结果**
- `python tests/test_process_notes.py` 通过：ai_notes 输出、memory.json 更新、tag_candidates 累计、失败不标记均正常。
- `python tests/test_llm_mock.py` 通过，未破坏既有 LLM 抽象层测试。
- 使用真实 Kimi API 在临时 vault（2 篇笔记）上执行 dry-run，成功调用 LLM 并返回正确 category，未写入文件。
- 在真实 `notes-vault`（22 篇笔记）上执行 `python run.py --dry-run` 可达第 2 篇笔记处理，因 21 次 API 调用总耗时超过 300 秒前台超时；改为小批量验证后确认 pipeline 可用。

**主要决策**
- `active_memory` 采用硬编码五域：`work`、`life`、`growth`、`wellbeing`、`identity`；不允许 LLM 新增自定义域。
- `memory_updates` 使用点号路径，非法 action 静默忽略并记录 warning。
- `ai_notes/` 文件名由 LLM 生成英文 title 经 slugify 得到，重复时追加数字，Phase 1 不覆盖已存在文件。
- Phase 1 不做 batching、不做记忆压缩、不做 tag 升级、不处理 `related_notes`。
- 失败语义：单篇失败跳过，不标记为已处理，下次运行自动重试。

**遇到的问题**
- 真实 vault 22 篇笔记 dry-run 前台超时：API 调用顺序执行，总耗时超过 300 秒。计划在 Phase 2 考虑加入 rate/timeout 控制或允许用户分批处理，不作为 Phase 1 阻塞项。

**下一阶段建议**
- Phase 2：Dashboard MVP，优先做最小静态页面（笔记列表 + memory 摘要 + 每日一句），可视化图表可延后。

**待确认问题**
1. ✅ 五域 `active_memory` 结构已确认
2. ✅ `memory_updates` 路径与 action 语义已确认
3. ✅ `ai_notes/` 目录映射、文件名生成、覆盖策略已确认
4. ✅ 失败语义已确认
5. ✅ Tags Phase 1 只累计不升级已确认
6. ✅ `--dry-run` 调用 LLM 但不写入已确认

---

### Phase 2 实现汇总（2026-08-05）

**完成内容**
1. 扩展 `scripts/prompts.py`：新增 `DASHBOARD_SUMMARY_ROLE`，定义每日一句 + 五域摘要的生成任务，中文叙事风格。
2. 扩展 `scripts/schemas.py`：新增 `DASHBOARD_SUMMARY_SCHEMA`，校验 LLM 返回的 6 个字段。
3. 重写 `scripts/analyze.py`：
   - 读取 `memory.json`；不存在时回退到空结构。
   - 扫描 `ai_notes/` 生成 `recent_notes.json`（最多 10 篇，`processed_at` 取文件 mtime）。
   - 统计五域 category 文件数量生成 `stats.json`。
   - 调用一次 LLM 生成 `summaries.json`（每日一句 + 五域摘要 + `tag_candidates`）。
   - LLM 失败时 fallback，Dashboard 仍可启动。
   - dry-run 时调用 LLM 但不写入任何文件。
4. 创建 Dashboard 前端：
   - `dashboard/index.html`：暗色主题骨架，空状态提示。
   - `dashboard/style.css`：暗色主题、桌面优先、响应式卡片布局。
   - `dashboard/app.js`：异步加载 `data/config.json`、`summaries.json`、`stats.json`、`recent_notes.json` 并渲染。
5. 更新 `scripts/serve.py`：支持 `open_browser` 参数，启动 `http.server` 服务 `dashboard/` 目录。
6. 更新 `run.py` 命令语义：
   - 默认只处理新笔记。
   - `--analyze` 生成数据 + 启动服务器 + 自动打开浏览器。
   - `--serve` 只启动服务器，不生成数据。
   - `--dry-run` 不写入；`--analyze --dry-run` 不启动服务器/浏览器。
7. 更新文档：
   - `doc/Mindraft.md` §9 Phase 2 描述、§10 `run.py` 命令表。
   - `doc/Mindraft-AI-Reference.md` §7 Phase 2 状态。
   - `doc/Mindraft-Log.md` Phase 2 grilling 记录 + 本实现汇总。
8. 更新 `.gitignore`：排除 `dashboard/data/` 生成数据文件。

**验证结果**
- `python3 -m py_compile` 通过 `scripts/analyze.py`、`scripts/serve.py`、`run.py`。
- `python3 tests/test_process_notes.py` 与 `python3 tests/test_llm_mock.py` 通过，未破坏 Phase 1 功能。
- 使用 mock LLM 验证 `analyze.py` 端到端：正确生成 `summaries.json`、`stats.json`、`recent_notes.json`、`config.json`。
- 验证 `generate_dashboard_data(dry_run=True)`：调用 LLM 但不写入 `dashboard/data/`。
- `serve.py` smoke test：在临时端口上成功返回 `index.html` 且包含关键结构。
- 在临时测试 vault 上执行完整流程：`python run.py` 处理笔记 → `python run.py --analyze` 生成数据并自动打开浏览器，Dashboard 正确展示页眉、最后更新时间、每日一句、五域摘要卡片、tag 候选列表、最近 10 篇笔记列表。
- 空状态测试：`rm -rf dashboard/data` 后执行 `python run.py --serve`，页面显示「还没有生成 dashboard 数据」。
- LLM 失败 fallback 测试：临时改错 API key 后执行 `--analyze`，Dashboard 仍能启动并显示 fallback 提示。

**主要决策**
- Phase 2 采用最小静态 MVP：不做 Chart.js / 热力图，不做形象/压缩/跨周快照。
- 每日一句 + 五域摘要合并为一次 LLM 调用，prompt 硬编码在 `scripts/prompts.py`。
- 前端数据写入 `mindraft/dashboard/data/`，由 `.gitignore` 排除。
- `run.py` 默认只处理笔记，`--analyze` 负责生成数据并启动服务。
- LLM 失败时 Dashboard 仍可启动，显示 fallback 提示。
- `processed_at` 使用 `ai_notes/` 文件 mtime，避免回改 Phase 1 `memory.json` schema。

**遇到的问题**
- 无。

**下一阶段建议**
- Phase 3：记忆压缩机制、`analysis_style.yml` skill、MBTI 描述、Road Map Timeline、Chart.js 字数图/活跃日历、跨周快照 ADR-013。

**待确认问题**
1. ✅ Phase 2 范围边界已确认
2. ✅ 每日一句风格与五域摘要结构已确认
3. ✅ `run.py` 新命令语义已确认
4. ✅ 数据文件路径与 schema 已确认
5. ✅ ADR-013 跨周快照延后到 Phase 3 已确认


---

### LLM 输出健壮性修复汇总（2026-08-08）

**背景**
`llm_reasoning_effort: none`（DeepSeek 关闭思考模式）时，`run.py` 处理 21 篇笔记出现 7 个 ERROR（6 个 JSON 控制字符解析失败、1 个 category schema 校验失败）和若干 memory_updates WARNING；`high` 时错误明显减少。

**完成内容**
1. `category` 字段拆分：LLM 返回从单字段 `category`（`域/子分类` 拼接字符串）改为 `domain`（enum 五选一）+ `subcategory`（slug 正则）两个独立字段，校验通过后由 `process_notes.py` join 回 `category`，下游目录结构、frontmatter、dashboard 统计格式不变。同步更新 `scripts/schemas.py`、`scripts/prompts.py`、`scripts/process_notes.py`、`tests/test_process_notes.py`。
2. 新增 `skills/json_output.yml`：JSON 输出硬约束（只输出合法 JSON、字符串内禁止原始换行/制表符、APPEND_TO 仅限列表路径、memory_updates path 禁止自创/换域前缀），并在 `config.yml` 注册开关。
3. 修复 `scripts/prompts.py` 与 `create_initial_memory()` 的不一致：`life.recent_mood_trend` 标注从「字符串列表」改为「字符串」；`NOTE_PROCESSOR_ROLE` 追加「输出硬约束」小节。
4. `scripts/llm/base.py` `extract_json()`：解析失败时用 `json.loads(cleaned, strict=False)` 重试，容忍字符串值内未转义的控制字符。
5. `scripts/process_notes.py` 新增 `_call_with_retry()`：单篇失败自动重试一次，仍失败才记 ERROR 跳过。
6. 日志可读性：新增 `_friendly_error()` 将底层异常翻译为中文说明（如 `LLM 返回的内容不是合法 JSON`），所有 warning/error 注明系统处理方式（已忽略 / 已跳过 / 自动重试）。
7. 修复 `tests/test_llm_mock.py` 既有 bug：mock 写死 patch `scripts.llm.kimi.OpenAI`，与当前 provider（deepseek）不匹配导致真实 API 调用 401；改为按 `config['llm_provider']` 动态 patch。
8. 文档同步：`doc/mindraft-technical.md`（config 开关、extract_json、json_output skill、NOTE_PROCESSOR_ROLE、PROCESS_NOTE_SCHEMA、重试与日志说明）、`doc/Mindraft.md`（skills 目录树、skill 挂载表、处理流程字段解析）、`doc/Mindraft-AI-Reference.md`（校验失败语义）。

**验证结果**
- `tests/test_process_notes.py` 5 个测试全过（含新增的 transient 失败重试恢复用例）。
- `tests/test_llm_mock.py` 全过（含新增的 extract_json 控制字符容忍用例）。
- `python run.py --dry-run` 正常走完。
- 真实运行 `python run.py`（21 篇笔记，`llm_reasoning_effort: none` 下对比）：0 ERROR，仅剩 2 条 memory_updates WARNING（LLM 自创路径 / 写错域前缀，已忽略），随后通过 json_output skill 补充路径约束。

**主要决策**
- category 不放宽 schema，而是拆字段让模型免于拼接格式字符串；enum 是最强约束。
- 三层防御：skill/prompt 强约束（降低犯错概率）→ `strict=False` 容错（修复控制字符）→ 重试一次（吸收偶发失误）。
- 失败的笔记不标记为已处理，下次运行自动重试，语义保持不变。

**遇到的问题**
- 验证期间 DeepSeek API key 失效（401），真实 LLM 对比验证在 key 更新后完成。


---

### 移除 `--notes-only` 参数（2026-08-13）

**背景**
`python run.py --notes-only` 与无参数的默认行为完全等价（都是 `process_new_notes()` 只处理新笔记），属于冗余 flag。

**完成内容**
1. `run.py`：删除 `--notes-only` 参数及其分支，默认行为不变（只处理新笔记）。
2. 文档同步：`AGENTS.md`（目录说明 + 常用命令补充 `python run.py` 默认行为解释）、`doc/Mindraft.md`（§10 命令表、Phase 1 验收标准）、`.kimi-code/skills/mindraft-test-runner/SKILL.md`。

**主要决策**
- 无参数的 `python run.py` 即"只处理新笔记"，语义由 `memory.json → meta.processed_notes` 保证：已处理的跳过，上次失败未登记的重试。


---

### run.py 命令语义重设计（2026-08-13）

**背景**
旧命令语义不直观：默认只处理笔记，`--analyze` 反而生成 dashboard 数据并启动服务，`--serve` 只启动服务且不打开浏览器。Dashboard 是用户每天查看分析结果的主要入口，命令设计应围绕完整流程展开。

**完成内容**
1. `run.py` 三个命令重新设计：
   - `python run.py`：完整流程（处理新笔记 → 生成 dashboard 数据 → 启动服务并打开浏览器）。
   - `python run.py --analyze`：全部 AI 分析（处理新笔记 + 生成 dashboard 数据），不启动服务。
   - `python run.py --dashboard`：只启动服务并打开浏览器（取代 `--serve`，且改为自动打开浏览器）。
   - `--dry-run`：对全部 AI 步骤（笔记处理 + analyze）干跑，不写文件、不启动服务。
2. 服务启动移到进程锁之外：AI 工作在锁内完成后释放锁再启动服务，避免默认命令在服务运行期间长期占用 `.mindraft.lock`（旧 `--analyze` 在锁内启动服务）。
3. 移除 `--serve` 参数；不保留"只处理笔记"入口（dashboard 每天使用，analyze 的 LLM 成本可接受）。
4. 文档同步：`AGENTS.md`（目录说明 + 常用命令）、`doc/Mindraft.md`（§10 命令表、Phase 2 实现内容与验收标准）、`.kimi-code/skills/mindraft-test-runner/SKILL.md`（默认验证命令改为 `--analyze`，注明无参命令会阻塞）。

**主要决策**
- 默认命令 = 完整流程并打开 dashboard，因为 dashboard 是日常主要查看入口。
- `--analyze` 语义从"只生成 dashboard 数据"改为"全部 AI 分析"，命令按「做多少工作」分层：dashboard（无 AI）< analyze（全部 AI）< 默认（全部 AI + 服务）。


---

### 新增 `--rebuild` 参数（2026-08-16）

**背景**
需要一个「清空本地全部分析结果，从头重新分析」的入口（例如 prompt/skill 调整后想整体重建）。flag 命名讨论后选定 `--rebuild`：`--refresh` 暗示增量更新，`--new` 语义含糊，`--reset` 只表达清空不表达重建。

**完成内容**
1. `scripts/utils.py` 新增 `reset_analysis_state(config)`：删除 `{vault}/analysis/memory.json`、`process_log.jsonl`（按 `config.logging.file` 定位）、`{vault}/ai_notes/` 整个目录、`dashboard/data/*.json`；`raw_notes/` 与 `.mindraft.lock` 不动。返回已删除路径列表。
2. `run.py` 新增 `--rebuild`：先清空再落入正常流程——`--rebuild` 走完整流程（处理全部笔记 → 生成 dashboard 数据 → 启动服务），`--rebuild --analyze` 只重建不启动服务。与 `--dry-run`、`--dashboard` 互斥（`parser.error`）。
3. 清空必须先于 `setup_logging()` 调用：日志文件句柄一旦打开，删除 `process_log.jsonl` 后新日志会写入已删除的 inode（`run.py` 中有注释）。
4. `process_log.jsonl` 按用户决定直接删除，不归档；`memory.json` 不做备份（可由 raw_notes 完全重建）。
5. 文档同步：`AGENTS.md`（目录说明 + 常用命令）、`doc/Mindraft.md`（§10 命令表）。

**主要决策**
- 「记忆只增不减」原则针对的是 LLM `memory_updates` 的增量语义；`--rebuild` 是用户显式发起的整体重建，memory 是从 raw_notes 派生的可再生产物，二者不冲突。
- 重建后靠 `process_new_notes` 对缺失 `memory.json` 自动创建初始结构来恢复，无需额外初始化逻辑。

**验证结果**
- 临时 vault 单测 `reset_analysis_state`：四类产物全部删除、二次调用返回空列表。
- `pytest` 5 个测试全过；`python run.py --help` 输出新参数。
- 测试期间误删了真实 `dashboard/data/*.json`（reset 函数硬编码项目内 dashboard 目录），已通过 `python run.py --analyze` 重新生成恢复。


---

### dashboard 数据按 memory 哈希跳过重复生成（2026-08-16）

**背景**
`run.py --analyze` 每次无条件调 LLM 重新生成五域摘要和每日一句，即使 memory 完全没变——既浪费 LLM 调用，同样的数据文案还每次漂移。用户确认「每日一句」的定位是「基于当前记忆的一句洞察」而非每天强制翻新，因此 memory 不变时 dashboard 数据不应重新生成。

**完成内容**
1. `scripts/analyze.py`：
   - 新增 `_memory_hash()`：对 memory 字典做规范化 JSON（sort_keys）后的 sha256。
   - 新增 `_dashboard_up_to_date()`：`dashboard/data/config.json` 中的 `memory_hash` 与当前一致且 `summaries/stats/recent_notes` 三个数据文件齐全时视为已是最新。
   - `generate_dashboard_data()` 在加载 memory 后先比对哈希，未变化则直接返回（零 LLM 调用、不重写文件）；dry-run 不受影响（始终调用 LLM 验证 pipeline）。
   - `config.json` 新增 `memory_hash` 字段；dashboard 数据目录提取为模块常量 `DASHBOARD_DATA_DIR`（便于测试 patch）。
2. 新增 `tests/test_analyze.py`：memory 未变跳过、memory 变化重新生成、数据文件缺失重新生成三个用例。
3. 文档同步：`AGENTS.md`（常用命令注释）、`doc/Mindraft.md`（§10 命令表）。

**主要决策**
- 哈希只覆盖 memory 内容，不纳入 prompt/skill 版本：prompt 调整后用 `--rebuild` 强制重建即可，第一版保持简单。
- `processed_notes` 在 memory 内，新笔记处理完哈希自然变化，无需额外监听笔记文件。
- `ai_notes/` 被手动删改不会触发重建（memory 未变）；ai_notes 是代码生成物，正常流程下不存在这个场景。

**验证结果**
- `pytest` 8 个测试全过（含 3 个新用例）。
- 真实 vault 端到端：第一次 `--analyze` 因旧 config.json 无 `memory_hash` 正常重新生成；紧接着第二次 memory 未变，日志输出「跳过生成」，零 LLM 调用。


---

### 分析产物存放位置调整（ADR-014，2026-08-16）

**背景**
用户提出 notes-vault 应只承载「写笔记 + 看整理后的笔记」，分析结果 JSON 不应出现在用户的笔记仓库里。讨论后结论：`memory.json` 是 per-vault 的用户记忆资产（应随笔记备份/迁移，且不应进入推到 GitHub 的代码仓），留在 vault 但迁入隐藏目录；日志与进程锁是纯运行状态，迁到 mindraft 代码仓。

**完成内容**
1. `scripts/utils.py`：新增 `PROJECT_ROOT`、`VAULT_STATE_DIR = ".mindraft"` 常量与 `get_memory_path()` / `get_log_path()` 路径 helper；`get_process_lock()` 锁文件改到 mindraft 根目录 `.mindraft.lock`（不再接收 vault 参数）；`setup_logging()` 与 `reset_analysis_state()` 改用 helper；新增 `migrate_legacy_analysis_state()` 一次性迁移旧 `{vault}/analysis/memory.json`。
2. `process_notes.py` / `analyze.py`：memory 路径统一走 `get_memory_path()`，不再硬编码 `analysis/memory.json`。
3. `run.py`：`setup_logging()` 后调用迁移函数；锁调用适配新签名。`reset_analysis_state()` 会一并清除旧布局遗留的 `analysis/memory.json`，避免 `--rebuild` 时被迁移"复活"。
4. `config.yml`：`logging.file` 改为 `logs/process_log.jsonl`，语义从「相对 notes_vault_path」改为「相对 mindraft 项目根目录」。
5. `.gitignore`：移除 `analysis/`，新增 `logs/` 与 `.mindraft.lock`。
6. 测试：`tests/test_process_notes.py`、`tests/test_analyze.py` 中 `analysis/` 路径全部改为 `.mindraft/`。

**主要决策**
- 日志和锁搬到 mindraft：用户不关心的纯运行状态不属于笔记仓库。
- memory.json 留在 vault 但用 `.mindraft/` 隐藏目录：Obsidian 文件树默认不显示点开头的目录，用户无感；同时保留「状态随 vault 走」的架构归属。
- 旧日志等遗留文件不自动迁移/删除，`analysis/` 目录空了才移除，否则提示用户手动清理。

**验证结果**
- `pytest` 8 个测试全过。


---

### frontmatter 字段修正 + 设计/实现一致性审计（2026-08-16）

**背景**
用户指出 ai_notes frontmatter 的 `date` 字段表意不明（Obsidian 生态中 `date` 通常指笔记内容日期，而代码填的是 AI 处理日期）。查证发现 `doc/Mindraft.md` 设计文档本来就写的 `processed_at`，是代码实现跑偏。用户要求一并排查其他设计与实现不一致。

**完成内容**
1. `write_ai_note()`：`date: today_iso()` → `processed_at: datetime.now().isoformat(timespec="seconds")`（完整时间戳）；tags 通过自定义 `_FrontmatterDumper` + `_FlowList` 强制 flow 序列化，输出 inline array（`tags: [a, b]`），与文档示例一致，不污染全局 yaml 配置。已有 ai_notes 不迁移。
2. 测试新增断言：`processed_at` 时间戳格式、tags inline 格式。
3. 全量审计 `doc/Mindraft.md` 对照 `scripts/` 实现，按「代码是唯一事实源」修复文档（未实现的标注所属 Phase）：
   - frontmatter 示例：`original` → `source`、补 `title`、`processed_at` 改完整时间戳、`related` 标注 Phase 5。
   - Tag 创建规则：改为「tags 立即写入 frontmatter + 计入 tag_candidates」，count≥3 升级标注 Phase 3；`skills/tagging.yml` 第 9 条规则同步改口径。
   - memory.json 结构示例补齐五域；history_archive snapshot 示例同步五域。
   - questions 字段：文档改为「契约保留但代码不消费，追问由 note_style 的 `<!-- ❓ -->` 内嵌注释实现」。
   - ai_notes 文件名：文档统一为 title slug（重名追加 -2、-3）。
   - §5.2 skill 表：注明当前仅 process_note 经 skill_loader 挂载，其余 operation 为 Phase 3-5 规划。
   - 其余：§5.1 补 deepseek.py、目录树 `study/` → `growth/`、dashboard/data 补 `recent_notes.json`、SET_IF_NEW 补充空值覆写语义、进程锁位置改为 run.py、active_memory token 数统一为 config 阈值（默认 1500）、短笔记批量/URL 抓取/记忆压缩/§5.5 笔记关联均标注所属 Phase。

**主要决策**
- tags 序列化换行风格并非刻意选择，是 PyYAML `yaml.dump()` 默认 block 风格的产物；YAML 语义等价、Obsidian 均识别，按文档统一为 inline 仅为观感一致。
- questions 字段保留在 schema/prompt 中不删除（用户已确认）：追问闭环不作为 MVP 目标，延后到后期补充功能时一并实现（届时由代码消费 questions：渲染进笔记 + dashboard 展示待回答列表）；当前追问由 note_style 的 `<!-- ❓ -->` 内嵌注释承载。已同步到 `doc/Mindraft.md` Phase 5 章节。
- `note_filter.skip_empty` 配置项无代码读取（空文件无条件跳过），属无效开关——用户已确认删除，已从 `config.yml` 与测试中移除。

**验证结果**
- `pytest` 8 个测试全过；`skills/tagging.yml` YAML 加载正常。


---

### Phase 6 方案变更：像素画 → AI 导演的像素小人世界（ADR-015，2026-08-16）

**背景**
原 Phase 6 规划为「像素画形象」（Replicate API 生成个性化像素画 + 基于 seed 重绘）。用户提出替换为「AI 导演的像素小人世界」：Dashboard 中一个不与用户交互的窗口小游戏，AI 根据笔记产出的内容设计世界元素（小人样貌、场景风格、物件摆放、行为剧本）。经可行性评估后确认替换，并因工作量更大拆分为两个 Phase。

**可行性评估结论（针对用户提供的参考方案）**
- 整体架构（AI 导演 → 场景剧本 JSON → 渲染引擎）与 ADR-007 数据/渲染分离同构，`avatar_data.json` 预埋的 `room_objects` / `scene` / `thought_bubble` 字段正好是场景输入；方案可行。
- 参考方案需修正三点才符合项目约束：① LLM 调用不能在前端 `fetch`（违反 ADR-005/ADR-012），改由 `analyze.py` 生成场景 JSON 供前端读取；② 场景不能每次整体重建（违反 ADR-004），改为场景状态持久化 + LLM 只输出增量变更；③ 素材需 manifest 编目 + LLM 输出引用 id 存在性校验（jsonschema 无法覆盖引用完整性）。

**决策结论**

| 决策项 | 结论 |
|---|---|
| 方案替换 | Phase 6 像素画（Replicate API）整体作废，替换为像素小人世界 |
| Phase 拆分 | Phase 6 = 渲染基建（素材编目 + Kaplay.js + 剧本执行器，硬编码场景，无 AI）；Phase 7 = AI 导演与场景进化（LLM 生成 + Genesis/Evolution + 状态持久化） |
| 渲染引擎 | Kaplay.js，vendor 到 `dashboard/vendor/`（不走 CDN，保证 `--dashboard` 离线可用） |
| 素材 | 用户自行解决版权问题；素材包不入库（`.gitignore`），以 `assets_manifest.json` 编目（角色/家具/地板 + 动作列表） |
| 渲染器命名 | `pixel_world`；`pixel_art` / `animated_sprite` / `game` 渲染器规划作废 |
| 场景状态 | `{notes_vault}/.mindraft/scene_state.json`（`safe_write_json` 原子写入）→ 同步 `dashboard/data/scene.json` |
| 进化机制 | 复用 Phase 4 `assess_change_magnitude()`：micro 只更新动作剧本/气泡，macro 追加/移动物件，transformation 才换地板墙壁风格 |
| 用户交互 | 无交互，纯观赏窗口；可交互元素列入 Future |

**文档同步**
- `doc/Mindraft.md`：§3 技术选型表、§4 config 渲染器取值、§5.6 渲染器列表/切换成本/三级变化机制（denoising 重绘语义改为场景增量变更语义）/字段渲染器使用表、§6 画像区域说明、目录结构（renderers/vendor/assets/scene.json）、§8 数据流、§9 Phase 6/7 与 Future。
- `doc/mindraft-log.md`：ADR-015、阶段状态表、命名约定、关键文件路径。
- `AGENTS.md`、`doc/Mindraft-Vibe-Coding-Guide.md` 同步。

**备注**
- `avatar_data.json` 示例中的 `base_image_seed` 字段已随像素画方案一并移除（Phase 4 尚未实现，契约未冻结）。


---

### 笔记按类别拆分：一篇原笔记 → 多篇 ai_note（ADR-017，2026-08-31）

**背景**
原实现为原笔记与 ai_note 一一对应。用户指出一篇笔记常同时涉及多个类别（健身/工作/兴趣），回顾时关注的是内容本身而非归属，一一对应无必要；拆分为多篇小笔记更适合按目录检索。经 grilling 确认拆分策略后实施（分支 `feature/split-notes-by-category`）。

**Grilling 决策结论**

| 决策项 | 结论 |
|---|---|
| 分类固定度 | 固定 domain（五域，不变）+ config.yml 推荐 subcategory 词表（软约束，词表外允许新增 + warning） |
| 跨类别段落 | 归属单一 + 必要上下文一两句话带入（允许少量冗余） |
| 拆分粒度 | 构成独立主题即可单独成篇（哪怕 2-30 字）；约 20 字以下、不构成独立主题的碎片并入最相关片段 |
| memory_updates | 整篇原笔记一组，与拆分无关（记忆本就跨域） |
| LLM 调用 | 一次调用返回 notes 数组（≤5 篇），不增加调用次数 |
| 存量 ai_notes | 不迁移，`--rebuild` 重建 |

**完成内容**
1. `config.yml`：新增 `subcategory_vocabulary` 五域推荐词表。
2. `scripts/schemas.py`：`PROCESS_NOTE_SCHEMA` 改为 `{notes: [1~5 篇小笔记], questions, memory_updates}` 顶层结构；单篇结构抽为 `NOTE_FRAGMENT_SCHEMA`；`questions` 提升到顶层（属于整篇原笔记）；删除已无意义的 `BATCH_PROCESS_SCHEMA`。
3. `scripts/prompts.py`：重写 `NOTE_PROCESSOR_ROLE`——任务改为按类别拆分 1~5 篇；新增拆分规则与分类词表段落（词表以 `{subcategory_vocabulary}` 占位符注入）；输出格式说明更新为 notes 数组。
4. `scripts/skill_loader.py`：`build_system_prompt()` 追加词表占位符注入（`config.subcategory_vocabulary` 渲染为逐域列表；未配置时降级为「自行归纳」文本）；skill 拼装逻辑不变。
5. `scripts/process_notes.py`：`write_ai_note()` → `write_ai_notes()` 逐篇写入（slug 冲突计数、frontmatter 平移 + 新增 `part: N/M`）；`_call_with_retry()` 校验新 schema、为每个 fragment join category、词表外 subcategory 记录 warning；tags 聚合全部小笔记计入候选；日志格式改为 `name → N 篇: [categories]`。
6. `skills/note_style.yml`：核心任务改为拆分场景（每篇独立成篇、自足可读），URL 摘要等规则作用于每个片段。
7. `scripts/analyze.py`：`_build_recent_notes()` 的 source→ai_note 映射改为 1:N 列表（原 1:1 假设会丢条目），按 part 排序，「最近 10 篇」语义变为最近 10 篇小笔记；`_build_stats()` 注释同步（category_counts 统计小笔记文件数）。
8. 测试：`test_process_notes.py` FakeLLM 改为新 schema；新增拆分多篇写入（目录/part/source/memory_updates/tags）、词表外 subcategory 接受 + warning 两个用例；`test_analyze.py` 新增同一 source 多篇 ai_note 不丢条目用例。

**验证结果**
- `pytest` 11 个测试全过。


---

### memory_updates prompt 加固 + AGENTS.md git 确认规则（2026-08-31）

**背景**
拆分版全量 `--rebuild`（21 篇）后出现 4 条无效 memory_update warning：① LLM 自创路径（`life.interesting_topics`）；② 对字符串字段用 `APPEND_TO`（`recent_mood_trend`、`current_focus`）。经查 8-19 旧运行即有同类 warning，非本次拆分改动引入；但拆分后输出变长，memory_updates 作为附带任务质量可能被挤压。此类「路径非法但格式合法」的错误不触发重试，条目被静默忽略（记忆信号丢失）。用户决定只做 prompt 加固，不做代码兜底（APPEND_TO 打字符串路径自动降级为 SET_IF_NEW 的方案已提出并被否）。

**完成内容**
1. `prompts.py` `NOTE_PROCESSOR_ROLE` memory_updates 规则收紧：明确 `APPEND_TO` 只能用于标注为（字符串列表）的路径；（字符串）路径只能用 `SET_IF_NEW`；禁止自创路径。
2. `AGENTS.md` 硬约束新增：**Git 重要操作（commit / push / 创建删除分支 / reset / rebase 等）必须经人工确认后执行**，较早的授权不延伸至后续操作。

**验证结果**
- `pytest` 11 个测试全过（prompt 变更不影响测试，仅确认无回归）。


### 2026-09-07 Phase 3 实现

- 新增 `scripts/memory.py`：每篇 checkpoint 后检测热层阈值；启动处理前也检查，确保上次失败在无新笔记时仍可重试。较早原文浓缩一次，浓缩区超子预算时最多再治理一次；每次调用 schema 校验、失败重试一次。超过目标接受并 warning，不循环。
- 兼容旧记忆布局：五域字段继续承载原文，`active_memory._condensed` 保存五域浓缩字符串；`original_order` 记录原文观察的追加顺序，不进入 LLM 上下文。旧数据无时间戳，首次以已有字段/列表顺序初始化，之后跟踪新增观察。单条最新观察超过原文预算时整条保留，避免截断。
- 压缩成功后一次 `safe_write_json()` 同时追加完整旧热层快照并替换新热层；LLM 或写入失败不改变磁盘/内存状态。历史信号通过完整快照保留。
- ADR-016：周快照仅复制数据，独立于摘要 hash；处理新笔记前和 analyze 入口均检查，避免 `last_updated` 被新笔记覆盖导致漏掉跨周。`meta.weekly_checkpoint` 防重复，ISO 年/周共同判断，跨多个未运行周只记录一份实际快照，不伪造缺席周数据。weekly 的 `iso_week` 标记上次检查所属周，`archived_at` 为实际归档时间。
- 摘要与 MBTI 风格性格侧写共用一次调用，通过 skill_loader 挂载新增的 `summary_style.yml` / `analysis_style.yml`；压缩挂载 `memory_compression.yml`。输出拆为 summaries/profile；hash 仅覆盖 active_memory。归档、标签、统计更新不触发 LLM；缺契约文件、损坏 JSON 或 fallback 会触发重试。
- Road Map 从 history_archive 单数据源按实际归档时间排序，保留同周 weekly/compression 节点，用快照观察模板生成描述，无额外 LLM。历史只存累计笔记数，界面准确标为“截至此时累计”，不冒充当周篇数。兼容缺少 iso_week/trigger 的历史条目。
- Tag 每篇原笔记去重计数（拆分片段不重复累加），count ≥ 3 升级 active；Dashboard 显示活跃/候选差异，不注入笔记 prompt。
- Dashboard 新增性格侧写和横向时间轴，包含无数据/缺文件降级；生成文本通过 textContent 输出。字数图、活跃日历按既有决策继续延后。
- dry-run 在内存中执行笔记更新、压缩、周归档，再将同一份模拟记忆交给 analyze；不写业务状态，不迁移旧 vault 状态。

验证：`.venv/bin/python -m pytest tests/ --ignore=tests/test_llm_real.py` 通过 24 项；覆盖压缩原子性、失败重试/回滚、近期原文、token 目标、跨年周去重、标签升级、缓存与缺文件补生成、端到端 dry-run。Python 编译、JS 语法和 diff whitespace 检查通过；Node DOM smoke 验证了性格侧写、时间轴、活跃标签与生成文本按纯文本渲染（未进行浏览器截图验收）。

真实验证限制：已执行 `run.py --dry-run`，LLM 返回 401（环境没有有效 DeepSeek API key）；全量 `pytest tests/` 同样在原有 `test_llm_real.py` 收集阶段被 401 阻断。真实压缩质量及用户 vault 人工验收尚未完成，未宣告进入 Phase 4。未执行 commit/push/分支操作。


### 2026-09-12 Phase 1–3 复核与重构

用户确认 API key 已正确配置、人工测试通过，因此将 Phase 3 标为已验收；9 月 7 日日志保留为当时环境记录，不再作为当前阶段阻塞条件。

修复与简化：
- 把初始状态、固定字段与严格加载集中到 `memory_state.py`；保留 `process_notes.create_initial_memory` 导入兼容性。笔记/摘要/压缩统一使用 `llm_calls.validated_call_with_retry`，避免多套重试语义。
- 修复可捕获 checkpoint 失败污染后续状态，以及拆分笔记部分写入后遗留文件的问题；新增故障注入回归。
- Schema 和应用层共同拒绝非法路径/类型，防止嵌套 SET_IF_NEW 意外替换已有字符串；保守去重保留矛盾观察（ADR-018）。
- 修复锁获取晚于 rebuild/迁移；关闭日志旧 handler，JSONL 日志通过 json.dumps 转义引号、换行及异常堆栈。
- Dashboard 摘要/性格侧写输入仅含 active_memory，标签只用于展示；两份 LLM 产物各带 memory_hash，检测部分发布或损坏缓存后重新生成；保留 active_memory 不变就复用 LLM 输出的决策。
- 最近笔记处理时间优先取 frontmatter，避免文件复制改变显示时间。本地服务仅绑定 loopback，增加 ai_notes 的受限路由，使最近笔记链接可用，并阻止目录穿越及指向根目录外的软链接。
- 测试脚本改为 pytest 实际收集的函数；mock 测试不读取用户 provider 配置，真实测试只在当前进程可见 key 时运行，不再在收集阶段发网络请求。
- 清理 AGENTS、产品方案、tagging skill、renderer 配置注释的陈旧描述：summary_style 已完成、MBTI 共用摘要调用、两区结构、统一归档、软 token 目标、累计笔记数、批处理仍延后。历史 grilling 记录保持原样，由日期及 ADR-016/018 指明新决策。

验证：`.venv/bin/python -m pytest tests/` 为 **45 passed, 2 skipped**；跳过的是本进程不可见 API key 的真实接口测试。新增本地 HTTP 实测确认 Dashboard 与生成笔记可读取，raw_notes、目录列表及路径穿越返回 404。Python 编译、JS 语法与 `git diff --check` 通过。已执行 `.venv/bin/python run.py --dry-run`，无业务状态写入；该 shell 未加载有效 key，真实摘要请求走 401 fallback，此结果不撤销用户已报告的人工验收。

未修改原始笔记或执行 Git 提交/推送/分支操作。


### 2026-09-12 README 使用指南补全

- 补全首次安装、虚拟环境创建与 `source .venv/bin/activate`、provider/vault 配置、日常运行、全部 CLI 模式和重建语义。
- 明确 `.env` 不自动加载，提供当前 shell 导出方式；同步 `.env.example` 注释，并标明 Replicate 属旧方案遗留。
- 分开说明离线回归、全量测试、真实 API 测试和单用例测试；列出 pytest 单独安装、真实测试 skip/失败条件以及 dry-run 的真实调用语义。
- 增加数据路径、处理限制、常见问题和设计文档导航。本次仅修改文档与示例注释。
- 验证：实际激活虚拟环境后执行 `python run.py --help` 与离线回归，45 项通过；README 本地链接、代码围栏和 diff whitespace 检查通过。


### 2026-09-12 像素世界 MVP 计划重排

- 按用户新范围取消 Text Card 和 Work/Home 双画像的 MVP 实现，既有 profile.json 性格侧写继续保留。
- 产品方案 §5.6 改写为单场景状态契约、白名单导演输出、资源/路径校验、缓存与失败恢复；§9 改为 Phase 4A→4B→4C。删除对未实现 avatar_data/assess_change_magnitude 的依赖，避免“删掉前置阶段但仍引用其产物”。
- 增加数值上限、输入变化与失败语义、素材最小集合、fresh checkout 离线验收、浏览器循环测试和真实记忆人工验收。完整 MVP 以 4C 通过为准，不将静态示例当作 AI 世界完成。
- 同步 AGENTS、README、协作指南和架构图；删除 config.yml 中未被代码消费的 avatar.renderer/work_scene/home_scene 旧预留项，新 pixel_world 配置在 4A 实现时才接入。
- 核对现有源码：尚无渲染器、scene_state、avatar_data 或变化量级函数；现有 BaseLLM、重试/校验、原子写入与 HTTP 服务可复用。查阅 KAPLAY 官方 API 确认 sprite/图集加载能力；引擎版本和素材仍需 4A 原型验证，未声称已完成渲染验证。
- 本次仅调整计划文档和无效配置预留，不开始像素世界实现，不修改原始笔记，不执行 Git 状态变更操作。
- 验证：45 项离线回归通过；Markdown 代码围栏、新阶段标题/锚点与 diff whitespace 检查通过。素材与引擎的浏览器实测列为 4A 门槛，本轮未实现或运行像素世界原型。


### 2026-11-30 Phase 4A.1 离线房间原型

- 定义 v1 Scene 与素材清单的 JSON Schema，加入 16×12 示例房间、单角色、四个预设槽位和两件道具。四张原创 PNG 随仓库分发，使用 CC0 1.0。
- 基于固定顺序 BFS 编译剧本，检查素材版本、格子、槽位、站点可达性、交互和运行时长。示例循环约 13 秒，经书桌、茶桌、气泡后回到起点。
- 增加独立 `/world-preview.html`，仅读取仓库里的示例和素材。当前预览用 Canvas 2D。KAPLAY 固定版本的下载受执行环境网络限制，尚待接入和验证。Dashboard 集成与暂停控制留待 4A.2。
- 验证：Node 10 项通过，Python 契约测试 11 项通过。全量 Python 回归 55 项通过、2 项真实 API 测试跳过；1 项 HTTP 测试因 sandbox 禁止监听 localhost 失败，在 `main` 上可复现。独立空 vault 的 `--dry-run` 在连接失败后走摘要 fallback，未写分析业务文件。已提供 Chromium smoke 和前后截图脚本，浏览器实测待可启动服务的环境。


### 2026-12-01 Phase 4A.1 接入固定 KAPLAY 依赖

- 使用官方 npm 发布的 KAPLAY 3001.0.19 浏览器 ESM 构建，随仓库保存上游许可原文、下载出处和 SHA-256。预览通过同源动态导入加载引擎，由 KAPLAY 绘制背景、道具和角色；消息气泡沿用页面文字。依赖或图片加载失败时回到静态房间。
- 用户在原 checkout 从 `main` 建立并切换到 `feature/phase-4a-offline-world`，迁入前一轮实现，后续依赖接入直接在该分支工作区进行。
- 验证：Node 场景检查 10 项通过；Python 回归 55 项通过、2 项真实 API 测试跳过、1 项 localhost 测试因本会话不允许绑定端口而排除。确认引擎 ESM 可导入。浏览器 smoke 可自动启动合成数据服务，800px/1200px 的截图与浏览器运行结果待本地执行。


### 2026-12-01 Phase 4A.1 浏览器验证

- 使用 Playwright 驱动 Chrome，在 800px 和 1200px 视口验证独立预览。两个尺寸都显示角色和气泡、完成重复播放，并在角色图片缺失时显示静态房间。测试仅使用同源资源和合成数据。
- 保存 [800px](screenshots/phase-4a1/world-preview-800.png) 与 [1200px](screenshots/phase-4a1/world-preview-1200.png) 截图供审查。Dashboard 集成与暂停/恢复保留在 4A.2。
- 本轮 10 项 Node 场景测试和 58 项 Python 回归全部通过（含 localhost 和真实 API 测试）。隔离空 vault 的 `run.py --dry-run` 完成，未生成分析产物。

### 2026-12-01 Phase 4A.2 Dashboard 离线示例

- `run.py --dashboard` 通过只读 `/runtime-config.json` 提供标题、世界开关、渲染器和固定 fixture 路径。前端独立加载离线示例与原分析卡片。关闭世界或运行配置不可用时，页面仍可显示原有分析卡片且不请求场景素材。
- 提供手动暂停/恢复、隐藏标签页暂停和减少动态效果模式；引擎、素材或剧本不可用时降级为静态房间。在 800px、1200px 验证两种页面入口，并保存 [Dashboard 截图](screenshots/phase-4a2/)。
- 58 项 Python 回归、10 项 Node 场景测试、20 次更新和 3 次重复挂载通过。隔离空 vault 的 `--dry-run` 未生成分析产物；无 API key 与分析数据时，`--dashboard` 只用本地资源播放示例。
- Chrome 连续播放 10 分钟，期间持续完成循环、始终只有一个画布且无页面异常。标签页隐藏通过模拟浏览器可见性事件验证。

### 2026-12-05 Dashboard Field Journal 视觉整理

- 将离线工作室、每日一句和性格侧写合为「今日手记」的首屏。以五域条目和记忆档案组织下方内容，保留成长时间轴、最近笔记与活跃/候选标签。加入页内导航与系统浅色、深色样式，窄屏按阅读顺序堆叠。
- 继续使用现有 Dashboard 数据、场景与播放控制。无分析数据、关闭世界或素材加载失败时仍可使用相应内容。设计变更在 4A.2 集成 PR 之后独立审查。
- 验证：58 项 Python 回归和 10 项 Node 场景检查通过。Chrome 覆盖 800px/1200px 渲染及降级、320px/390px 布局、浅色/深色与键盘导航。隔离空 vault 的 `run.py --dry-run` 未生成分析产物。保存 [审查截图](screenshots/field-journal/)。

### 2026-12-06 Field Journal 宽幅工作室

- 加宽像素工作室，将完整的「每日一句」移到房间正下方，性格侧写放在记忆档案上方。长篇洞察按段落自然换行，房间高度由画幅决定。沿用当前配色、数据契约和离线播放行为。
- 使用现有 vault 生成数据验证：1200px 下房间画布宽 672px，117 字的洞察由 11 行减为 5 行。检查浅色、深色和 390px 窄屏，并通过浏览器降级回归。

### 2026-12-06 Field Journal 内容展示调整

- 取消「每日一句」正文的额外宽度上限，正文可用满卡片内宽。记忆档案只展示活跃标签，其余候选继续按原规则统计；没有活跃标签时隐藏该区块。
- 最近笔记仅在展示时将英文文件名式标题转换为可读形式，例如 `productive-friday` 显示为 Productive Friday。使用现有 vault 数据验证：1200px 下正文宽 1022px，117 字占 4 行；160 条标签记录只显示其中 10 个活跃标签，10 条最近笔记均使用可读标题。
- Chrome 的 800px/1200px 回归、58 项 Python 测试、10 项 Node 场景测试和隔离 `--dry-run` 通过；更新使用合成数据的审查截图。

### 2026-12-06 Phase 4B 记忆驱动的场景行为

- 默认运行和 `--analyze` 在现有分析之后独立调用场景导演。导演使用五域近期记忆、浓缩观察、精简站点与交互目录，以及上一版行为。Python 使用共享场景 Schema 和 BFS 校验动作、交互站点及含回程的循环时长。调用或校验失败时共尝试两次。
- `.mindraft/scene_state.json` v1 保存 `schema_version`、`revision`、成功输入的 `input_hash`、UTC `generated_at`、`activity`、`emote`、渲染用 `scene` 和追加式 `evolution_log`。演化记录保存修订号、该次输入哈希、时间和变更字段。活动和表情元数据留在权威状态中，浏览器读取 `scene` 投影。
- 相同输入跳过导演。记忆变化后若导演保留了原行为，仅更新成功输入哈希。导演两次尝试均失败时保留旧状态。有效状态可修复缺失、损坏或过期的导出，损坏状态与不兼容素材会记录错误并保留文件。`--rebuild` 一并清理场景状态和导出。
- Dashboard 优先播放「记忆驱动」场景，无法加载时尝试「离线示例」，再降级为静态房间。`--dashboard` 只读已有场景文件和本地素材，`--dry-run` 校验模拟记忆生成的场景并跳过业务文件写入。
- 使用合成笔记和隔离 vault 验证真实 DeepSeek `--dry-run` 与 `--analyze`。干跑没有生成业务文件，完整分析生成了可在 Chrome 播放和暂停的八步剧本。删除导出后，重复分析从状态恢复场景，摘要和场景导演的调用次数均为零。
- 80 项 Python 回归、10 项 Node 场景检查及 Chrome 的 800px/1200px 回归通过。浏览器回归覆盖记忆场景、版本不兼容时回退、暂停恢复、素材降级和重复挂载。
- 浏览器审查发现较长的生成气泡可能越出靠边的房间位置。渲染时将气泡限制在舞台内，并在 1200px 和 390px 下检查长气泡完整显示。
- 阶段使用独立分支 `codex/phase-4b-memory-scene`，以 Field Journal 分支为 PR 基线。合成测试 vault 的审查截图展示 [桌面记忆场景](screenshots/phase-4b/memory-scene-desktop.png)、[移动端暂停](screenshots/phase-4b/memory-scene-mobile-paused.png) 和 [离线示例回退](screenshots/phase-4b/offline-fallback.png)。根目录 `AGENTS.md` 记录每阶段分支、PR 和截图交付要求。

### 2026-12-07 Phase 4B 真实 vault 验证

- 使用 `~/Developer/notes-vault` 的隔离副本验证 PR #7（`442b035`）。副本含 21 篇已处理的原始 Markdown、73 篇 AI 笔记及现有记忆。本次覆盖从真实记忆生成场景的流程，测试时没有待处理的新笔记。
- 使用已配置的 DeepSeek 执行 `python run.py --dry-run` 和 `python run.py --analyze`，均通过校验。干跑未写入业务文件，分析生成 6 步场景、首个状态修订与演化条目，角色和房间保持原样。重复分析命中缓存，移走副本中的场景导出后可以逐字节恢复，两次均未调用 API。原 vault 和本地 Dashboard 数据的文件校验和无变化。
- `python -m pytest tests/` 的 80 项测试及 `node --test tests/world/scene.test.mjs` 的 10 项检查通过。Chromium 验证真实记忆场景的显示、气泡在舞台内、暂停和恢复，以及场景版本不兼容和素材缺失时的降级。脱敏截图展示 [1200px 桌面播放](screenshots/phase-4b/real-vault-desktop.png)、[390px 移动端暂停](screenshots/phase-4b/real-vault-mobile-paused.png)、[离线示例回退](screenshots/phase-4b/real-vault-offline-fallback.png) 和 [静态房间回退](screenshots/phase-4b/real-vault-static-fallback.png)。
- 为改用等长脱敏，从隔离副本重新运行 `python run.py --analyze`。首轮导演输出未通过 Schema 校验，再运行一次后得到合法的 7 步场景，用于重拍桌面与移动端截图。Chromium 验证说明和气泡均逐字遮盖，字符数、空白、换行及原有布局保留。

### 2026-12-07 可重复使用的合成测试 vault

- 真实 vault 验证保留。以其日期文件名、中英混合及以条目为主的写法为参考，在 `tests/fixtures/vaults/` 新增五组原创合成数据，覆盖空状态、日常混合输入、捕获边界、增量处理及已有归档的重度记忆。真实笔记内容未写入数据集。
- 场景说明列出可检查的结果和隔离运行步骤。`AGENTS.md` 要求每个 PR 根据改动选择相关合成场景，并把场景、结果和截图写入 PR 正文。
- 使用固定模型响应运行五组数据，检查筛选边界、分类拆分、标签晋升、场景缓存与导出修复、跨周及压缩归档。Chromium 验证空 Dashboard、日常数据场景和已有档案。`everyday-mixed` 使用已配置的 DeepSeek 完成 `--dry-run`，四篇均处理成功且场景通过校验，无业务文件写入。80 项 Python 测试和 10 项 Node 检查通过。

### 2026-12-07 长期 vault 的规模验证

- 新增 `python -m tests.fixtures.vaults.scale_check --notes N`。按需在临时目录生成已处理原笔记、每篇 1–5 个分类片段及多周归档。使用固定模型响应走 `--analyze`，验证十篇增量中一次持续失败、后续恢复、原归档保留、近期十条、场景导出恢复和缓存命中时的零模型调用。
- 1,000 篇原笔记（3,000 片段、190 条既有归档）和 5,000 篇原笔记（15,000 片段、953 条既有归档）均通过。当前机器上，完整的无变化重跑分别为约 1.2 秒和 6.2 秒，均无外部 LLM 用时。Chromium 在大规模数据下显示近期十条与 954 条时间轴记录，近期笔记链接可打开。
- 对 5,000 篇场景单独分析 Dashboard 生成过程，耗时主要集中在近期笔记生成。当前逻辑扫描并解析已有 AI 笔记后再截取十条。该规模检查覆盖长期使用后的增量负载，首次全量导入和真实 API 总耗时仍需分别验证。

### 2026-12-07 Dashboard 近期笔记索引

- 在 vault 的 `.mindraft/ai_note_index.json` 缓存 AI 笔记的 frontmatter。首次分析建立索引，后续只读取新增或发生变化的笔记，删除的文件自动移出索引。近期列表仍按原笔记处理顺序和拆分序号取十条。索引以原子写入保存，缺失、损坏或写入失败时仍可从 AI 笔记生成近期列表。`--dry-run` 不写索引，`--rebuild` 一并清理索引。
- 相同规模检查下，1,000 篇原笔记的无变化重跑从 1.18 秒降至 0.09 秒，5,000 篇原笔记（15,000 篇 AI 笔记）从 6.22 秒降至 0.38 秒。5,000 篇场景首次建立索引为 3.43 秒。用固定模型响应验证增量、失败恢复及缓存命中，时间包含本地流程、不含模型网络延迟。
- 在真实 vault 的隔离副本运行 `--dry-run` 和两次 `--analyze`。首次分析读取 73 篇 AI 笔记，重跑时读取零篇并恢复缺失的近期笔记导出，十条结果与优化前完全一致。原 vault 和本地 Dashboard 文件内容未变。82 项 Python 测试和 10 项 Node 检查通过。
- PR 复测确认 Chromium 中十条近期笔记的链接均可打开，见[真实 vault 脱敏截图](screenshots/dashboard-recent-notes/real-vault-recent-notes.png)。在同一机器用相同数据直接对比 `main` 与索引分支，无变化重跑在 1,000 篇时为 1.22 秒和 0.09 秒，在 5,000 篇时为 6.38 秒和 0.37 秒，见[规模测试截图](screenshots/dashboard-recent-notes/scale-check.png)。

### 2026-12-07 Phase 4C 有限增量进化

- 导演响应增加可选的 `add_prop`。输入目录列出现有物件与可用空槽，筛选素材类型、宽度、文件和放置后的站点连通性。后端为新增物件分配 `prop-<slot_id>`，按增加后的障碍重算路径，并校验同一剧本中的新物件交互。满槽仍可更新行为。
- 场景、成功输入哈希和演化记录一次原子保存。读取时从基础物件和追加记录核对库存，兼容 4B 状态。书架和绿植架是向现有素材清单增加的两个条目，沿用清单兼容版本。首次分析使用新版导演规则刷新场景缓存。
- 在含 21 篇原笔记的真实 vault 隔离副本中，使用 DeepSeek `deepseek-v4-flash` 生成 4B 基线，再对三篇针对性合成笔记运行 4C。执行一次 `python run.py --dry-run` 和三次 `python run.py --analyze`，各阶段均无重试。持续阅读样本增加书架并启用 `read` 交互。一次性的茶歇样本只改变剧本和文字，场景仍围绕阅读。持续茶歇样本切换到休息并使用原茶桌的 `sip`，书架和其他物件原样保留。角色、房间和既有物件 ID 保持稳定。
- 对真实副本复跑分析，移走导出后再次运行。两次模型调用均为零，从权威状态重导出的文件逐字节一致。原 vault 的原笔记、AI 笔记及状态文件和本地 Dashboard 数据校验和均保持一致。
- `python -m pytest tests/` 通过 94 项，包含 92 项离线回归和 2 项真实 API 检查。另通过 10 项 Node 场景检查。用固定模型响应运行 `incremental`，覆盖两篇初始笔记、两篇增量笔记、一次物件新增及零调用重导出。`python -m tests.fixtures.vaults.scale_check --notes 1000` 验证批量增量、失败恢复和无变化时的零模型调用。
- Chrome 场景 smoke 验证 800px/1200px、两件新增物件及 20 次连续更新。真实副本的逐字脱敏截图展示 [4B 初始房间](screenshots/phase-4c/before-bookshelf-desktop.png)、[新增书架后的桌面场景](screenshots/phase-4c/bookshelf-added-desktop.png)、[仅更新行为的移动端茶歇](screenshots/phase-4c/behavior-update-mobile.png) 和 [新素材加载失败时的离线示例](screenshots/phase-4c/missing-sprite-fallback.png)。


### 2026-12-07 Dashboard 分类笔记浏览

- 「分类笔记」支持领域、子类过滤，优先按原笔记文件名中的有效日期倒序排列。无日期时保留处理顺序。展示标题、摘要和按需读取的 Markdown 正文，可打开完整生成笔记。列表分批显示，覆盖无笔记、无匹配和正文无法读取的状态。
- 分类与近期笔记复用元数据索引。索引版本增加子类和摘要，正常分析时按文件签名更新。只读的 `/note-catalog.json` 在索引不可用时读取现有 frontmatter。原笔记、记忆、生成 Markdown 和索引均无浏览写入。
- 使用 21 篇原笔记对应的 74 篇生成笔记，在隔离副本上通过 `scripts.serve.make_handler` 启动本地服务并用 Chrome 验证。常用子类跨日期返回 2 篇，核对同一跨域来源的 3 个片段、正文完整性和完整笔记链接。原 vault 与隔离副本的文件校验和保持一致。见[桌面真实数据逐字脱敏截图](screenshots/dashboard-category-browser/real-vault-category-desktop.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 92 项，`node --test tests/world/scene.test.mjs` 通过 10 项。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-category-browser-smoke` 覆盖移动端过滤、键盘展开、缺失正文、空列表与原有 Dashboard 回归。见[窄屏深色合成样本](screenshots/dashboard-category-browser/synthetic-mobile.png)和[正文缺失降级](screenshots/dashboard-category-browser/missing-note.png)。
- `.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000` 和 `--notes 5000` 验证增量、重试、恢复和无变化时的零模型调用。用相同 fixtures 读取分类目录，1,000 篇原笔记对应 3,000 个片段，冷读 0.66 秒，命中索引 0.06 秒；5,000 篇对应 15,000 个片段，冷读 3.32 秒，命中索引 0.37 秒。命中时无需重新读取 Markdown。上述耗时为本机测试。

### 2026-12-11 单文件笔记试用

- `ai_note_layout: single_file` 为首次处理的笔记在 `ai_notes/by-source/` 原子写入一份同名 Markdown。文件头记录各段落的标题、分类、摘要、标签和 ID。ID 取自原笔记路径和片段顺序，生成文件在 `ai_notes/` 内移动、改名和段落标题变化后，Dashboard 链接仍能解析。后续如需重跑已有日记，需要另外验证片段增删、重排时的身份匹配。
- 两种布局共用元数据索引和分类视图。「分类笔记」展开时只读取所选段落，「最近笔记」也可定位到同一段落。分类统计以片段为单位。索引升级后，分析时原子更新；只启动 Dashboard 时仍为只读。
- 在真实 vault 隔离副本中，将一篇跨域笔记与一篇日常笔记作为待处理输入，运行 `process_new_notes(config)`，并用 `build_recent_notes`、`build_note_catalog` 和 `scripts.serve.make_handler` 检查产物。DeepSeek `deepseek-v4-flash` 共 3 次笔记请求，其中 1 次重试。两篇生成 2 份文件和 6 个片段，混合目录另有 68 份拆分文件。Chrome 核对展开的正文与磁盘段落一致，旧拆分文件仍可浏览，同一链接可在生成文件移位及片段改名后打开对应段落。无变化时复跑零模型调用，真实 vault 的原笔记、生成文件和状态校验和保持一致。见[真实数据分类展开](screenshots/single-file-note-trial/real-vault-category-section.png)和[移动后定位段落](screenshots/single-file-note-trial/real-vault-stable-link.png)。
- 使用固定响应检查处理记录。跳过的草稿补齐，以及成功处理的日记续写后，复跑均跳过同名输入，生成文件、记忆和标签计数沿用已有记录。在单文件写入后注入记忆 checkpoint 失败，核对未完成产物清理以及单次记忆和标签提交。
- `.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000 --single-file` 与 `--notes 5000 --single-file` 均通过，覆盖混合存量、增量、模型失败重试、下次恢复、统计和近期段落链接。无变化复跑分别约 0.08 秒和 0.31 秒，模型调用均为零。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 95 项，`node --test tests/world/scene.test.mjs` 通过 10 项。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-single-file-browser-smoke-final` 验证两种布局的移动端浏览、段落定位、代码内容的纯文本显示和段落文件缺失时的降级。见[移动端混合布局](screenshots/single-file-note-trial/single-file-mixed-mobile.png)和[段落缺失降级](screenshots/single-file-note-trial/single-file-missing-section.png)。

### 2026-12-11 分类笔记独立页面与界面圆角

- 顶部「分类笔记」导航打开 `/notes.html`，原 `/#note-browser` 书签会转到新页面。分类目录在进入新页面时加载，领域与子类筛选、正文展开和段落链接沿用现有流程。
- 概览的工作室、每日一句和空状态，以及分类卡片、筛选控件和段落阅读页采用圆角。分类展开控件用圆端加减号表示状态。概览与分类笔记跟随系统浅色或深色外观。
- 使用 `scripts.serve.make_handler` 以只读方式浏览真实 vault 的 74 条分类产物。Chrome 在 1200px 中验证概览入口、旧书签、领域和子类筛选、正文与磁盘 Markdown 一致、打开生成文件，以及浏览器外观改变时即时切换主题。真实 vault 读前读后校验和一致，未调用模型。见[浅色真实数据](screenshots/standalone-category-page/real-vault-notes-desktop-light.png)和[深色真实数据](screenshots/standalone-category-page/real-vault-notes-desktop-dark.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 95 项，`node --test tests/world/scene.test.mjs` 通过 10 项。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-standalone-notes-smoke` 验证 800px 和 1200px 概览、390px 分类页、空目录、旧书签和丢失正文。见[概览圆角](screenshots/standalone-category-page/dashboard-world-1200.png)、[移动端键盘展开](screenshots/standalone-category-page/category-browser-synthetic-mobile.png)和[段落缺失](screenshots/standalone-category-page/single-file-missing-section.png)。

### 2026-12-11 顶部主题按钮

- 概览、分类笔记和段落阅读页顶部提供浅色与深色切换。首次访问使用系统外观，手动选择保存在当前浏览器的同一站点下，刷新和打开其他 Dashboard 页面时继续使用。同一站点的已开标签页也会同步切换。
- 对真实 vault 的 74 条产物仅运行展示流程，核验浅色和深色切换、返回概览后保留主题，以及分类筛选和正文读取。未调用模型，原 vault 校验和一致。[深色和切换按钮](screenshots/standalone-category-page/real-vault-notes-desktop-dark.png) · [切换后浅色](screenshots/standalone-category-page/real-vault-notes-desktop-light.png)
- `.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-theme-switch-smoke` 通过，覆盖键盘切换、标签页同步、刷新保留和手动主题优先于系统外观。离线 Python 与 Node 测试分别通过 95 项和 10 项。[移动端顶部按钮](screenshots/standalone-category-page/dashboard-theme-toggle-mobile.png)
- 修正重启 Dashboard 后 Chrome 仍复用旧界面资源的问题。本地服务要求浏览器重新验证 HTML、CSS 和 JavaScript，启动时打开带新参数的地址。本轮样式和脚本使用新资源地址绕过已有缓存。用 `run.py --dashboard` 重启后，Chrome 已请求新版入口、样式和主题脚本；另从 `http://localhost:8765/` 验证主题按钮和分类笔记导航。离线 Python 测试 95 项与 Chrome 冒烟测试通过。

### 2026-12-11 简化顶部导航与操作按钮

- 顶部导航只包含「概览」和「分类笔记」。五域观察与记忆档案在概览内展示，页眉日期移除。播放与暂停、浅色与深色、加载更多笔记均使用图标，保留键盘操作和无障碍名称。
- Chrome 冒烟测试覆盖 800px、1200px 概览及 390px 分类笔记，验证页面入口、播放暂停、主题跨页面保留和分页。离线 Python 测试通过 95 项，Node 场景测试通过 10 项。用真实 vault 的 78 条现有产物验证独立页的筛选、正文与主题切换，原 vault 校验和一致。见[概览播放中](screenshots/standalone-category-page/dashboard-world-1200.png)、[概览暂停时](screenshots/standalone-category-page/dashboard-world-paused-1200.png)和[移动端导航](screenshots/standalone-category-page/dashboard-theme-toggle-mobile.png)。

### 2026-12-11 单文件默认布局与本地重建

- `config.yml` 和处理器在配置缺省时均使用 `single_file`，`split` 仍可显式选择。离线 Python 回归通过 95 项，覆盖默认单文件和显式拆分。1,000 与 5,000 篇规模检查的混合布局、失败恢复和无变化零调用均通过。
- 用户确认后，备份旧生成文件、分析状态和 Dashboard 数据。在真实 vault 隔离副本运行 `run.py --rebuild --analyze`，由 DeepSeek `deepseek-v4-flash` 处理 21 篇原笔记，有 1 次自动重试。验证后将新产物发布到本地，生成文件由 78 份减至 21 份，包含 73 个分类段落。分析记忆、摘要与场景同步重建，旧分析状态留在本地私有备份中。原始笔记校验和一致。
- 从运行中的 Dashboard 检查 73 个分类项、10 个最近笔记链接和段落锚点，并核对展开的正文与段落阅读页一致。

### 2026-12-11 短草稿重试与单篇刷新

- 预筛选跳过的草稿按原文指纹单独记录。补写后重新筛选，成功时按正常流程写入产物、记忆和标签计数，并清除草稿标记。仍不符合筛选条件的草稿不调用模型。旧状态只留有混合处理清单，继续沿用其记录，避免把已提交的旧记忆重复应用。
- `python run.py --analyze --refresh-note <原始文件名>` 更新一篇已处理的单文件笔记和 Dashboard 的最近笔记与分类统计。根据来源定位唯一的现有产物，支持已移动或改名的生成文件。刷新不提交记忆、标签统计或像素场景。原文指纹随 Markdown 原子提交，同一输入重跑复用生成内容，缺失的 Dashboard 笔记数据可以重建。
- 只有分类与标题都唯一匹配的段落保留原 ID，生成顺序变化不会改变已有链接。移除的 ID 不再分配。未存原文指纹的旧单文件产物在第一次显式刷新时补写。旧拆分布局可照常浏览。
- 使用真实 vault 的隔离副本，通过 `run.py --analyze` 验证合成草稿跳过、补齐和后续复用，再通过 `run.py --analyze --refresh-note <原始文件名>` 验证一篇真实跨类日记的续写。DeepSeek `deepseek-v4-flash` 针对两篇样本各调用一次笔记处理，无重试。常规分析跳过已处理日记的续写，显式刷新后的三个段落包含续写内容并保留两个原链接。Chrome 核对段落内容和保留链接，刷新前后记忆、标签和场景状态字节相同，无变化重跑零模型调用，原 vault 校验和一致。见[真实日记刷新后定位到新增段落](screenshots/pre-phase-5-note-refresh/real-vault-refreshed-section.png)和[补写后的合成草稿](screenshots/pre-phase-5-note-refresh/completed-synthetic-draft.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 97 项，`node --test tests/world/scene.test.mjs` 通过 10 项。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-refresh-browser-smoke` 通过。`.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000 --single-file` 与 `--notes 5000 --single-file` 均通过，覆盖混合布局、增量处理、重试与恢复、短草稿补齐、显式刷新，以及在零模型调用下恢复 Dashboard 最近笔记数据。

### 2026-12-11 Phase 5A Dashboard 相关笔记

- 常规分析复用生成笔记索引，在具有稳定 ID 的片段间按标题与摘要中的罕见共词选取候选。每个片段的初选数量有上限，重复主题由模型结合日期、标题、摘要与正文节选核对。高强度匹配要求能从两端内容指出共同项目、事件或明确延续的证据。
- `.mindraft/relationships.json` 原子保存各候选的两端指纹及核验结果。内容一致时复用结果，候选批次失败后下次分析重试。`--rebuild` 清除并重建关系产物。
- Dashboard 在有相关片段的正文下展示双向跳转、标题和关联理由。通过稳定 ID 解析移动后的生成文件。编辑内容、丢失文件或重复 ID 导致目标无法可靠解析时，页面隐藏关联。浏览流程和 `--refresh-note` 继续使用各自的既有入口，下一次常规分析核对变化后的内容。
- 在真实 vault 隔离副本运行 `run.py --analyze`，对 21 篇原笔记的 73 个生成片段选出 73 对候选。DeepSeek `deepseek-v4-flash` 用 7 批评估候选，实际 8 次调用，含 1 次自动重试，建立 30 对关联。用 Chrome 核对两篇关于 Mindraft 的记录及理由，双向跳转到对应段落，并验证生成文件移动后定位仍有效。无需刷新时再次分析零次关联模型调用。原 vault 与复制的原笔记校验和一致。见[真实 vault 桌面关联与脱敏理由](screenshots/phase-5a-related-notes/real-vault-related-note-desktop.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 99 项，`node --test tests/world/scene.test.mjs` 通过 10 项。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-related-browser-final` 验证窄屏链接、键盘跳转及无匹配状态。见[窄屏相关笔记](screenshots/phase-5a-related-notes/related-notes-mobile.png)和[同主题但无直接关联](screenshots/phase-5a-related-notes/related-notes-empty-mobile.png)。`.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000 --single-file` 与 `--notes 5000 --single-file` 均验证初次匹配、缓存复用、增量分析及重试恢复。

### 2026-12-12 Phase 5A 关联匹配复核

- 保留每个片段按标题与摘要筛选的三个候选名额，另加两个正文候选名额。正文节选排除 Markdown 注释。少见的完整术语可独立入选，中文正文用较长的连续字串减少泛词影响。模型每批核对至多四对，接受关联时必须为两端各返回有效的证据行编号。核验规则参与指纹计算，旧结果会重新核验。失败批次保留供下次重试所需的记录，过期结果在 Dashboard 隐藏。
- 在真实 vault 的隔离副本调用 `generate_related_notes`，复用 21 篇生成笔记和 73 个片段。DeepSeek `deepseek-v4-flash` 完成 32 批、128 对核验，35 次模型调用含 3 次应用重试，另有 1 次 SDK 传输重试。最终确认 28 对关联，保留原 19 对中的 14 对。再跑零次模型调用，状态文件逐字节一致。原 vault 与副本笔记校验和一致。
- Chrome 验证三个漏配场景恢复双向跳转，两个原有弱配对均未展示，并复查三条应保留的关联。抽查仍发现两次独立的日常做饭被关联，模型仍可能把重复活动判断为后续。见[桌面恢复项目关联](screenshots/phase-5a-matching/restored-project-link-desktop.png)和[窄屏过滤重复活动](screenshots/phase-5a-matching/rejected-routine-link-mobile.png)，均已逐字脱敏。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 106 项，包含三类漏配、两类弱配、证据编号校验与缓存重试。`node --test tests/world/scene.test.mjs` 通过 10 项。Chrome smoke 与 1,000、5,000 篇 `scale_check --single-file` 通过。

### 2026-12-12 分类笔记分页与段落阅读

- 分类笔记每页最多 50 条，列表上方显示当前页与总页数，多页列表的顶部和底部均可翻页。筛选变化回到第一页。页码、领域和子类写入 URL，浏览器历史与段落阅读页的返回入口可恢复该位置。
- 打开分类段落、查看 Markdown 和返回分类笔记使用带无障碍名称的图标。段落在原标签页打开，阅读页展示当前段落及其相关笔记，同篇其他段落从折叠入口打开。段落 ID 序号超过 5 时仍可从分类列表读取和打开。
- Chrome 使用已有真实 vault 产物核对了两页分别显示 50 和 23 条，确认打开图标、窄屏阅读、相关笔记和返回第二页。笔记和状态文件校验和一致，过程无需模型调用。见[桌面分类第二页](screenshots/phase-5a-matching/category-page-2-desktop.png)与[窄屏段落阅读页](screenshots/phase-5a-matching/section-reader-mobile.png)。合成浏览器场景覆盖了 101 条的分页边界、筛选恢复、同篇跳转、缺正文和空分类。离线 Python 106 项和 Node 10 项均通过。

### 2026-12-12 Phase 5B Obsidian 段落链接

- 常规分析把已通过指纹检查的关联双向写入单文件生成笔记。段落标题下的「相关笔记」区块用 vault 相对路径和稳定片段 ID 对应的块引用直达目标。先安装锚点，再写链接。目标移动后按当前索引更新路径，失效或无法定位的目标从投影移除。单篇刷新只用已核验的缓存同步链接。
- Obsidian 区块位于受管的 Markdown 注释之间，指纹、模型输入和 Dashboard 正文均读取原段落内容。每份生成笔记原子写入，未变化的文件直接复用。旧拆分文件继续通过原有入口浏览。
- 在真实 vault 的隔离副本调用 `generate_related_notes`，将 21 份生成笔记中 73 个段落的 34 对已核验关联投影为 68 条链接。逐条检查目标路径和锚点。初次投影与原样重跑均为零次模型调用，重跑未改写 Markdown。原始笔记、生成正文、frontmatter 与核验缓存通过对比，原 vault 校验和一致。用隔离的 Obsidian 1.11.7 配置验证双向跳到精确块行，并通过阅读视图点击链接。见[Obsidian 相关段落脱敏截图](screenshots/phase-5b-obsidian-links/real-vault-obsidian-related-section.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 108 项，覆盖同名标题、移动文件、失效链接、干跑及写入失败恢复。`node --test tests/world/scene.test.mjs` 通过 10 项。Chrome smoke 与 1,000、5,000 篇 `scale_check --single-file` 通过。

### 2026-12-12 Phase 5C 网页摘要

- `python run.py --summarize-url FILENAME URL` 检查指定链接确实出现在原笔记中，再读取公开页面的标题和正文节选。摘要以带来源的引用块写在对应单文件生成笔记开头，每篇显示最近一次成功生成的网页摘要。常规笔记重写保留原链接和作者的描述。刷新时按原文是否仍包含该链接决定是否保留摘要。
- 仅支持直接返回 HTML 或纯文本的公开 HTTP 和 HTTPS 页面。抓取限制地址、响应大小及跳转次数。模型输入仅包含页面标题与正文节选，返回值经过 Schema 校验，失败时自动重试一次。
- 成功摘要按 URL 原子缓存到 `.mindraft/url_summaries.json`，相同 URL 重跑复用缓存和生成文件。页面不可用时终端报告原因，保留已有摘要。`--dry-run` 可验证流程，`--rebuild` 清除摘要缓存与可见产物。
- 在真实 vault 的隔离副本保留 21 篇原笔记与 21 份原有生成笔记，另加入一篇只读合成笔记，包含公开的 PEP 8 链接和一条缺页链接。DeepSeek `deepseek-v4-flash` 先处理这一篇合成样本，再通过 `run.py --summarize-url 2026-12-12-url-summary-sample.md 'https://peps.python.org/pep-0008/'` 生成摘要。初版摘要调用在一次应用重试后仍失败。检查同一公开页面的模型返回后，将提示中的目标长度收紧，最终验收的摘要调用无重试。确认摘要忠实覆盖一致性、缩进和行宽约定。相同命令重跑零次模型调用、无 Markdown 重写。缺页命令退出码为 1 并报告 HTTP 404。原始笔记、原有生成文件和分析状态均通过 SHA-256 对比。
- 在隔离的 Obsidian 配置中打开验收生成文件，核对阅读视图中的来源链接和摘要正文。截图只含公开文章及合成笔记。见[Obsidian 阅读视图中的网页摘要](screenshots/phase-5c-url-summaries/obsidian-public-article.png)。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 113 项，覆盖干跑、关联区块保留、摘要缓存恢复、刷新与公开地址检查。`node --test tests/world/scene.test.mjs` 通过 10 项。Chrome smoke 与 1,000、5,000 篇 `scale_check --single-file` 通过。

### 2026-12-12 Phase 5D 全库关系图

- 用户确认独立页面作为主视图。Dashboard 顶部「关系图」展示一篇原笔记对应的一个节点，段落阅读页的入口会定位到同一个节点。Canvas 按连通组自动排布，支持拖动和缩放。悬停显示基本信息及已有段落摘要，点击或轻点固定详情，也可通过下拉框定位。
- 图复用段落指纹核验，将同两篇原笔记的多条片段关系归并为一条边，保留每条理由及段落链接。初次处理前的笔记、无有效边的笔记和旧拆分布局的笔记均可在图中定位。无笔记时显示空状态。后端读取原笔记文件名、生成笔记元数据和核验所需的生成段落。图接口提供预览元数据、链接和核验理由。
- Chrome 使用真实 vault 的既有产物，逐一核对全部 21 篇原笔记对应一个节点，35 条片段核验理由归并为 30 条边。以跨三个日期的 Mindraft 项目验证 1200px 桌面悬停、390px 触屏轻点、理由、段落定位和分类上下文。零模型调用，原笔记、生成文件和分析状态的 SHA-256 对比一致。见[真实全库桌面图](screenshots/phase-5d-relationship-graph/real-vault-global-desktop.png)和[真实全库移动端图](screenshots/phase-5d-relationship-graph/real-vault-global-mobile.png)，内容逐字脱敏。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 114 项。`node --test tests/world/scene.test.mjs tests/world/note_graph_layout.test.mjs` 通过 12 项，覆盖小型图形和 5,000 节点坐标。`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-global-graph-browser` 通过，合成工具交接表场景覆盖独立导航、悬停、选边、触屏、缩放、拖拽和空状态。见[合成笔记悬停详情](screenshots/phase-5d-relationship-graph/synthetic-global-hover-desktop.png)、[合成关联理由](screenshots/phase-5d-relationship-graph/synthetic-global-edge-mobile.png)和[空 vault](screenshots/phase-5d-relationship-graph/synthetic-global-empty-mobile.png)。`.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000 --single-file` 和 5,000 篇场景通过，两次读取分别包含 1,011 和 5,011 个节点。Chrome 另验证 5,000 个合成节点可绘制、定位及缩放。

### 2026-12-12 Option A 工作室首个可用版本

- 使用 16×12 格的工作室接入 Option A 背景、四帧角色及 25 件原生尺寸物件。新场景从书桌和茶桌起步，预留六个由记忆驱动的空槽。沿用逐次最多新增一件、槽位和可达性检查、满槽后继续更新行为的规则。
- 新布局使用 v1 JSON Schema 与清单兼容版本 `2.0.0`。兼容的后续素材批次可追加稳定 ID。新增独立命令 `python run.py --reset-world`，在进程锁内清空场景状态、场景演化历史和场景导出。用户授权以现有记忆重新开始房间演化，采用先验证再原子发布的方式切换了本地工作室。
- 使用 `scripts.memory_state.load_memory` 读取真实 vault 记忆的隔离副本，重置副本旧场景后执行 `scripts.scene.generate_scene`。DeepSeek `deepseek-v4-flash` 处理一个真实记忆样本，一次请求，无重试，成功生成第 1 个修订、两件起始物件和六步合法剧本。相同输入重跑零模型调用。单独用合成记忆中的持续拉伸信号调用同一模型，一次请求，无重试，选择 `stretching-mat`。发布前后核对原记忆 SHA-256 一致。
- `.venv/bin/python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 115 项；`node --test tests/world/*.test.mjs` 通过 12 项；`.venv/bin/python -m tests.world.browser_smoke --channel chrome --output /tmp/mindraft-option-a-release/browser-smoke` 通过 800px 和 1200px 浏览器检查。通过本地 Dashboard 复核真实导出和合成习惯的实际渲染，私密文本排除在截图外。见[真实记忆生成的房间](screenshots/pixel-world-option-a/real-vault-room.png)、[拉伸习惯新增物件](screenshots/pixel-world-option-a/stretching-habit-room.png)与[渲染异常时的静态预览](screenshots/pixel-world-option-a/static-fallback-800.png)。

### Option A Dashboard 像素复核

- 复核发现，初版用最近邻将原画直接缩为 256×192，导致灯具、角色轮廓和地板接缝断续。重新对原画执行带滤波的缩小。房间、角色和道具统一使用 2× PNG，清单继续按原始逻辑坐标记录尺寸和槽位。
- KAPLAY 在 512×384 的画布上绘制，由 CSS 适配实际窗口。角色与道具位置按同一比例绘制，气泡按逻辑房间尺寸定位。PNG 读取会重新验证浏览器缓存。通过 390px、800px 和 1200px 检查真实 Dashboard，并在 DPR 2 下复查窄屏和桌面显示。
- 离线 Python 115 项、Node 13 项和 Chrome 浏览器 smoke 通过。兼容性测试确认 1× 与 2× 素材的场景编译结果一致。素材尺寸测试与浏览器画布尺寸检查覆盖 2× 绘制。

### Option A 提升素材分辨率

- 对比 2× 滤波版、4× 滤波版和 4× 最近邻版在 390px、800px、1200px 的实际 Dashboard 表现。4× 最近邻导出保留了灯具、笔记和角色轮廓的细节。房间画布采用 1024×768，角色和 25 件道具使用相同倍率。
- 逻辑房间和槽位继续使用既有坐标。1×、2× 与 4× 素材通过同一场景编译验证。浏览器检查确认 4× 素材可播放并正常降级。

### Option A 家具比例校准

- 按用户选择的紧凑方案调整书桌，并进一步缩小茶桌及茶具、阅读扶手椅。三件的逻辑 PNG 尺寸分别为 34×35、19×14、22×25。使用同一地面基准展示 16×24 角色、三件校准素材和 26×38 书架，作为后续批次的比例参考。见 [Dashboard 同一地面基准的比例截图](screenshots/pixel-world-option-a/furniture-scale.png)。

### Option A 分层摆放

- 参考 [Stardew Valley 的桌面物件](https://www.stardewvalley.net/stardew-valley-1-4-update-full-changelog/)、[Factorio 的占地规格](https://lua-api.factorio.com/latest/prototypes/EntityPrototype.html)及 [Stanford 的家具与通行研究](https://graphics.stanford.edu/projects/furniture/)。新增桌面手记、桌面盆栽、墙面相框和墙面日历。桌面与墙面使用房间锚点，桌面物件复用承托家具的站点，挂饰无需占用地面。
- 按素材占地在可用地面找位置，并验证入口可达所有站点。旧预设槽位和物件 ID 继续有效，新的候选超出预设槽位时可以在空地补位。导演提交素材 ID，后端决定位置。新槽位、站点和道具一起写入演化记录，旧记录按原结构回放。
- 使用隔离的真实 vault 记忆与原有场景执行 `scripts.scene.generate_scene`。DeepSeek `deepseek-v4-flash` 对最终版本的一份真实记忆调用一次且无重试，更新行为时保留旧场景和演化记录。相同输入再次调用命中缓存。清晰的合成桌面养护习惯触发盆栽一次调用，使用桌面锚点。
- Python 离线 116 项与 Node 14 项回归通过。Chrome smoke 验证 800px 与 1200px。用同一渲染器核对 12 件物件的合成场景和真实 vault 的现有场景。见[桌面分层摆放](screenshots/pixel-world-placement/layered-room-1200.png)、[窄屏分层摆放](screenshots/pixel-world-placement/layered-room-390.png)及[升级后的真实场景](screenshots/pixel-world-placement/real-vault-room.png)。
- `.venv/bin/python -m tests.fixtures.vaults.scale_check --notes 1000 --single-file` 通过。固定响应核对增量处理、场景导出恢复、历史保留与相同输入零调用。

### 2026-12-12 Option A 道具批次 01

- 将用户验收的阅读脚凳、桌面计时器和墙面地图追加到素材清单，沿用兼容版本 `2.0.0`。脚凳采用最终确认的 15 × 11 逻辑像素尺寸。三个物件沿用 `read`、`write` 和 `plan`。ImageGen 原图、提示、4× 导出脚本和 CC0 1.0 许可记录见[道具批次源素材](pixel-world/option-a-prop-pilot/README.md)。
- 复制真实 vault 的记忆与场景状态，在隔离目录用 `scripts.scene.generate_scene` 回放两个已有修订并重导出，零模型调用。使用固定响应逐一布置三件新物件，旧物件与演化历史保留。相同输入命中缓存，桌面和墙面挂载点被占用时排除对应候选。
- 使用 `seeded-history` 的隔离合成场景，测试 `deepseek-v4-flash` 的真实场景导演。第一个计时写作样本返回空文本字段，自动重试一次后仍被校验拒绝。加入计时前自我提醒的第二个样本通过校验并选中桌面计时器，零重试。
- 离线 `python -m pytest -q tests/ --ignore=tests/test_llm_real.py` 通过 116 项，`node --test tests/world/*.test.mjs` 通过 14 项。原始 PNG 可从随附的 Swift 导出脚本逐字节复现。
- `python -m tests.world.browser_smoke --channel chrome --output <临时目录>` 在 800px 和 1200px 通过。另检查 1200px 桌面和 390px 双倍像素密度窄屏。新物件正常加载，角色可到达交互站点。模拟缺失计时器 PNG 时回退到原有离线示例。见[脱敏后的真实存档](screenshots/option-a-prop-pilot/real-existing-1200.png)、[桌面道具预览](screenshots/option-a-prop-pilot/prop-pilot-1200.png)和[窄屏道具预览](screenshots/option-a-prop-pilot/prop-pilot-390.png)。

### 2026-12-12 Git 交付流程

- 移除 `AGENTS.md` 对 Git 操作的逐次人工审批要求，同步更新人机协作指南。按阶段选择分支，验证后提交、推送并创建 PR。
