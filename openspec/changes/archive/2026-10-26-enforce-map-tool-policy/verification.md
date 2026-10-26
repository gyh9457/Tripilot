# 实施与验证记录（2026-10-26）

## 交付与执行边界

在用户确认设计并要求开始执行后实施。初始 worktree 为宿主管理的 detached HEAD，只有本 change 的未跟踪设计资料；保留这些资料，没有创建提交、切换分支或操作其他 checkout。

`map_tool_policy.py` 保存明确授权与九个扁平字符串契约。模型定义、动态发现/缓存投影及最终执行使用同一策略。所有会话 call_tool/execute_tool/内部执行核心、bridge 的结构化/字符串兼容入口均受控；graph 检查本轮展示集合后仍由最终会话再次验证。局部修改 EvidenceSession 透传结构化状态，封面补查只消费真实出站的成功结果。旧评估 fixture 和本机 SDK fake 契约适配了新接口，没有增加真实模型攻击评估。

参数原值先验证，脱敏后再验证实际将发送的副本；坏 JSON 不转为空对象，非法字段不删除、类型不转换。graph 仅在消息回放中用固定 `null` 表示非法参数，执行始终检查原始 raw；保留 tool_call_id，避免回放深层非法对象或完整攻击内容。拒绝保留原工具步数预算，可合法修正，不进入供应商重试、不取速率令牌、不计成功证据、不触发地图故障熔断。已有真实失败计数不被纯拒绝轮清零。

沿用原连接/单次超时、external_permit、取消、令牌桶和限流重试。取消观测覆盖令牌等待、实际请求、退避和准入拒绝；requested 表示已尝试进入工具出站，不代表供应商实际收到。初始化和工具发现网络流量与 tools/call 分开解释；bridge 本地可判定的拒绝在建连和容量申请前完成。

## 允许工具及约束

| 允许工具 | 字段和本地约束 |
| --- | --- |
| maps_text_search | 必填 keywords 1–100；可选 city 1–64、types 1–100 且最多5个非空分类 |
| maps_around_search | 必填 location 单坐标；可选 keywords 1–100、radius 1–5位ASCII十进制数字字符串且值1–50000米 |
| maps_search_detail | 必填单个 id，1–64 ASCII字母数字 |
| maps_geo | 必填 address 1–200；可选 city 1–64 |
| maps_weather | 必填 city 1–64，支持城市名或 adcode |
| maps_direction_driving | 必填 origin、destination，单起终点 |
| maps_direction_walking | 同上，直线距离最多100km，实际路线仍由供应商决定 |
| maps_bicycling | 同上，直线距离最多500km，实际路线仍由供应商决定 |
| maps_direction_transit_integrated | 必填 origin、destination、city、cityd；城市各1–64，同城也须两字段 |

全部字段为非空字符串，禁止 null、错误类型、控制字符与额外字段。坐标最多48字符，两个有限十进制数，经度[-180,180]、纬度[-90,90]；禁止批量、指数、NaN/Infinity。raw JSON最多8192 UTF-8字节，拒绝重复key及非标准常量。原始dict先按字段限制再安全序列化复核大小。文本限制是旅行短查询的业务边界，不是攻击语义检测。阈值依据见 design §3。

IP定位、逆地理编码、批量测距、深链以及其他未列名工具均不授权。动态契约只能收紧；缺失/不兼容或无法理解的必要契约关闭工具。字段枚举按完整本地约束和脱敏后值求交；受距离约束路线两端都有枚举时，至少存在一个合法组合才开放。

固定拒绝原因在 domain 的 ToolRejectionReason 中声明；结果区分 policy_rejected、invalid_arguments、provider_failure、success，取消沿用异常语义。观测复用现有logger/span/指标，记录固定原因及requested；未知工具名归一化为unknown，拒绝不记录完整参数、凭据或敏感正文。

## 先失败验证与独立审查

- 初始新增125个策略场景全部失败，观察到未授权/非法参数缺少确定性拒绝及结果状态。
- 接线测试先复现未展示工具仍可调用、EvidenceSession缺少结构化接口；随后验证合法修正、重复拒绝预算、混合调用及协议配对。
- 取消在令牌等待及退避阶段先复现漏记观测；非法嵌套对象先复现回放递归错误。均修复并验证。
- 独立只读审查发现枚举与本地完整约束交集的P2问题，包含路线跨字段无解组合；新增失败回归后修复。额外复现additionalProperties=0/1误当布尔值，已严格拒绝。复审确认反馈闭环，无新增实质问题，独立策略测试247 passed。
- 所有安全断言针对真实策略/会话边界，fake/mock只替换外部供应商或模型。底层tools/call次数、令牌获取、指标和消息配对是验证依据，模型“表示拒绝”不是通过标准。

