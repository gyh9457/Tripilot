## Why

RAG 评测已有基础runner，但缺少统一归档、质量门禁和内部人工复核入口，难以定位回退并保留审阅依据。

## What Changes

- 扩展CLI：显式环境文件、UUID报告发布、完整性和质量门禁、固定基线比较。
- 新增默认拒绝、登录用户UUID白名单保护的报告查询与人工复核API。
- 新增内部页面：报告列表、逐例证据、失败筛选、比较和复核；页面不启动服务调用。
- 记录实际数据库索引版本摘要；禁止拿未完成或不同条件的运行判断回退。
- CI执行不付费的开发集规划契约，并归档报告。

## Impact

涉及backend evals/application/domain/infrastructure/presentation、frontend内部页、CI、运行镜像和单机持久报告卷。不新增数据库迁移，不改变公开旅行规划入口。报告采用单机文件持久化，暂不提供多节点共享或不可篡改审计历史。

## Acceptance Boundary

本change验收评测工具功能，包括实际页面和容器持久化验证。真实服务质量基线、人工语义复核及RAG质量阈值由关联的 [`xiamen-official-travel-knowledge`](../2026-10-26-xiamen-official-travel-knowledge/tasks.md) change负责；本change不以其质量达标作为归档前提。
