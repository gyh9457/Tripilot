# Eval v1 执行记录

已实现 8 个固定合成案例、案例预校验、契约层和真实模型层入口、分维度评分、逐案例报告落盘、人工复核模板及基线冻结/比较。复用现有会话轮次、需求解析和生成图；业务代码未修改。

契约层已通过所有 34 项自动检查，4 项语义检查仍使用人工复核状态；这些脚本化结果只证明编排和评分行为，不称为模型质量基线。空结果 MCP 案例实际执行两次查询后进入既有熔断路径。

真实模型尝试于 2026-10-09 使用既有配置的 `qwen3.8-omni-flash`，温度 0.7、单次请求超时配置 120 秒。运行命令为：

```bash
python -m evals.planning.run run --mode model --env-file /path/to/existing/backend/.env --output evals/planning/runs/2026-10-09-initial/initial-run.json
```

首个案例期间出现模型调用异常，生成图进入纯模型兜底；随后运行进入第二个案例，模型请求继续长时间未完成。停止本次运行以避免继续消耗，没有取得完整质量报告或人工复核结论，因此没有写入或冻结 `baseline.json`，任务 4.2 保持未完成。运行中暴露的中断结果丢失风险已通过逐案例落盘解决，并用中断快照测试验证不能冻结或直接比较。

额外的模型端点连通性检查因自动审批超时未执行；该超时不说明端点是否安全或可达。此项诊断不影响本地契约层与评分器验证。

## 延长等待后的真实模型运行

按用户要求重新运行，新增评测参数 `--request-timeout`，本次设为 900 秒；该值只作用于评测调用并写入报告，不修改业务客户端。每次模型调用显示等待及返回耗时。

```bash
python -m evals.planning.run run --mode model --request-timeout 900 --env-file /path/to/existing/backend/.env --output evals/planning/runs/2026-10-09-initial/initial-run.json
```

本次于 2026-10-09 09:57:43 至 10:23:25（Asia/Shanghai）完成全部 8 个案例，总耗时约 **25 分 42 秒**。模型为 `openai/qwen3.8-omni-flash`，温度 0.7。多次生成请求耗时超过原来的 120 秒上限，最长约 222 秒；延长等待后全部完成。结果为 **34 项自动检查通过，4 项待人工复核，0 项失败、执行错误或未触发路径**。MCP 空结果案例实际调用工具 8 次，故障路径检查通过。

结果保存在 `backend/evals/planning/runs/2026-10-09-initial/initial-run.json` 与 `initial-run.md`；`initial-run.reviews.json` 中四项复核保持未填写：老人休息安排、低预算、室内修改与保留程度、换酒店与景点保留程度。运行说明和复核步骤见 `backend/evals/planning/README.md`。正式 `baseline.json` 尚未冻结，任务 4.2 剩余人工复核及冻结步骤；不能将自动检查全部通过等同于全部质量项通过。

本轮验证：后端单元测试全量 **215 passed**，其中新增评测测试 **34 passed**；新增文件 Ruff 与 BasedPyright 检查通过；OpenSpec 普通校验通过。严格校验只报告仓库已明确可忽略的中文需求英文 RFC 2119 警告。契约层 CLI 完整运行与同口径报告比较均成功，报告位于 `/tmp/tripilot-eval-contract.json`。独立代码审查发现的四项问题已修复并通过复现测试及复查。

## 人工复核完成

用户确认 4 项待复核结果均无问题，已将 `initial-run.reviews.json` 的四项结论填写为 `pass`，理由标明来自用户人工审核。通过 `review` 命令生成 `initial-run-reviewed.json` 与 `initial-run-reviewed.md`，共 38 项通过，无待复核项。原始 `initial-run.json` 保留自动评测时的状态。正式基线尚未冻结。

## 报告目录整理

固定案例保留在 `backend/evals/planning/v1/cases.json`；首次运行、用户复核记录和复核后报告统一移至 `backend/evals/planning/runs/2026-10-09-initial/`。删除内容为 `[]` 的复核后待复核表，其他报告内容不变。`v1/baseline.json` 仍待正式冻结后生成。

## 复核表输出修正

待复核项仍会阻止冻结。修正共用报告输出函数：只有存在待复核项时才生成 `.reviews.json`，无待复核项时移除同名旧复核表；复核完成报告和正式基线仅输出 JSON 与 Markdown。新增回归测试先复现旧行为失败，再验证待复核拒绝冻结、覆盖旧复核表与首次输出均正确；评测测试 35 passed，相关文件 Ruff 检查通过。本次未冻结实际基线。

## 正式基线冻结

按用户要求执行：

```bash
python -m evals.planning.run freeze evals/planning/runs/2026-10-09-initial/initial-run-reviewed.json --output evals/planning/v1/baseline.json
```

命令成功，生成 `v1/baseline.json` 与 `v1/baseline.md`，没有生成空复核表。核对基线包含全部 8 个案例、38 项通过结论，原始运行元数据及复核记录完整保留，并新增冻结时间 `2026-10-09T08:51:51.115162+00:00`。任务 4.2 已完成。本次仅处理已有报告，没有重新调用模型；未提交 Git。

## 归档与合并前验证

用户授权归档、分类提交及合并至本地 `main`。change 已归档至 `openspec/changes/archive/2026-10-09-planning-eval-v1/`，新增正式规范 `openspec/specs/planning-evaluation/spec.md`。最终后端单元测试 216 passed，其中评测测试 35 项；Ruff、BasedPyright 均通过，OpenSpec 全部 13 项校验通过。
