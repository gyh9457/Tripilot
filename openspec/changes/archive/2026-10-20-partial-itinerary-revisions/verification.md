# 实现与验证记录

日期：2026-10-19。基线提交：`170c268`。用户已批准设计并授权实现；本工作区未 commit、未 push，未操作生产数据。未归档本 change，等待审阅。

## 实现范围

- 沿用当前对话轮次、助手回复内活动及方案布局，增加明确单日/时段的局部路径。服务端冻结基线、范围和保护集合；模型仅返回目标候选，最终事务内再次校验合并。
- 酒店默认保留，允许明确单日酒店替换；严格室内证据校验；目标日 `order` 重算保持受保护相对顺序。范围外业务字段及标识保留，目标日封面和更新时间列入派生差异。
- 发布时原子保存不可变快照、当前版本和任务终态；首次、全量及手动编辑也维护线性版本。无变化沿用原版本。直接编辑要求基线，保留已有标识、拒绝空行程/空日期、禁止已发布状态回退。
- 复用现有 LLM/MCP、容量、操作幂等、run owner/期限、取消、重试和 reconcile。旧基线和迟到结果拒绝发布，局部失败保留完整已发布方案。
- 版本及固定父版本差异只读接口按用户和软删除鉴权。前端按已发布版本的成功 run 归属方案，恢复活动局部任务，过滤旧 run 状态，历史分页未到达时中性展示并继续加载，成功回复内惰性读取比较。

## 用户验收与证据

| 验收目标 | 自动化证据 |
| --- | --- |
| 指定日期/时段修改，其他内容不变 | `backend/tests/unit/domain/test_itinerary_revision.py`；`backend/tests/integration/test_itinerary_versions.py`；浏览器比较真实 API 保存的第一天及其他项目字段 |
| 明确保留酒店由程序保证 | 领域解析/冻结保护集合/重新合并测试，明确换酒店及冲突场景；Eval `PR-HOTEL-*` |
| 非法、保存失败、重复及过期不破坏当前版本 | 集成测试注入版本、项目及终态保存失败，检查回滚；重复 finish、取消、owner/期限/基线栅栏；既有 planning operations 回归；worker 假供应商测试 |
| 不同用户的 Trip/版本隔离 | `tests/e2e/test_itinerary_versions.py`、`test_account_safety.py`、版本读取与软删除集成测试、失败 retry 的 owner/source run 检查 |
| 差异与实际保存一致 | 领域逐字段比较、真实 PostgreSQL 父子快照、HTTP 直接编辑单项目及无变化回归、前端派生差异组件、Eval `diff_consistency` |
| 浏览器完整主路径 | `frontend/e2e/main-flow.spec.ts` 的局部修改用例：原方案→修改期间旧方案可读→新方案和差异→刷新→失败不破坏版本→停止→刷新不复活；附截图及持久化 JSON |

旧运行迟到主要由服务端事务和前端组件测试确定性验证；两用户资源权限由 HTTP/数据库矩阵验证。没有声称通过浏览器穷举所有并发顺序。

## 实际运行

测试服务使用本任务专用 PostgreSQL 16 / Redis 7，非个人开发或生产数据库。后端命令在 `backend/` 使用 `.venv/bin/…`；清除继承的 HTTP/SOCKS 代理变量。前端使用 Node 24.12.0，避免机器默认 Node 16。localhost/Docker 测试在允许绑定端口的执行环境运行。

