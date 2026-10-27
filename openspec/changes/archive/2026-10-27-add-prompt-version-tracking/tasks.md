## 1. 固定组合身份

- [x] 1.1 在 `backend/tests/unit/infrastructure/test_prompt_versions.py` 添加指纹契约测试：跨输入稳定、字典顺序稳定、指令/Schema/组装函数变化敏感，以及知识开关隔离；先确认测试失败。
- [x] 1.2 在 `backend/src/infrastructure/llm/prompt_versions.py` 实现规范化清单、源码组件摘要和安全身份数据；从现有常量与构建函数取得定义，启动缓存，不复制指令正文。
- [x] 1.3 对 `prompts.py`、`revision_planner.py`、`graph.py` 和 `knowledge.py` 做必要的固定指令及格式函数提取；用受控输入逐条比较提取前后的完整消息、角色与 Schema 文本。
- [x] 1.4 验证动态敏感内容不进入摘要、缺失源码产生明确不可用状态，并运行 `cd backend && uv run pytest tests/unit/infrastructure/test_prompt_versions.py`。

## 2. 运行追踪与发布代码身份

- [x] 2.1 在 `backend/tests/unit/infrastructure/test_observability.py` 及新增调用身份测试中覆盖三个用途、工具续轮、修复、降级、超时、取消及未追踪兼容调用，先确认新增断言失败。
- [x] 2.2 为 `client.py` 的调用接口增加可选身份参数；接入 `requirement_parser.py`、`graph.py`、`revision_planner.py` 的每条调用路径，在外部请求前附加 span 属性并计算实际工具 Schema 摘要。
- [x] 2.3 接入现有 OpenTelemetry resource 的 `service.version`，检查 `backend/src/infrastructure/observability/` 与 `deploy/` 的实际初始化和构建入口，确保 API/Worker 从同一构建身份取值，开发环境未知值明确标记。
- [x] 2.4 测试追踪参数不传给供应商、属性无动态正文、无新增指纹指标标签、观测故障不影响业务；验证模型与生成参数可关联。

## 3. 评测报告和历史兼容

- [x] 3.1 扩展 `backend/tests/unit/evals/test_planning_eval.py`、`test_travel_knowledge_eval.py`、`test_prompt_injection_eval.py`，覆盖统一字段、实际调用关联、并发隔离、中断记录、mock 执行模式及历史字段缺失，先确认新增断言失败。
- [x] 3.2 在三个评测 runner 接入共用定义身份和作用域调用收集：`backend/evals/planning/runner.py`、`travel_knowledge/runner.py`、`prompt_injection/model_runner.py`；同步各自 JSON/Markdown 报告输出，保留既有追溯字段。
- [x] 3.3 在 `backend/evals/planning/reports.py` 增加独立的 `same/changed/unknown` 提示词差异输出，不改变既有比较准入与评分口径；验证旧报告可读、不回写历史文件。
- [x] 3.4 验证知识与工具配置差异能独立定位；契约/mock 模式不冒充真实模型证据；离线运行不产生模型费用。

## 4. 回归与交付说明

- [x] 4.1 运行 `cd backend && uv run pytest tests/unit/infrastructure/ tests/unit/evals/ tests/unit/application/test_llm_planner.py`，根据失败定位必要回归，不修改无关行为。
- [x] 4.2 更新三个评测 README 与 `docs/operations/single-host-deployment.md`，说明身份字段、发布代码映射、源码打包要求、未知状态、采样限制和按代码镜像回滚方式。
- [x] 4.3 添加本 change 的 `verification.md`，记录实际执行命令、结果和验证边界；使用本地受控调用验证，不将其写为真实模型或生产环境验收。
- [x] 4.4 执行 `npx --no-install openspec validate add-prompt-version-tracking --strict`，核对需求覆盖并提交用户 review；Git commit 前等待用户明确同意。
