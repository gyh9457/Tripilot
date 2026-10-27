# Prompt 版本追踪验证记录

日期：2026-10-27。

## 实现与验收覆盖

| 行为契约 | 实现与证据 |
|---|---|
| 稳定身份与变更敏感性 | `prompt_versions.py` 提供三个用途、五个知识开关组合；测试覆盖指令、Schema、完整组装调用者、日期格式、脱敏规则、引用索引依赖、源码缺失及工具定义规范化 |
| 保持业务消息 | 提取固定系统指令与局部修改数据/反馈格式；与原提交的系统指令、角色消息做字节比较，受控消息与既有规划回归通过 |
| 调用关联与安全 | `prompt_tracking.py` 与 `client._request` 在实际供应商调用前记录身份；测试覆盖失败、取消、工具续轮、修复、熔断、未知身份、无正文泄露及观测属性写入失败 |
| 实际参数与预算边界 | 注入评测预算拒绝不产生虚假已执行记录；记录最终 timeout、temperature、max_tokens，追踪元数据不转发供应商；Kimi 固定采样策略保持不变 |
| 评测与历史兼容 | 三套评测共享安全清单，按案例/知识配置/attempt 收集；历史报告为 unknown，版本变化不阻断既有评分比较 |
| 中断证据 | 规划、知识和注入评测支持中断 checkpoint；注入单次及 batch CLI 保存部分 JSON/Markdown，保留当前案例已完成 attempts 和已发生调用，不宣称运行完成 |
| 发布身份 | 构建注入 `SERVICE_VERSION`，API/Worker 的 trace 和 metrics resource 使用相同 `service.version`；开发未知值与 dirty 快照明确区分 |
| 运行包完整性 | Dockerfile 包含公共评测追踪模块；测试按 runtime COPY 声明构造隔离源码目录，执行知识评测导入与五个身份生成，避免被工作区文件掩盖缺失依赖 |

## 验证命令与结果

测试从 `backend/` 执行。当前终端代理会使原有 HTTP 客户端初始化触发缺少 socksio，因此测试命令与项目既有 UNPROXY 约定一致，显式清除子进程代理变量；不修改用户环境或应用配置。

```bash
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  uv run pytest tests/unit/ -q --tb=short
```

结果：**1569 passed**，一项既有 Alembic `path_separator` 弃用警告。

最后补齐中断 attempts 保留等复查修复后，再执行覆盖基础设施、全部评测、应用层及打包/发布的回归：

```bash
env -u ALL_PROXY -u all_proxy -u HTTP_PROXY -u http_proxy -u HTTPS_PROXY -u https_proxy \
  uv run pytest tests/unit/infrastructure/ tests/unit/evals/ tests/unit/application/ \
  tests/unit/test_prompt_runtime_packaging.py tests/unit/test_release_identity_build.py \
  tests/unit/test_release_builder.py -q --tb=short
```

结果：**1149 passed**。

新增身份、调用追踪、发布身份、镜像源码包测试及公共评测模块通过 Ruff 检查：

```bash
uv run ruff check src/infrastructure/llm/prompt_tracking.py \
  src/infrastructure/llm/prompt_versions.py evals/prompt_tracking.py \
  tests/unit/infrastructure/test_prompt_versions.py \
  tests/unit/infrastructure/test_prompt_call_tracking.py \
  tests/unit/infrastructure/test_release_identity.py \
  tests/unit/test_release_identity_build.py tests/unit/test_prompt_runtime_packaging.py
```

结果：**All checks passed**。新增 import 块已整理，不批量修复无关文件的原有 lint。

`uv run basedpyright --outputjson` 全仓检查仍非零。使用原提交的 `backend/src`、`backend/tests`、`backend/evals`、`scripts` 和原类型配置构造临时基线，复用同一依赖环境及执行目录：原提交 **495** 条错误，本次 **493** 条错误；按相对文件、规则与诊断正文逐项比较，**新增诊断 0**。新增身份与调用追踪模块及相关测试的定向类型检查为 **0 errors**。没有修改无关类型问题。

从仓库根目录执行：

```bash
git diff --check
npx --no-install openspec validate add-prompt-version-tracking --json
npx --no-install openspec validate add-prompt-version-tracking --strict
```

差异检查通过；JSON 校验 `valid: true`。strict 模式仅因四条中文需求未包含英文 SHALL/MUST 的警告返回非零，按 `openspec/config.yaml` 中文规范约定保留自然中文。

## 复查与调整

独立代码复查发现并修复：请求预算检查前错误记录执行证据、注入报告表格被追踪章节打断、引用索引源码依赖未完全登记，以及注入评测取消时的部分证据丢失。修复后的定向复查没有剩余阻塞问题。

将实际调用记录点从上层聊天方法调整到 `_request` 内、评测预算包装检查之后、供应商 await 之前，以确保记录实际通过预算的调用和最终生效参数。该调整保持调用接口、业务消息与预算行为不变。

## 验证边界与交付状态

- 本次使用受控模型和地图响应，未执行付费真实模型评测、外部地图请求、生产部署、镜像构建或数据库集成验收。
- 镜像测试验证声明的源码载荷可导入，不等同于真实 Docker 构建或线上 OTLP 查询验收；发布后仍应检查采样 trace 与 API/Worker 版本一致性。
- 指纹追踪固定指令与组装规则；模型、工具、语料和索引变化分别追溯，不承诺模型结果逐次相同。未采样或已过期 trace 无法事后恢复。
- 实现验收阶段代码和文档保留在当前 worktree；当时未 commit、未推送、未归档 change。

## 归档与本地提交

用户随后授权归档并分类提交。已通过 OpenSpec archive 将四项需求同步到 `openspec/specs/prompt-version-tracking/spec.md`，change 归档为 `2026-10-27-add-prompt-version-tracking`。原 worktree 为 detached HEAD，创建本地分支 `codex/prompt-version-tracking` 承载提示词追踪、评测、发布配置及规范文档四类提交；不推送远端。

归档提交前再次运行全部后端单元测试：**1569 passed, 1 warning**（41.60s）；正式规范校验 `valid: true`，差异检查通过。本地实现分类提交为 `9197ccb`（提示词身份与调用追踪）、`81bfd12`（评测证据关联）、`00e1ee6`（发布身份与运行包）；归档规范与验收记录单独提交。
