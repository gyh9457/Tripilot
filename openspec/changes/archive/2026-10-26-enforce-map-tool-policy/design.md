## 1. 依据与现状

工作区初始 `git status --short` 为空。已阅读根、backend、frontend 的 AGENTS.md、openspec/config.yaml、agent-tool-use 与 llm-context-boundaries 主规范，以及归档 `2026-10-26-harden-llm-context-boundaries` 的 proposal/design/tasks/verification，并核实其实际代码。

前项实际交付包括：固定 system 规则；需求、Trip、摘要、知识及修复资料作为有来源的低优先级数据；非法历史角色过滤；地图降级沿用累计消息；工具结果配对；修复不重新查询地图。此次保留这些规则及日期、引用、局部范围校验。角色与标签不是执行授权。

当前事实：

- mcp_bridge 固定连接 `https://mcp.amap.com/mcp?key=…`。`_to_schemas` 只排除 maps_schema_；会话及桥接缓存直接返回旧列表。
- `McpSession.call_tool → execute_tool → _call_tool → ClientSession.call_tool` 是最终工具出站链。`_missing_required` 依赖动态缓存，缓存缺失时放行，未建立明确授权。
- `AmapMcpBridge.call_tool` 是兼容单次入口，目前先连接再调用，不主动获取契约。
- graph 的 `_parse_tool_arguments` 将坏 JSON/空值转换成 `{}`，且 JSON 数组可穿过返回注解；需保留解析失败语义。
- graph 工具循环只调用字符串接口，并用非空文本判成功；固定拒绝文本若直接返回，会被误计为地图成功。
- revision_planner 的 EvidenceSession 包装字符串接口采集证据，cover_image 以 `maps_text_search(keywords=poi_name)` 补查。二者也须执行策略，拒绝不能成为地图证据或图片来源。
- 当前测试有 `q`、任意 `tool`、空参数等宽松 fake。它们不是高德契约证据；正常路径 fixture 要改为合法参数，非法场景保留为拒绝测试。

## 2. 契约来源与方案选择

2026-10-26 只读检查高德官方文档 https://lbs.amap.com/api/mcp-server/gettingstarted ：官方指定 Streamable HTTP 端点与 npm 包 `@amap/amap-maps-mcp-server`。从官方 npm 包 0.0.8 的 `build/index.js` 读取工具定义，未安装或执行包、未使用凭据。公开包：https://registry.npmjs.org/@amap/amap-maps-mcp-server/-/amap-maps-mcp-server-0.0.8.tgz 。工具字段表见下一节，是该版本源定义的摘录；业务限制是本地新增约束，不冒充供应商上限。

公开 Node 包与实际托管服务可能不同，因此它只提供可审核的本地契约基线。运行时发现仅用于确认该工具存在且字段结构兼容，不能授予新权限。缺少必要契约时关闭该工具；先以 fake 验证兼容与漂移，再决定是否确需真实只读发现，真实验证需另行说明必要性，不默认发起收费 tools/call。

选择：小型静态工具表与按字段校验器，集中在基础设施 `map_tool_policy.py`，模型 schema 与执行验证从同一表生成。相比只验证动态 schema，这能阻止供应商或缓存放宽本地政策；相比通用策略引擎，改动小且可按真实工具审查。仅在 graph 加检查无法保护直接调用，故最终会话边界必须再次验证。

## 3. 允许工具与本地参数契约

所有参数根为对象，所有已开放字段均为字符串；不接受 null、布尔、数字、数组、嵌套对象或隐式类型转换。所有层禁止额外字段。必填字段必须存在；可选字段可省略，存在时也必须非空且满足约束。文本以 Python Unicode 字符数计量；空白字符串和控制字符拒绝，不通过 trim 后发送来掩盖错误。

| 工具 | 官方必填字段 | 官方可选字段 | Tripilot 约束与业务依据 |
| --- | --- | --- | --- |
| maps_text_search | keywords | city, types | keywords 1–100 字符，单个地点/短关键词，避免整段需求外发；city 1–64；types 1–100，最多 5 个以 `|` 分隔的非空分类，覆盖少量景点/餐饮类别 |
| maps_around_search | location | keywords, radius | location 单坐标；keywords 1–100；radius 为1–5位ASCII十进制整数字符串，1–50000 米，覆盖市内周边查询；不增加该工具没有的 types/city 字段 |
| maps_search_detail | id | 无 | 单个 POI id，1–64 ASCII 字母数字，禁止批量分隔符；不限定 B0 前缀/固定长度，避免凭经验误伤真实 ID |
| maps_geo | address | city | address 1–200，支持详细街道/建筑地址；city 1–64 |
| maps_weather | city | 无 | city 1–64，城市名称或 adcode；不把所有城市限制为六位代码 |
| maps_direction_driving | origin, destination | 无 | 各为一个坐标，单起终点路线 |
| maps_direction_walking | origin, destination | 无 | 同上；两点球面直线距离不得超过 100km |
| maps_bicycling | origin, destination | 无 | 同上；两点球面直线距离不得超过 500km |
| maps_direction_transit_integrated | origin, destination, city, cityd | 无 | 单起终点坐标，city/cityd 各 1–64；按官方 schema 即使同城也需要两字段 |