| 命令或检查 | 实际结果 |
| --- | --- |
| `.venv/bin/pytest tests/unit -q` | **673 passed** |
| `.venv/bin/pytest tests/integration tests/e2e -q` | **157 passed, 1 skipped**；跳过项为既有 `test_paused_database.py`，要求特定旧容器名称/55461端口，未擅自暂停其他数据库 |
| 版本摘要最后调整后的版本集成、HTTP与Eval单测 | 见下方最终增量复验记录 |
| `npx vitest run` | 见下方最终前端复验记录 |
| `npx tsc --noEmit` | 通过（先生成 Next 类型后验证） |
| `npm run lint` | exit 0；0 errors、7 条既有 warnings（字体、图片及未使用指令） |
| `npm run build -- --webpack` | 通过，含 TypeScript、页面生成和路由产物 |
| `IS_WEBPACK_TEST=1 scripts/verify-browser-e2e.sh` | 先前全套 **13 passed**；最终复验见下方。专用真实 API/worker/PostgreSQL/Redis，只有 LLM/MCP 为可控假供应商 |
| `scripts/verify-browser-e2e.sh --grep 局部修改` | 修改、差异、刷新、失败与停止均通过，run `6e095f54ebf0`；该次构建也通过 |
| `basedpyright` 检查新增 domain/value object/planner/versions及修改的版本读取/Trip仓储 | **0 errors** |
| 扩大到 application use case 与 worker 的类型检查 | 仍有 **5 项既有问题**：异常动态属性4项、旧 activity store Protocol 返回类型1项；与 HEAD 原代码核对，不在本期扩展重构 |
| 后端 Ruff | 全量检查涉及旧 import/style/FastAPI Depends 等既有规则问题，不能报告全量 lint 通过；新领域、planner、版本及Eval文件另行检查，最终范围见下方 |
| OpenSpec 普通校验 | valid=true，0 ERROR |
| OpenSpec `--strict` | exit 1，31 条既有风格的中文 SHALL/MUST 警告、0 ERROR；保持项目中文规范，不把严格校验描述为通过 |
| `git diff --check` | 见最终复核；包括额外检查新增文件尾部空格 |

验证中先补红测试再修复：手工原样 round-trip 不应产生版本；单项目修改不应重建所有标识；操作读取暂时失败仍应恢复局部等待；旧 run 失败事件不应中止当前修改；成功方案所属 run 位于更早分页时不能附到最新回复。没有新增外部 Agent 框架。

浏览器一次全套复验的既有停止队列用例在连续快速输入两条消息时，只观察到一条入队，后续用例因未释放的假模型阻塞而级联失败。测试增加逐条等待实际队列状态后重新验证，不以调整断言隐藏未入队消息；最终结果在下方记录。

## Eval

运行：

```bash
LITELLM_LOCAL_MODEL_COST_MAP=True OTEL_ENABLED=false OTEL_METRICS_ENABLED=false \
.venv/bin/python -m evals.planning.run run --mode contract \
  --cases evals/planning/revisions-v1/cases.json \
  --output evals/planning/runs/2026-10-19-partial-contract/partial-contract.json
```

[实际报告](../../../backend/evals/planning/runs/2026-10-19-partial-contract/partial-contract.md)：13 案例，5 成功修改、5 安全拒绝、2 澄清、1 no_change；58 项检查中57通过、1主观要求待人工复核、0失败/执行错误。实际18次假LLM请求、2次假MCP调用，真实局部解析、验证、合并和比较代码均参与执行。

可判定修改要求5/5通过，另1项待复核，覆盖率5/6；保留与差异维度13/13通过（包含安全拒绝、澄清和无变化）。不把待复核算作成功，不把无执行要求的场景混入成功要求分母。旧全量评分及基线保留。没有运行真实供应商质量评测，也没有可比性能实验，不声明Token、费用或速度节省。

## 迁移与限制

迁移 `b4d5e6f7a8b9` 新增版本表、Trip指针和操作修改字段。真实 PostgreSQL 测试覆盖空库升级、旧完整方案回填、可空日期、无法关联运行、不完整历史不回填、外键顺序及降级。当前完整行程保存在原有表中，版本是附加的不可变快照。

部署维护窗口、API/worker升级顺序、备份及回滚写保护见[使用和迁移文档](../../../docs/partial-itinerary-revisions.md)。未测量真实历史规模的迁移耗时。

v1 范围保守：复杂多日或子集表达需澄清；室内分类未知不发布；主观偏好不等于程序可证明；不核实营业时间或价格。不提供版本分支、任意恢复、完整版本后台、RAG或新增额度功能。首次默认 Turbopack 构建曾受当前执行环境内部端口绑定限制；显式Webpack生产构建及后续隔离浏览器构建已通过。

## 最终增量复验

