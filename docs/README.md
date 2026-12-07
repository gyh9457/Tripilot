# Tripilot 文档索引

按读者角色整理的文档导航。项目概览与快速启动请先阅读根目录 [README.md](../README.md)。

## 开发与测试

- [本地开发与配置说明](development/local-dev.md) — 分步启动、Git worktree 开发入口与完整环境变量说明
- [测试与交付验证](development/testing-and-verification.md) — 单元测试、迁移校验、CI 交付验证基线、并发正确性与浏览器 E2E

## 架构与核心特性

- [系统架构与交互协议](architecture.md) — 后端 DDD 分层、前端路由、Cookie 认证、会话上下文规划与幂等设计
- [领域术语表](../GLOSSARY.md) — 会话、行程、规划操作、行程版本、局部修改等核心概念定义
- [已发布行程的局部修改与版本比较](partial-itinerary-revisions.md) — 单日/时段局部修改、失败回退与前后对比
- [旅行知识库 RAG（厦门试点）](operations/xiamen-travel-knowledge.md) — pgvector 官方旅行知识库导入与检索说明
- [知识库评测控制台](operations/knowledge-evaluation-console.md) — 内部 RAG 评测报告查看说明

## 交互与体验规范

- [旅行规划对话规范](interaction/trip-planning-conversation-spec.md)
- [右侧抽屉设计规范](interaction/right-drawer-design-spec.md)
- [手机浏览器交互规范](interaction/mobile-web-spec.md)

## 部署、运维与安全

- [单机生产部署](operations/single-host-deployment.md) — 生产 Compose、Nginx 同源 HTTPS、不可变镜像构建与发布流程
- [单机运维说明](operations/single-host-operations.md) — 备份恢复、状态诊断、更新失败处理与磁盘维护
- [访问、安全与模型使用边界](operations/access-safety.md) — 账号开通、Origin 防护、限流与每日模型调用配额
- [本地可观测性：链路、指标与成本估算](operations/observability.md) — Jaeger、Prometheus、Grafana 指标看板与 LLM 估算成本口径
- [规划活动流说明](operations/planning-activity.md)
- [规划任务取消说明](operations/planning-cancellation.md)

## 工程归档与内部协作记录

以下目录和文档保留作为历史设计、验收证据与 AI 辅助研发约定，不属于日常使用必读内容：

- [AI 协作约定](../AGENTS.md) 与 [docs/agents/](agents/)（Issue 跟踪、标签映射、独立代码评审 OCR 规则）
- [规划延迟复盘](operations/planning-latency-retrospective.md)
- [页面一致性审计](page-consistency-audit.md)
- [厦门 RAG 试点验收记录](operations/xiamen-rag-pilot-acceptance-2026-10-26.md) 及 `operations/acceptance/`、`operations/reviews/`
- `docs/superpowers/`（早期设计与实现计划归档）
- `openspec/`（历史需求规格与变更验证归档）
