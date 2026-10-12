# 临时 CI 验收分支

本分支用于验证测试失败、PR 检查、汇总状态和 JUnit 报告上传，不合并到 main。

- main 首次 push 验证成功：https://github.com/gyh9457/Tripilot/actions/runs/38201210673
- main 手动触发验证成功：https://github.com/gyh9457/Tripilot/actions/runs/38204345627
- PR 受控失败符合预期：frontend 和 verification 失败，backend 成功：https://github.com/gyh9457/Tripilot/actions/runs/38204394299
- 故意失败的测试已移除，等待新的 PR 检查验证恢复。