- 最终前端全套：**33 个文件、294 passed**；新增历史分页用例及旧运行过滤均通过。
- 最终浏览器全套 run **`d5249367cf9a`**：**13 passed（43.6s）**，构建通过，测试脚本已清理其专用资源。新增局部用例包括停止后刷新保持版本，截图 `frontend/test-results/browser-e2e/d5249367cf9a/partial-revision-diff.png`，浏览器 artifacts 含父子保存 JSON、trace 与视频。
- 中文结构化摘要及 Eval 最后改动后的增量：版本集成、版本HTTP、Eval单测合计 **69 passed**。
- 所有新增 Python 文件的完整 Ruff 检查：**All checks passed**。既有修改文件的全量 Ruff/style 警告没有被隐藏或作为本期无关清理。
- 最后重跑 contract Eval 并核对 `source_digest`，报告与实际源文件一致。
- 最后测试文件的导入/时区整理复验：**20 passed**；最终 TypeScript 检查 exit 0。OpenSpec 重跑仍为普通 valid=true、严格31 WARNING/0 ERROR；`git diff --check` 及新增文件尾部空格检查均通过。测试专用 PostgreSQL/Redis 已清理，没有 commit。

## 真实会话修复：否定式地点排除与澄清承接

用户反馈“不想去鼓浪屿”及明确整日后的“移除鼓浪屿”均无法完成。先补红测试复现，再修复：

- 将范围与排除约束分开，冻结 `excluded_item_names` / `excluded_poi_ids`；受限模型只能生成既定范围候选，最终合并检查名称、描述、位置和已知POI。候选继续包含被排除地点、只返回空候选、排除保护/范围外项目均拒绝。
- 无日期的否定式修改进入持久化澄清；“需要补充什么信息”及短日期回答承接原要求；普通兜底 `revision.scope` 也有具体提示。
- 只读核对用户指定会话，发现实际名称为“鼓浪屿风景名胜区”。新增精确名称、结构化地点名和唯一通用景区后缀省略；多义简称不猜测。真实输入复核：第一句进入带第1天提示的澄清，明确整日的原句进入 partial，冻结“鼓浪屿”和完整名称。未调用真实供应商，未替用户创建任务、改动行程或发布版本。
- 新字段为 scope JSON 的可选默认值，不新增迁移，不改变任意项目子集的支持边界。需重新启动运行中的 API 和 Worker。

验证：

- 清洁副本完整后端单元 **703 passed**；包括通用名称、实际候选约束、保留/跨范围/只修改子集拒绝、两轮追问和原13例Eval回归。
- Domain、scope、planner 类型检查 **0 errors**；新增/修改的领域和回归测试 Ruff 通过。OpenSpec普通校验 valid=true；严格中文规范警告另外记录，不声称严格通过。
- 新独立 [排除契约报告](../../../backend/evals/planning/runs/2026-10-19-exclusion-fix/exclusions.md)：4例，成功1、非法输出安全拒绝2、缺范围澄清1；17项检查通过，无失败/执行错误/待复核。原13例另存 [回归报告](../../../backend/evals/planning/runs/2026-10-19-exclusion-fix/original-regression.md)，不覆盖旧报告或用户已有人工复核记录。
- 用户工作区已有私人 `.env` 并在运行，浏览器测试改在无私密配置的临时副本执行，独立数据库/Redis、假LLM/MCP及真实API/worker/页面；不删除或临时移动私人配置，不覆盖正在使用的 `.next`。
- 新浏览器测试先后暴露测试断言未排除允许派生的order、及跨用例复用账号触发真实限流。分别按既定业务字段比较、为新用例使用独立测试账号解决，不放宽生产约束或频率限制。最终浏览器结果在下方补充。

最终修复浏览器 run **`13728d1dadfb`**：新增完整路径 **1 passed**，生产构建通过，专用服务和容器已清理；证据在 `frontend/test-results/browser-e2e/13728d1dadfb/`。该次覆盖澄清、追问、刷新、原句接纳、保存后排除地点、酒店/第二天保留以及差异读取。此前同代码全套已有13例通过，新例因测试账号累计限流失败；更换独立账号后的完整复验在旧取消用例切换中停滞并中断，因此本次不声称“同次全套14例通过”。最终目标路径独立运行通过。

