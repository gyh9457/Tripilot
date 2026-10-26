# 实施验证记录（2026-10-26）

## 改动与边界

- prompts.py 共用固定信任声明，结构化需求、摘要和 Trip 参数改为带来源的 user 数据；对直接构造的上下文再次脱敏并过滤非法历史角色。
- requirement_parser.py 的独立/会话解析均使用同一消息构造路径，保留原有不同解析失败行为、合并和最新 intent/action 规则。
- graph.py 的无 context 降级不再重建两条消息，继续发送累计消息，修复后返回实际累计轨迹。既有工具异常配对、有限重试、日期与知识校验保持生效。
- knowledge.py 将固定使用规则与动态正文、引用索引分离；固定规则由完整生成和局部修改共用，动态内容保持低优先级。
- revision_planner.py 复用声明及数据封装，脱敏修复候选/错误，限定地图异常兜底范围，避免模型错误被当作地图故障额外请求。
- 没有变更 application/domain 上下文预算、API、数据库契约、工具参数策略或 client 的计量/准入逻辑。未执行 git commit。

## 环境准备与先失败验证

`uv sync --extra dev` 在 backend 目录安装锁定依赖成功。原共享环境缺少 lunar_python；默认沙箱不能访问 uv 缓存，安装通过授权执行后完成。未修改 pyproject.toml 或 uv.lock。

实现前相关 8 个测试文件：286 passed。新增边界测试首次运行：32 failed、2 passed；失败复现高优先级数据、非法角色、直接上下文脱敏及不一致调用路径。后续加入知识规则与数据分离断言，观察其先失败后通过。新增测试最终共有 56 个场景。

全量首跑另受主机 SOCKS 代理及回环端口沙箱限制影响。最终测试移除六个 HTTP/HTTPS/ALL_PROXY 大小写环境变量并允许本地回环端口；测试自带的外部调用 guard 保持开启。没有真实 LLM、embedding 或地图供应商请求。

## 最终命令与结果

以下测试在 backend 目录执行。`env -u ...` 表示实际使用的前缀：

```sh
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  -u http_proxy -u https_proxy -u all_proxy
```

| 实际命令（前缀见说明） | 结果 |
| --- | --- |
| `.venv/bin/python -m pytest -q tests/unit/ --tb=short`（使用上述 env 前缀） | 退出 0，1201 passed，1 条既有 Alembic 弃用警告，31.80 秒 |
| 下列相关测试命令 | 退出 0，349 passed，2.22 秒 |
| 下列隔离数据库/API 命令（使用上述 env 前缀及专用测试连接） | 退出 0，43 passed，45 条现有 HTTPX cookies 弃用警告，22.83 秒 |

相关测试实际命令：

```sh
.venv/bin/python -m pytest -q \
  tests/unit/infrastructure/test_context_boundaries.py \
  tests/unit/infrastructure/test_requirement_parser.py \
  tests/unit/infrastructure/test_graph_tool_loop.py \
  tests/unit/infrastructure/test_graph_final_acceptance.py \
  tests/unit/infrastructure/test_planning_knowledge.py \
  tests/unit/infrastructure/test_revision_planner.py \
  tests/unit/infrastructure/test_dev_quality_repair.py \
  tests/unit/application/test_planning_context.py \
  tests/unit/application/test_llm_planner.py \
  tests/unit/application/test_requirement_use_cases.py --tb=short
```

集成/API 测试使用本次独立容器：`tripilot-context-boundaries-pg`（pgvector:0.8.2-pg16、回环 55472）和 `tripilot-context-boundaries-redis`（redis:7-alpine、回环 56392、库 15）。没有访问现有应用数据库/Redis。首次 API 收集缺少专用 Redis 设置，补齐后以下完整命令通过：

```sh
env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY \
  -u http_proxy -u https_proxy -u all_proxy \
  DATABASE_URL_TEST=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55472/tripilot_test \
  KNOWLEDGE_DATABASE_URL=postgresql+asyncpg://tripilot:tripilot@127.0.0.1:55472/tripilot_test \
  REDIS_URL_TEST=redis://127.0.0.1:56392/15 \
  .venv/bin/python -m pytest -q \
  tests/integration/test_travel_knowledge.py \
  tests/integration/test_conversation_use_cases.py \
  tests/integration/test_trip_repository.py \
  tests/e2e/test_trip_routes.py \
  tests/e2e/test_conversation_turn_routes.py --tb=short
```

## 静态检查与 OpenSpec

- `.venv/bin/ruff check src tests --output-format json`：退出 1，243 项诊断；对从当前 HEAD 导出的只读基线执行同样命令也是 243 项。按相对路径、规则及消息比较，新增 0。
- `.venv/bin/basedpyright --outputjson`：退出 1，482 项错误；HEAD 基线 483 项。按相对路径和消息比较，新增 0。本次未清理无关的既有静态检查问题。
- `/Users/guoyanhao/Desktop/AI/Tripilot/node_modules/.bin/openspec --version`：1.11.0，符合项目声明。
- 同一可执行文件运行 `validate harden-llm-context-boundaries`：退出 0，valid。
- 运行 `validate harden-llm-context-boundaries --strict`：退出 1，仅 6 条中文需求未含 SHALL/MUST 的警告；按 openspec/config.yaml 忽略，不插入英文措辞。
- `git diff --check` 与新增文件的 `git diff --no-index --check /dev/null <file>`：通过。
- 独立只读审查未发现确认的新增缺陷；根据其覆盖建议补充了局部修改在首次模型、工具回填、空结果熔断及关闭异常阶段的模型错误/取消/准入拒绝测试。

## 未验证项、风险与后续接口

没有执行真实模型攻击评估、前端构建或全部后端集成测试。此次为后端消息构造改动，已执行受影响的集成/API 路径；模拟模型仅证明角色、来源、消息协议和控制流，不能证明模型实际遵守合并规则或抵御注入。

角色和来源标签属于纵深防御，不是不可绕过的安全隔离。消息角色变更可能影响真实模型的需求合并及生成表现，仍需后续真实模型样例评估。原有上下文裁剪限制保持不变。工具执行白名单与参数校验仍可在 mcp_bridge 执行边界另行实施，本次没有引入检测模型、通用安全框架或真实模型攻击评估平台。

## 归档与集成

用户明确授权归档、提交和合并到 main 后，运行 `openspec archive harden-llm-context-boundaries --yes` 成功，归档为 `2026-10-26-harden-llm-context-boundaries`，同步新增 4 项、修改 2 项主规范需求。随后 `openspec validate --specs` 返回 28 passed、0 failed。提交和合并身份以 Git 历史为准。
