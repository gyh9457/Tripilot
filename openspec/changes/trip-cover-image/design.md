## Context

行程图片链路当前三段全断：地图工具结果未被利用、数据模型无图片字段、前端写死占位色块（见 proposal.md - Why）。`backend/src` 全量 grep `image|cover|photo` 无命中，确认 `DayModel`(infrastructure/persistence/models.py:57)、领域 `Day`(domain/entities/trip.py:40)、LLM 契约 `DayPlan`(infrastructure/llm/schemas.py:29)、API `DayOut`(presentation/schemas/trips.py:138) 均无图片字段；地图 MCP 工具结果经 `_extract_text` 截断至 4000 字符(mcp_bridge.py:140)。generation-hardening 已让 `PlanState.messages` 在首轮工具循环后回写累计消息（含工具结果），为「复用已返回结果」提供数据基础。

## Goals / Non-Goals

**Goals:**
- 定义 `cover_image` 从生成 → 持久化 → API → 前端渲染的完整数据流与字段契约。
- 以可预期的调用预算（优先零额外调用，兜底每自然日 ≤1 次定向补取）抽取封面图。
- 前端以稳定、跨源可加载的方式渲染外链图，缺图/失败优雅回退。

**Non-Goals:**
- 不更换图源（仍为地图服务 direct）；不做 item 级图片；不做服务端图片缓存（见 proposal Non-goals）。
- 不解决跨进程限流（属后续部署变更）。

## Decisions

**D1 — 全链路新增 `cover_image` 字段（日级、可空）**
在 `DayModel`(infrastructure/persistence/models.py:57) 加 `cover_image: str | None` 列、`Day`(domain/entities/trip.py:40) 领域对象加同名字段、`DayPlan`(infrastructure/llm/schemas.py:29) 加可选 `cover_image`、`DayOut`(presentation/schemas/trips.py:138) 加 `cover_image` 字段。命名沿用调研结论（D10 为日级大图，挂 Day 而非 item）。理由：最小改动面，对齐画布 D10。

**D2 — 封面图解析放在「LLM 产出后、持久化前」，由 `CoverImageResolver` 负责**
解析器对每个含 POI 的 `DayPlan`：(a) 优先复用生成过程中已采集工具结果（位于 `PlanState.messages`）里出现的 POI 图片地址；(b) 若无可复用地址，则对该日代表性 POI（取当日首个景点类条目，查询键用 `ItemPlan.name`）做至多 1 次定向补取。两条路径均实现，实际主路径由 Spike(D6) 结论决定——若 4000 截断未吃掉 URL、复用可行，则零额外调用；否则以补取为主路径。理由：无论 Spike 结果如何，调用预算都被约束在 spec R4 范围内，且两条场景都得到覆盖。

> **关键边界（修正点）**：`plan_itinerary`(graph.py:270) 当前只返回 `TripPlan`，`PlanState.messages` 留在 LangGraph 内部状态、函数返回即丢弃。要复用工具结果，必须改变这一边界——**`plan_itinerary` 改为返回 `(TripPlan, messages | None)` 二元组**，`planner.generate`(planner.py:49) 取出 messages 后传给 resolver。resolver 的运行位置即 `planner.generate` 内、`plan_itinerary` 返回之后、`_to_day` 之前，此时 messages 与 `DayPlan` 列表都可用。

> **补取能力同源（修正点）**：Spike 测的正是"amap 工具结果是否含图片 URL"。若 amap 根本不返回图片 URL，主路径与补取**同时失效**，`cover_image` 恒为 null（仍满足 spec：不阻塞生成、前端回退占位）。补取不是独立于主路径的稳健兜底，而是同一能力（amap 图片 URL）的另一种触发方式；不要对其给予高于主路径的可靠性预期。补取默认调用 `maps_text_search`(prompts.py:20) 按 POI 名查询，具体工具名/参数由 Spike 任务 1.1/1.2 最终确认；工具不可用或返回无图时直接置 null，绝不抛错中断生成。

**D3 — 增强 planner 提示**
在 `SYSTEM_PROMPT`(infrastructure/llm/prompts.py:26) 中要求 `DayPlan` 输出含可选 `cover_image`，并优先把工具结果中已出现的图片地址写入该字段。理由：让复用路径无需额外调用即可成立。

**D4 — 前端渲染策略**
`plan-day-section.tsx`（D10，360×120 图位）改为：有 `cover_image` 时渲染 `<img>`，否则维持占位样式。`<img>` 带 `referrerPolicy="no-referrer"`、`onError` 回退占位、`alt` 替代文本；加载前对 `http` 做 `https` 归一，并按白名单校验 URL。理由：满足 spec R2/R3 的稳定渲染与回退。

**D5 — 存储原始地址、渲染时归一；白名单来自配置**
`cover_image` 按地图服务返回原值存储（可能为 `http`），归一与校验集中在渲染层（单一归一点）。域名白名单（如 `store.is.autonavi.com`，Spike 从真实 URL 确认）放配置/环境变量。理由：存储值保留来源真相，避免双写归一；白名单外地址直接不加载（spec R2）。

**D6 — Alembic 加列、不回填**
新增迁移为 `days` 表加可空 `cover_image` 列，无数据回填；回滚为删除该列。理由：加法迁移、风险低。

## 字段贯通的两个真实映射点（修正点：原"day mapper"命名不实）

数据从 `DayPlan.cover_image` 流到库需经过两个**显式字段映射**函数，均须更新：
- `_to_day`(planner.py:40)：`DayPlan → Day`，目前显式构造 `Day(...)`，须加 `cover_image=raw.cover_image`。
- `_day_to_model`(infrastructure/persistence/trip_repository.py:38)：`Day → DayModel`，目前 `DayModel(id=..., trip_id=..., day_number=..., date=...)` 显式构造，须加 `cover_image=day.cover_image`。此函数非 `.dict()` 展开，漏改则字段写不进库。

## Risks / Trade-offs

- **[截断吃掉 URL]** → `CoverImageResolver` 兜底补取；Spike 确认复用可行性。
- **[amap 不返回图片 URL]** → Spike 阴性时主路径与补取同时失效，`cover_image` 恒为 null，前端回退占位（不阻塞生成，满足 spec）。
- **[地图图片 URL 过期/失效]** → demo 场景可接受；spec R3 在渲染失败时任一切回占位。
- **[防盗链 403 即便 no-referrer]** → spec R3 回退；若普遍失效，后续可改服务端图片代理（本 change 不涵盖，仅记录）。
- **[补取增加耗时]** → 每自然日 ≤1 次、总次数 ≤ 天数，落在 arq `job_timeout` 预算内；复用路径为零额外调用。补取需自建 `amap_bridge.open_session()`（graph 的会话在 `_generate` 返回后即关闭）。
- **[混合内容拦截]** → 渲染层 `http→https` 归一。

## Migration Plan

1. `alembic upgrade head` 应用新列（可空）。
2. 现有行程 `cover_image` 为 null → 前端显示占位，无破坏性。
3. 回滚：`alembic downgrade -1` 删列；无数据丢失（仅新增可空列）。

## Open Questions

- 地图图片具体域名白名单（`store.is.autonavi.com` 已见于调研，可能还有 `vdata.amap.com` 等）——Spike 期间从真实 URL 确认，登记到配置。
- 补取具体工具名/参数（`maps_text_search` 按 POI 名查询的必填项）——Spike 决定，不改动本方案与任务拆分骨架。
- planner 能否稳定把图片地址写回 `DayPlan`（取决于截断）——由 Spike 决定 D2 主路径，但两条路径都已实现，方案本身不变。
