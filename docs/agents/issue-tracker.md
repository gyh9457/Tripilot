# GitHub Issues

需求和任务发布到 [Tripilot Issues](https://github.com/gyh9457/Tripilot/issues)。使用 `gh` 时显式指定 `--repo gyh9457/Tripilot`。

- `to-spec` 将确认后的需求发布为一个 issue。用 `gh issue create --repo gyh9457/Tripilot --title <标题> --body-file <正文文件> --label ready-for-agent`。
- `to-tickets` 按依赖顺序创建独立 issue。已有需求 issue 时，用 `--parent <需求编号>` 关联子任务。用 `--blocked-by <前置编号>` 建立 GitHub 原生依赖。前置任务关闭后即可开始被阻塞的任务。
- 用 `gh issue view <编号> --repo gyh9457/Tripilot --json title,body,labels,comments,blockedBy` 读取任务和依赖。实现并验证完成后，在 issue 中记录验证结果，再关闭任务。
- `ready-for-agent` 表示需求或任务已确认，可交给 agent 实施。其他状态见 [标签映射](triage-labels.md)。长期有效的产品约定和架构决策同步写入仓库文档。

**PRs as a request surface: no.**

## Wayfinding operations

- 路线图使用标记为 `wayfinder:map` 的 issue。决策任务使用其子 issue，按类型标记 `wayfinder:research`、`wayfinder:prototype`、`wayfinder:grilling` 或 `wayfinder:task`。
- 用 GitHub 原生依赖标记前置任务。从开放且未分配的子任务中，选择没有开放前置任务的下一项。开始时分配任务，结束时记录结论并关闭，在路线图中链接该结论。

项目内 skills 来自 [mattpocock/skills](https://github.com/mattpocock/skills/tree/fe3b143d813e0d9f0b22531e4e4c5f239745d643) 的 Engineering 和 Productivity 两组，许可见 [MIT License](../../.agents/skills/LICENSE)。`implement`、`implement-spec`、`code-review` 和 `wayfinder` 适配了 Tripilot 的提交与发布流程。