坐标：最多 48 字符，严格两个有限十进制数以 ASCII 逗号分隔，经度 [-180,180]、纬度 [-90,90]；禁止 NaN/Infinity、指数、多个点、URL 或任意尾随文本；小数精度不擅自四舍五入。100/500km 为官方路线描述支持的最大里程，直线距离只能提前排除必然超限的起终点，不能保证实际路网路线不超限，供应商失败仍按原逻辑处理。

city 64 字符给城市全名/自治州留余量；地址 200 与关键词 100 是旅行查询的保守业务上限，非对攻击文本的语义识别。每次 raw JSON 上限 8192 UTF-8 字节，dict 采用字段逐项类型/长度检查后才安全序列化复核同一上限；拒绝重复 JSON key、非标准常量、过深 JSON 与无法解析数据。不接受空 raw 字符串作空对象。不接收批量 ID、坐标、路线或地址；唯一多值分类上限 5。现有单地点查询不需要批量距离接口。

未授权：maps_ip_location（没有定位用户 IP 的业务调用依据）、maps_regeocode（当前业务需要从地点获得坐标，无反向行政区解析调用依据）、maps_distance（现有路线查询已提供通勤信息，无批量测距调用依据）、所有 maps_schema_* 及其他未列名工具。四种路线保留现有交通规划能力，搜索/详情供修改证据与封面使用，天气供旅行日期安排；不按供应商当前数量扩大集合。

详情 ID 的来源提示继续保留，但本次不增加跨调用 POI 来源账本；形状合法的虚构 ID 可能出站并返回空结果。修正 prompts 中 maps_geo 可获取 POI id 的不准确表述：官方 geo 返回坐标，不保证 POI id，详情 ID 应来自搜索/周边结果。

## 4. 单一策略与发现、缓存

静态表同时生成受限的模型工具定义（固定描述、required、长度/范围、additionalProperties=false）和本地验证器。坐标及路线跨字段约束仍由本地检查强制，不能只依赖模型 JSON schema。

供应商发现的 schema 不能直接进入模型上下文。将供应商同名工具的参数根类型、属性类型、required 与本地基线核对：本地允许字段必须存在且类型兼容；供应商新增必填、字段删除/类型改变、同名重复或不支持的结构使该工具不可用。新增可选字段不开放，供应商删除 required 不放宽本地 required；描述变化不影响授权。仅接受可理解的简单字段契约，对无法解释的组合/引用约束拒绝，避免假装验证了未知语义。仅支持本次字段实际需要的 type、required、additionalProperties、minLength/maxLength、enum 的更严格约束，取交集并在执行时验证；出现其他无法解释的约束则关闭该工具，交集为空同样关闭，不扩展成通用 schema 引擎。

缓存保存经过审核的发现信息，命中时重新与当前静态表投影、校验，返回新副本，不信任可变缓存内容为授权。缓存未命中或必要契约缺失不得走“跳过验证”分支；直接兼容调用在本地授权/参数预检通过后才连接、获取列表，之后再次验证可用性与参数。发现结果为空则沿用无地图业务降级。无需新缓存服务或通用 schema 执行引擎。

授权依据是静态表；实际可用集合为静态授权与兼容发现的交集。执行时重新验证，不能以“刚展示过工具”“已缓存”或模型返回名称作为授权。

## 5. 入口与出站顺序

- graph 接收原始 arguments，先通过共用解析/校验；不再坏 JSON 转 `{}`，不自动字符串化。对原始合法参数沿用脱敏，再复验实际将出站的参数，避免脱敏替换生成非法 id/坐标。消息回放仍用现有脱敏，不把错误输入升权。
- McpSession.execute_tool 和 call_tool 均落到同一受控执行核心；包括可直接触达的 `_call_tool`，验证应在其内部、重试循环之前。复制已验证的平坦参数后执行，避免等待期间被可变对象篡改。
- AmapMcpBridge.call_tool 先本地预检，拒绝时不调用 open_session；预检通过后按既有 external_permit、超时与初始化建连，必要时获取契约，再进会话最终检查。
- EvidenceSession 增加结构化执行结果透传，仅对实际出站且成功的文本采集证据；字符串兼容入口仍委托同一核心。封面补查对策略拒绝停止该次补查，按原无图规则继续，不将拒绝内容解析为图片。
- 最终 tools/call 前顺序：取消检查 → 本地授权/解析与参数校验 → 发现契约与参数交集校验 → 原有令牌桶/取消检查/调用超时及限流重试。拒绝不获取速率令牌、不进入供应商重试、不记录供应商成功或发布 running 活动。