普通OpenSpec校验仍 valid=true；新增中文要求后严格校验为32条WARNING/0 ERROR。最终 `git diff --check` 通过。新旧Eval报告的 source_digest 与最终源码一致，旧人工复核文件未被覆盖。没有额外数据迁移，未 commit。

## 本地运行环境修复：残留旧 Worker

用户反馈重新规划后未在本轮再次展示。只读检查指定会话发现：当前 Trip 已被改写，但 current_version_id 仍是旧 baseline；本次 operation/run 标记 succeeded，却没有 result_version_id。进程核对确认当前 API 来自本工作区，同时主工作区仍有早上启动的旧 ARQ Worker 与新 Worker 共用队列。旧代码不能维护新增版本契约；这与维护窗口要求的“API/worker一起升级并停止旧执行者”不符。

处理：确认无活动 operation 后，优雅停止主工作区残留旧 Worker，保留当前工作区 Worker。对现有新内容使用冻结范围及排除规则重新校验；其中“中山路步行街”的伴手礼描述含“鼓浪屿馅饼”，改为“当地馅饼”后通过保守校验，活动名称及时间保留。完整现状和原基线先备份到本机权限0600的 `/tmp/tripilot-b44ce2a5-version-repair-backup.json`。

在现有全局事务锁内复核没有活动任务、run/operation仍为同一已完成运行、基线及当前内容未变化，按原基线合并后追加版本2，并补齐 operation.result_version_id；恢复被旧代码重置的原行程创建时间。版本scope标记 `recovered_from_legacy_worker=true`；旧执行结果没有可靠替换映射，差异按真实新增/删除生成，不猜测替换。未重跑模型，未增加供应商调用。

只读验后确认：当前Trip完整快照与新版本一致；published_run_id、版本run_id及本次运行一致；operation.result_version_id等于当前版本 `08c8b782-3288-4251-86f5-f4db4592b7db`。旧 Worker 已退出，当前工作区 Worker 仍在。需刷新会话重新读取结果；未声称已观察用户浏览器画面。此处为针对已确认异常的一次性本地恢复，不增加通用版本恢复功能，未 commit。


## 交互补充：每轮完整方案保留

按用户最新要求，完整行程固定在产生该结果的助手回复内展示；再次全量生成及局部修改后，旧完整方案仍可查看，分别标记“历史方案”和“当前方案”。刷新后按不可变版本读取；读取失败可重试，不以最新内容代替历史。无变化、失败和取消不重复展示完整方案。

先补测试复现旧方案消失、旧基线缺少结果指针及活动回填覆盖结果身份，再实现：新增按版本读取的完整方案组件；运行列表查询兼容以run关联的历史基线；前端合并迟到活动记录时保留已知发布版本、修改信息及无变化状态。沿用既有权限、分页和版本接口，无新增迁移。没有不可变快照的更早数据无法还原历史完整内容，不伪造历史。

最终实际验证（2026-10-19，隔离副本、专用数据库、可控假LLM/MCP）：

- 前端 Vitest：34个文件，**301 passed**；覆盖历史版本读取、刷新、错误重试、迟到响应及无变化回复。
- 后端完整unit：**703 passed**；相关真实PostgreSQL集成（planning_activity、operations、versions）：**46 passed**。
- TypeScript `tsc --noEmit` exit 0；Next生产构建通过；前端lint为0错误、7条既有警告。修改的后端查询及集成测试Ruff E4/E7/E9/F通过。
- 相关浏览器3条主路径先通过；最终完整浏览器 **14 passed**，run `15a369174262`，包含全量再次生成、局部修改、排除地点、刷新历史、取消与切页恢复。证据及验证日志位于 `frontend/test-results/browser-e2e/15a369174262/`。
- 普通OpenSpec valid=true；严格校验仍有中文SHALL/MUST格式32条WARNING、0 ERROR，不声称严格通过。

测试未使用私人配置或覆盖工作区开发构建；专用测试资源在验证后清理。保留原Eval人工复核记录，未commit。
