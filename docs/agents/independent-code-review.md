# 按风险触发独立代码评审

常规评审继续使用 [Standards / Spec review skill](../../.agents/skills/code-review/SKILL.md)，验证继续使用 [交付验证入口](../../README.md#交付验证基线)。影响局部、容易回退且可由现有测试或构建直接验证的改动，完成这些检查即可。

## 触发规则

- **自动**。同仓库非草稿 PR 和推送到 `main` 时，[OCR 工作流](../../.github/workflows/ocr-review.yml) 比对整个变更范围。命中 FastAPI 请求或响应模型、认证或访问控制实现、Alembic 迁移或持久化模型、GitHub Actions 工作流时运行。工作流内的路径列表是自动触发的依据。
- **语义判断**。主智能体检查最终 diff 和相关测试、构建结果后，判断路径规则之外的风险。检查公开 API、SSE 事件或前后端约定的兼容性，身份与资源归属检查（包括用例里的归属判断和仓储查询的用户过滤条件）、旧数据的读写与迁移，跨 Web/API/Worker 或多个用例的行为变化，以及关键行为是否缺少覆盖。单文件的小改动也可能触发，文件数和行数只作参考。在交付说明或 PR 中写一句具体依据，例如“重试现在会跨 Worker 重建操作，现有测试没覆盖重复投递，已请求 OCR”。
- **手动**。路径规则未命中但语义判断触发时，运行本地 OCR 或在 Actions 中手动运行。Fork PR 交由维护者确认代码范围、模型端点和发送权限后，在本地评审。直推 `main` 的自动报告会在推送后产生，需要在落地前评审时运行本地入口。

OCR 使用自身配置的模型执行原生评审。OCR 的委托模式由宿主智能体使用自己的模型执行；若将来采用委托，需在独立评审会话中执行并记录会话。同一实现会话中的委托算自审。

## 范围与报告

- PR 范围是事件所列 base SHA 与 head SHA 的 merge base 到 PR head，避开 GitHub 的模拟合并提交。`main` 推送使用推送前 SHA 与推送后 SHA 的 merge base 到推送后 SHA。历史被重写且旧 SHA 无法解析时，使用手动入口指定有效基线。
- 路径规则只决定是否运行。OCR 按原生文件筛选规则处理范围内的完整 diff。模型会收到入选变更的 diff、评审规则及评审所需上下文。OCR 可搜索和读取比较两端的其他已提交文件，即使文件本身未改动，因此配置前须确认所选端点获准接收仓库代码。工作区模式也可能读取本地文件，使用它前检查范围并移出不适合发送的本地资料。[上游隐私说明](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/faq.md#privacy--security)
- GitHub Actions 在运行页保留 JSON artifact 七天。缺配置只产生 `ocr-preview.json`，有模型运行时检查 `ocr-review.json` 的 `status`、`warnings` 和 `manifest.coverage`，区分完整评审、跳过和覆盖不全。报告含代码片段，按仓库访问权限分享。
- 每条有效意见应提供文件和行号、触发条件、影响。实现方对照代码和测试核实，修复后重跑相关检查，必要时对更新后的范围重跑 OCR。试点期间在 PR 或关联 issue 记录误报和后续发现的漏报，附评审 SHA 和实际影响，用这些记录决定是否设置合并门禁。工作流仅报告，未配置为必需检查。

## GitHub Actions

在仓库 **Settings → Secrets and variables → Actions** 设置下列项目，沿用交付工作流的 Secrets 与 Variables 管理方式。使用独立评审凭据和对仓库代码获准的模型端点。

仓库级 Secrets 的信任边界包括所有拥有仓库写权限的协作者。配置 CI 凭据前确认该边界符合预期。[GitHub Actions 安全指南](https://docs.github.com/en/actions/reference/security/secure-use#use-secrets-for-sensitive-information)

| 配置项 | 类型 | 含义 |
| --- | --- | --- |
| `OCR_LLM_URL` | Secret | 完整模型请求端点，例如 OpenAI 兼容网关的 `https://review.example.com/v1/chat/completions` |
| `OCR_LLM_TOKEN` | Secret | 该端点的评审专用 API token |
| `OCR_LLM_MODEL` | Variable | 端点接受的模型 ID |
| `OCR_LLM_PROTOCOL` | Variable | `openai` 对应 `/v1/chat/completions`，`openai-responses` 对应 `/v1/responses`，`anthropic` 对应 `/v1/messages` |

手动运行时，在 **Actions → Independent code review (OCR) → Run workflow** 选择目标分支或标签，并填写 `base_ref`，默认 `origin/main`。评审已在 `main` 上的提交时，填这批变更之前的 SHA。工作流使用只读仓库令牌，评审结果写入 artifact。

## 本地运行

OCR 使用 Git 2.41 或更新版本。npm 安装按官方快速入门采用 Node.js 18 或更新版本，CI 沿用项目锁定的 Node.js 24.12.0。安装项目锁定的 CLI 版本，然后从仓库根目录离线核对范围。

```bash
export OCR_NO_UPDATE=1
npm install -g @alibaba-group/open-code-review@1.14.7
ocr version
ocr review --from origin/main --to HEAD --preview --format json
```

本地使用 OCR 的用户级默认配置 `~/.opencodereview/config.json`，各项目共用。首次运行 `ocr config provider`，按提示选择供应商、API Key 和模型。以后可用 `ocr config model` 切换模型。选用获准接收 Tripilot 代码的端点，验证连通性后评审已确认的范围。下例将报告保存在单独的临时目录。

```bash
ocr config provider
ocr llm test
ocr_report_dir="$(mktemp -d)"
ocr review --from origin/main --to HEAD --format json --audience agent \
  --background "For each finding, cite the changed line, triggering condition and concrete impact." \
  --output "$ocr_report_dir/ocr-review.json"
```

按任务实际基线替换 `origin/main`，也可用 `--commit <sha>` 评审单个提交。尚未提交且待评审内容都在工作区时，移除 `--from`、`--to` 后先预览再运行。工作区范围包括暂存、未暂存和未跟踪改动；已有提交又有工作区改动时，分两段检查并说明各段范围。

官方参考见 [v1.14.7 发布记录](https://github.com/alibaba/open-code-review/releases/tag/v1.14.7)、[快速入门](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/quickstart.md)、[安装与更新](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/installation.md)、[CLI 参数与报告](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/cli-reference.md)、[模型配置](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/configuration.md)和[委托模式](https://github.com/alibaba/open-code-review/blob/v1.14.7/pages/src/content/docs/en/integrations/delegate.md)。