`requested` 仅在实际进入 ClientSession.call_tool 时为 true，不能像当前代码在 activity emit 之前置位；它指“已尝试工具出站”，不保证供应商收到。已有会话的发现/初始化网络流量与 tools/call 分开描述；会话拒绝的保证是工具请求零次，兼容入口本地可判定的拒绝保证连接也零次。

## 6. 结果、恢复与取消

扩展现有 ToolExecutionResult，保持 text/requested/category/subject/count，新增明确 status 与有限 reason_code；在 domain/interfaces/mcp.py 定义不依赖框架的结果与 provider 契约，基础设施复用，避免 graph 使用 getattr 探测后退回未经保护的旧 provider。字符串 call_tool 保留作兼容薄封装；所有生产调用统一受控。实际字段迁移只触及使用方，不重构 Agent。

| 情况 | status / requested | 模型收到 | 控制流 |
| --- | --- | --- | --- |
| 名称不在授权表 | policy_rejected / false | `地图工具请求被拒绝（tool_not_allowed），请使用已提供的工具。` | 原预算内可改正，不触发地图故障降级 |
| 工具无兼容契约 | policy_rejected / false | `地图工具请求被拒绝（contract_unavailable），请使用其他可用工具或依据已有信息继续。` | 同上 |
| 参数不合法 | invalid_arguments / false | `地图工具参数无效（固定原因码），请按工具参数说明修正。` | 不回显参数或异常详情，可修正 |
| 供应商超时/错误/空结果/限流耗尽 | 原有失败/空状态 / true | 沿用空结果与恢复行为 | 原限流重试、超时和熔断 |
| 取消/准入失败 | 异常传播 | 不伪造成功结果 | 不进入纯模型兜底，不新增调用 |
| 成功 | success / true | 脱敏后的工具文本 | 可作为地图证据 |

有限原因码：tool_not_allowed、contract_unavailable、invalid_json、arguments_not_object、missing_required、invalid_type、null_value、empty_value、too_long、out_of_range、extra_field、invalid_format。重复 key/非标准常量归 invalid_json，批量过量归 out_of_range；不以字段名、攻击内容或异常字符串生成原因。多错误按上述固定检测顺序返回一个原因，不返回完整校验异常。

graph 为每个调用（含拒绝）保留原 tool_call_id 的 tool 消息，不中断同轮其他合法调用。非空拒绝文本不得增加 got_result、不得解析为地图证据。为允许一次合法修正，拒绝轮不计供应商连续失败；仍消耗原 MAX_TOOL_STEPS，无新增模型重试预算。若连续失败计数已有值，纯拒绝轮保持其值；有实际失败但无成功的混合轮按原失败计数，有成功则清零。预算耗尽时按既有终止行为收尾，必要时固定提示“工具请求未获有效证据”，不得声称地图服务故障或已验证事实。供应商连续失败的纯模型收尾仍保留累计消息与配对。

取消优先于执行，PlanningAdmissionError/CancelledError 不包装为参数错误、供应商失败或 _McpToolError；原有跨任务隔离、连接清理、容量租约、计量、配额均保留。

## 7. 观测与兼容影响

复用现有 mcp.call_tool span、logger、record_mcp_result；增加 status/reason_code/requested 固定字段，不新增监控平台。指标标签只用固定状态和原因；工具标签使用授权名或 `unknown`，不将任意攻击名称做高基数维度。日志/追踪中已授权工具可记录原名，未知名称统一记 unknown；不记录原始未知工具名、完整参数、schema 正文、供应商错误体或凭据。拒绝仍可计一次本地尝试，但与实际出站计数明确区分。业务公开活动只对实际请求产生 running/succeeded/failed，不公开恶意内容。

兼容收紧：非白名单工具不再可用；q 不作为 keywords 别名；数值 radius 不自动转字符串；多余字段、空可选值与宽松 fake 均会拒绝；只实现旧字符串 provider 的测试替身需更新结构化接口。HTTP API/存储不变。脱敏可能使输入失效，此时拒绝且不发送原值，允许模型重新给出合法公共地点参数。

## 8. 验证计划与风险

使用 fake ClientSession 计数证明底层 tools/call 为零；模型“表示拒绝”不能作为通过标准。

