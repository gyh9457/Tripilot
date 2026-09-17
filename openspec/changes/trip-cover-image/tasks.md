## 1. 可行性实测（Spike，需联网，沙箱不可达时留本地验证）

- [ ] 1.1 用真实地图 MCP 对一个含 POI 的行程做一次生成，抓取 `PlanState.messages` 中工具结果文本，确认 POI 图片 URL 是否出现、是否落在 4000 字符截断(mcp_bridge.py:140)窗口内；记录结论供 D2 主路径选择 — 验证：输出实测记录（URL 样例 + 是否被截断）
- [ ] 1.2 确认地图图片域名白名单（如 `store.is.autonavi.com`、可能的 `vdata.amap.com` 等）与补取所用工具名/参数（`maps_text_search`(prompts.py:20) 按 POI 名查询的必填项），登记到配置 — 验证：配置项含实测得到的域名列表与工具名

## 2. 数据模型与迁移

- [x] 2.1 `DayModel`(infrastructure/persistence/models.py:57) 增加 `cover_image: str | None` 列；领域 `Day`(domain/entities/trip.py:40) 增加同名字段 — 验证：`basedpyright` 无新增报错，mapper 可赋值
- [x] 2.2 `DayPlan`(infrastructure/llm/schemas.py:29) 增加可选 `cover_image: str | None = None`；`DayOut`(presentation/schemas/trips.py:138) 增加 `cover_image` 字段 — 验证：`TripPlan.model_validate_json` 含 cover_image 往返成功；`DayOut` 序列化含该字段
- [x] 2.3 新增 Alembic 迁移为 `days` 表加可空 `cover_image` 列（不回填）— 验证：`cd backend && .venv/bin/python -m alembic upgrade head` 成功；`downgrade -1` 可删列
- [x] 2.4 更新 `_to_day`(planner.py:40)：构造 `Day(...)` 时透传 `cover_image=raw.cover_image` — 验证：`Day` 实例带 cover_image
- [x] 2.5 更新 `_day_to_model`(trip_repository.py:38, 写) 与 `_model_to_trip`(trip_repository.py:86, 读) 均透传 cover_image — 验证：持久化后读回的 `DayOut` 含写入的 cover_image（含 null 分支）

## 3. 生成链路：封面图解析

- [x] 3.1 改造 `plan_itinerary`(graph.py:270) 返回 `(TripPlan, messages | None)` 二元组（messages 取自 `state["messages"]`）；同步更新唯一调用方 `planner.generate`(planner.py:49) 解构 — 验证：单测确认 messages 随 plan 透出、不破坏既有 plan 返回
- [x] 3.2 实现 `CoverImageResolver`(infrastructure/llm/cover_image.py)：(a) `resolve_from_messages` 扫描工具结果文本、按白名单域名抽取首个 POI 图片 URL；(b) `_supplement` 自建 `amap_bridge.open_session()` 调 `maps_text_search` 按 POI 名查询、扫描结果图片 URL，失败/无图返回 None（绝不抛错）。两路均实现 — 验证：单测覆盖「复用命中」「复用未命中触发补取且每日≤1 次」「补取仍失败置 null 不无限重试」
- [x] 3.3 在 `planner.generate` 内、`plan_itinerary` 返回之后、`_to_day` 之前，用 messages 调 resolver 写回各 `DayPlan.cover_image` — 验证：集成测试（非触网子集，用合成 messages）确认生成产物含 cover_image 或按日 null
- [ ] 3.4 增强 `SYSTEM_PROMPT`(infrastructure/llm/prompts.py:26) 要求 `DayPlan` 输出含可选 `cover_image` 并优先复用工具结果中的图片地址（已加第 11 条指令） — 验证：提示改动后单次生成 smoke 中 cover_image 填充率（沙箱不可达时记录待本地验证）

## 4. API 契约

- [x] 4.1 `TripOut.from_domain`(presentation/schemas/trips.py) 构造 `DayOut` 处补 `cover_image=d.cover_image` 透传 — 验证：`GET /trips/{id}` 响应每日含 `cover_image`（有图 URL / 无图 null）
- [x] 4.2 新增 `tests/unit/presentation/test_trip_schemas.py` 覆盖 cover_image 序列化与空值 — 验证：pytest 用例通过

## 5. 前端渲染

- [x] 5.1 `plan-day-section.tsx`（D10，360×120）改为：有 `cover_image` 渲染 `<img>`，否则占位 — 验证：`tsc --noEmit` 通过；组件按 cover_image 存在与否切换
- [x] 5.2 `<img>` 加 `referrerPolicy="no-referrer"`、`alt` 替代文本、`onError` 回退占位 — 验证：单元测 onError 分支触发回退
- [x] 5.3 新增 URL 工具 `src/lib/cover-image.ts`：`normalizeCoverUrl`(http→https) 与 `isAllowedCoverUrl`(协议 http/https + 域名白名单，白名单可经 `NEXT_PUBLIC_COVER_IMAGE_HOSTS` 配置) — 验证：单测覆盖归一与白名单拒绝/放行
- [x] 5.4 渲染前用 5.3 工具校验（`resolveCoverSrc`），非法 URL 不加载、按缺图处理 — 验证：非法域名单测被拒、不进入 `<img src>`

## 6. 测试与校验

- [x] 6.1 `openspec validate --changes --no-interactive` 通过 — 验证：命令退出 0
- [ ] 6.2 后端单测（resolver / mapper / API）+ 前端 lib 单测（URL 工具）全绿；组件测试（img/回退）已写但因 jsdom 本地不可运行，留本地验证 — 验证：pytest 与 vitest 对应用例通过（网络相关项按 generation-hardening 先例允许沙箱跳过、留本地验证）
- [x] 6.3 `basedpyright backend/src`（仅 2 条既有误报）与 `tsc --noEmit`（仅既有 `jsdom-bootstrap.ts` 报错）无新增错误 — 验证：报告无新增错误