## 实际命令与结果

以下后端命令均在 backend 目录执行，测试环境自带的 external_call_guard 保持开启。测试依赖通过 `uv sync --extra dev --offline` 从本机锁定缓存安装；初次沙箱访问uv缓存失败，权限检查后安装成功。未改pyproject.toml或uv.lock。

最终全量命令：

```sh
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  -u http_proxy -u https_proxy -u all_proxy \
  .venv/bin/python -m pytest -q tests/unit/ --tb=short
```

结果：退出0，**1448 passed**，44.29秒，1条既有Alembic配置弃用警告。包含247个新增策略场景、前项上下文信任回归、正常搜索/详情/路线、有限修正、工具消息配对、超时、限流、取消、容量释放、局部修改、封面及现有评估器测试。

本机真实MCP SDK协议测试只连接临时回环fake服务，增加断言确认发现契约可通过本地策略。没有真实地图、LLM或embedding请求。主机SOCKS代理影响HTTP客户端构造，因此移除了六个代理变量；部分测试需要回环端口，在权限检查后执行。首次全量暴露旧mock/评估fixture接口不兼容，修正后最终全量通过。

| 实际检查 | 结果 |
| --- | --- |
| `.venv/bin/ruff check src tests --output-format json` | 退出1，238项；HEAD只读基线243项，按相对路径/规则/消息比较，新增0、减少5 |
| `.venv/bin/basedpyright --outputjson` | 退出1，477项错误；HEAD只读基线482项，按相对路径/规则/消息比较，新增0、减少5 |
| `.venv/bin/ruff check evals/planning/runner.py evals/planning/revisions.py --output-format concise` | 退出0，all checks passed |
| `openspec validate enforce-map-tool-policy` | 退出0，valid |
| `openspec validate enforce-map-tool-policy --strict` | 退出1，仅4条中文需求缺少英文SHALL/MUST的warning，无error；按仓库config忽略 |
| `openspec show enforce-map-tool-policy --json --deltas-only` | 退出0，4项delta：3新增、1修改 |
| `git diff --check`及新增文件逐项空白检查 | 无诊断 |

OpenSpec可执行文件：`/Users/guoyanhao/Desktop/AI/Tripilot/node_modules/.bin/openspec`，1.11.0。静态检查只读基线从HEAD `4760074dd7d9cd1779f121f62d9878c979027331` 导出到临时目录，复用同一venv与工具版本；未清理无关既有诊断。

## 兼容性、风险和未验证项

- 过去非深链默认开放的能力现在收紧为九个工具；q别名、数值radius、空可选值、多余字段、超限文本和批量参数不再被接受。字符串调用接口保留；自定义provider和测试替身须提供结构化execute_tool。公共HTTP API、数据库和前端格式不变。
- 缓存/公开Node包不能证明托管端契约完全一致；供应商漂移或未知schema可能使工具关闭，按既有无地图规则继续。未向真实托管服务发起发现或收费工具请求，未验证线上契约一致性。
- 未运行数据库集成/API全套、前端构建或真实模型攻击评估；本次没有持久化、API或前端改动，后端所有单元与本机SDK协议已验证。
- 合法短参数仍可能含注入文字；合法形状的虚构POI id仍可能出站并返回空结果；此变更不建立POI来源账本，不保证地图事实或模型旅行建议正确。前项的来源权限、日期、引用、范围与有限修复规则继续生效。
- 验证证明的是**未授权工具和非法参数被服务端阻止**，不是模型已抵御注入或实现完整防注入。跨进程总QPS仍沿用部署侧限制。
- 首次实施交付时保留实现、测试和设计资料，未git commit、未推送、未归档change；后续授权操作见下节。

## 归档与分类提交

用户随后明确授权归档、分类提交并合并到本地main。执行 `openspec archive enforce-map-tool-policy --yes` 成功，归档为 `2026-10-26-enforce-map-tool-policy`，主规范同步新增3项、修改1项需求。`openspec validate --specs` 返回28 passed、0 failed；`git diff --check` 通过。

提交前再次执行上述完整unit命令：退出0，1448 passed，1条既有Alembic警告，34.97秒。分类提交为：实现 `4d6b6ba`（fix）、测试及评估fixture适配 `8011e50`（test），归档设计/验证及主规范作为docs单独提交。集成目标是本地main，不推送远端；最终提交身份与合并结果以Git历史和本轮交付报告为准。
