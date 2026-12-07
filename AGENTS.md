# Tripilot 项目开发指南

> 本文件提供项目通用约定，技术栈专属内容见各子目录的 AGENTS.md。

## 项目信息

Tripilot 是一个 AI 驱动的旅行规划应用，采用前后端分离架构。

- `backend/` — FastAPI + DDD 后端
- `frontend/` — Next.js 前端

## Agent skills

新功能和涉及领域约定的变更使用仓库 [.agents/skills](.agents/skills) 中的 Matt Pocock skills。用 `grill-with-docs` 澄清范围和术语，用 `to-spec` 整理需求与验收口径，用 `to-tickets` 拆成可独立验证的任务。按依赖顺序实现，并用相关测试验证每一项。边界明确的小修复可以直接实现和验证。

### Issue tracker

需求和任务使用 `gyh9457/Tripilot` 的 GitHub Issues。发布、依赖和状态约定见 [任务跟踪](docs/agents/issue-tracker.md)。

### Triage labels

`triage` 使用项目的 [GitHub 标签映射](docs/agents/triage-labels.md)。

### Domain docs

共用一份根目录领域术语表，架构决策存放在 `docs/adr/`。阅读和更新约定见 [领域文档](docs/agents/domain.md)。

### 独立代码评审

检查最终 diff 和验证结果后，按 [OCR 风险触发规则](docs/agents/independent-code-review.md) 判断是否补做独立评审，并记录依据；常规评审和测试照常执行。

## 生产部署

- 为生产服务器生成部署、账号管理或排障命令前，查阅[单机部署文档的私有运行配置](docs/operations/single-host-deployment.md#私有运行配置)，确保 `TRIPILOT_RUNTIME_FILE` 指向目标服务器的实际运行配置路径。

## Git 规范

### 分支命名

- 统一使用 `<type>/<short-kebab-description>`（全小写英文、连字符分隔），不带个人用户名或 AI 工具前缀。
  - 示例：`feat/itinerary-export`、`fix/sse-reconnect`、`docs/open-source-readme`、`ci/playwright-cache`
  - 关联 Issue 时可选带编号：`fix/123-sse-reconnect`
- `<type>` 与下方 Commit 类型保持一致。

### Commit 规范

遵循 Conventional Commits：

- 格式：`<type>: <subject>`
- subject 用英文，祈使句，结尾不加句号
- 不追加 `Co-Authored-By` 尾注
- **提交与推送前必须等待用户同意，不得自行 commit 或 push**

| 类型 | 用途 |
|------|------|
| `feat` | 新功能 |
| `fix` | Bug 修复 |
| `docs` | 文档变更 |
| `refactor` | 代码重构 |
| `test` | 测试相关 |
| `ci` | CI/CD 与工作流配置 |
| `chore` | 构建、依赖、工具链 |

## 编码行为准则

旨在减少 LLM 编码中常见错误的行为准则。**权衡：** 本准则倾向于"谨慎优于速度"。对于简单任务，请自行判断。

### 1. 先思考再编码

**"不要假设。不要隐藏困惑。呈现权衡。"**

实现之前：

- 明确陈述假设；如果不确定，就提问。
- 当存在多种理解时，逐一列出而非默默选择。
- 如果存在更简单的方案，直接说明并在必要时提出异议。
- 如果有不明白的地方，停下来指出困惑之处，然后提问。

### 2. 简洁优先

**"用最少的代码解决问题。不做臆测性编码。"**

- 不实现超出需求的特性。
- 不为仅使用一次的代码做抽象。
- 不添加未经要求的"灵活性"或"可配置性"。
- 不处理不可能发生的错误场景。

问问自己："资深工程师会觉得这过于复杂吗？" 如果是，就简化。

### 3. 精准改动

**"只改必须改的。只清理自己制造的遗留。"**

编辑现有代码时：

- 不要"改善"相邻的代码、注释或格式。
- 不要重构没有问题的代码。
- 即使你习惯不同写法，也要与现有风格保持一致。
- 如果发现无关的废弃代码，提出来而不是直接删除。

检验标准："每一行改动都应该能追溯到用户的请求。"

### 4. 目标驱动执行

**"定义成功标准。循环验证直到通过。"**

将任务转化为可验证的目标：

- "添加校验" → 为无效输入编写测试，然后使其通过
- "修复 Bug" → 编写复现测试，然后使其通过
- "重构 X" → 确保重构前后测试都通过

"明确的成功标准让你可以独立循环迭代。"