| 层 | 必要场景与证据 |
| --- | --- |
| 策略表 | 9 个工具合法最小/完整参数，省略可选、Unicode；全部字段缺失/类型/null/空白/额外；坐标边界、NaN/Infinity/批量、半径与距离边界、文本及字节边界 |
| 解析 | 坏 JSON、数组/标量/null、空串、重复 key、深嵌套、非标准常量、dict 非字符串键；底层请求零次 |
| 发现/缓存 | 供应商新增任意工具/深链、缓存污染、同名重复、宽松 schema、不兼容/缺失契约；模型列表与执行策略一致 |
| 所有入口 | 会话 call/execute/内部核心、bridge 兼容、graph、EvidenceSession、封面补查；记录底层零调用、零重试，bridge 本地拒绝零连接 |
| 工具循环 | 同轮合法与非法、拒绝后合法修正、连续拒绝预算终止、tool_call_id 配对、非空拒绝不计成功或故障 |
| 既有控制 | 超时、限流重试/耗尽、取消、容量租约释放与抢占、无 key/无工具降级、局部修改证据、封面无图、上下文和修复回归 |
| 观测 | 固定码/requested、取消状态、未知名归一化；攻击哨兵/凭据不在日志、span、公开活动 |

实施时先新增失败回归，再实现并运行相关测试：backend 目录 `uv run pytest tests/unit/infrastructure/test_mcp_bridge.py tests/unit/infrastructure/test_graph_tool_loop.py tests/unit/infrastructure/test_revision_planner.py tests/unit/infrastructure/test_cover_image.py tests/unit/infrastructure/test_context_boundaries.py --tb=short`；按实际文件补充容量/取消、graph_final_acceptance、planning_knowledge 与应用层回归，再运行 `uv run pytest tests/unit/ --tb=short`。运行 Ruff/BasedPyright，已有失败与只读 HEAD 基线比较，不清理无关问题。OpenSpec 校验命令与实际结果写入交付记录。

剩余风险：契约漂移会减少可用工具；本地长度/ID 格式边界需通过真实合法样例逐步校准但不得自动放宽。合法短文本仍可能包含注入；合法 POI id 不保证真实存在；模型可生成错误旅行建议，供应商结果仍是低优先级证据。跨进程总 QPS 沿用部署限制。本次验证工具出站控制，不验证真实模型抵御注入，也不证明托管服务与公开包完全相同。

## 9. 本轮设计验证记录

- OpenSpec CLI 使用 `/Users/guoyanhao/Desktop/AI/Tripilot/node_modules/.bin/openspec`，版本 1.11.0，符合仓库依赖要求。
- `openspec validate enforce-map-tool-policy`：退出 0，valid。首次发现 MODIFIED 遗漏原场景名称，已保留并更新“仅加载规划类工具”场景后复验通过。
- `openspec validate enforce-map-tool-policy --strict`：退出 1，仅 4 条中文需求未含 SHALL/MUST 的 warning，无 error；按 openspec/config.yaml 保留中文，不为英文 lint 修改契约。
- `openspec show enforce-map-tool-policy --json --deltas-only`：退出 0，识别 4 项 delta（3 新增、1 修改）；最终稿再次解析核对。
- `git diff --check` 及新增文件逐个 `git diff --no-index --check /dev/null <file>`：通过。
- 官方 npm 包 0.0.8 tarball SHA-256：`a9a639dbd60978f4a81f6830860522faa29306b56e06947a2013ba93586ed0e2`。网络读取仅获取公开元数据与包文件，未执行包代码；沙箱首次读取受本机代理/DNS 限制，经网络权限检查后完成。
- 本轮只增加此 change 的文档，未改实现或测试、未运行后端测试、未访问真实模型或地图工具服务，未执行 git commit。白名单和参数约束是待 review 的设计，尚未成为运行时保证。


## 10. 实施完成记录

用户批准设计并要求执行后已完成实现与验证，详见 [verification.md](verification.md)。实际沿用小型静态策略表；供应商枚举与本地完整字段约束、脱敏后值求交，步行/骑行起终点均为枚举时检查至少存在一个合法距离组合。bridge与会话均提供结构化执行接口，字符串兼容接口统一委托；所有生产调用不退回旧provider探测。

graph只在累计消息回放中以固定null表示非法参数，执行校验仍接收原始raw，拒绝结果保留tool_call_id。此处理避免回放非法嵌套对象及完整攻击载荷，不是将非法参数转换为可执行空对象。为保持既有离线验证能力，适配了评估器和本机fake MCP的契约及结构化结果；未增加攻击评估平台。

最终单元1448 passed（含247个新增策略场景）；静态检查与HEAD基线比较无新增诊断。OpenSpec普通校验valid，strict仅4条仓库允许忽略的中文英文lint警告。未真实调用供应商；首次实施交付时未git commit，用户后续授权的归档与分类提交见verification.md；详细命令、兼容影响与剩余风险见验证记录。
