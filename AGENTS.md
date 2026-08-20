# Tripilot 项目开发指南

> 本文件为 AI 编程助手提供项目上下文和开发规范。

## 项目信息

Tripilot 是一个 AI 驱动的旅行规划应用。后端采用 FastAPI + 领域驱动设计（DDD）架构。

**技术栈：**

- **语言**：Python 3.14
- **包管理**：uv
- **Web 框架**：FastAPI
- **ORM**：SQLModel（底层 SQLAlchemy）
- **数据库**：PostgreSQL 16（Docker Compose 管理）
- **AI 集成**：LiteLLM（统一 LLM 调用）
- **数据库迁移**：Alembic
- **测试**：pytest

## 项目结构

```
backend/
├── pyproject.toml
├── .env.example
├── docker-compose.yml          # PostgreSQL 16
├── migrations/                  # Alembic 迁移
├── src/
│   ├── domain/                  # 领域层
│   │   ├── entities/            # 实体：Trip, User, TripItem, Day
│   │   ├── value_objects/       # 值对象：DateRange, Destination, Preferences, TimeSlot
│   │   ├── services/            # 领域服务接口：ItineraryPlanner
│   │   └── interfaces/          # 仓储接口：TripRepository, UserRepository
│   ├── application/             # 应用层
│   │   └── use_cases/           # 用例：AuthUseCases, TripUseCases
│   ├── infrastructure/          # 基础设施层
│   │   ├── persistence/         # 数据持久化：SQLModel models, repository 实现
│   │   ├── auth/                # 认证：JWT, 密码哈希
│   │   ├── llm/                 # LLM：LiteLLM client, planner 实现
│   │   └── config.py            # 配置管理
│   └── presentation/            # 表现层
│       ├── routes/              # API 路由：auth, trips, health
│       ├── schemas/             # Pydantic 请求/响应模型
│       ├── dependencies.py      # FastAPI 依赖注入
│       └── error_handlers.py    # 全局错误处理
└── tests/
    ├── unit/                    # 单元测试
    ├── integration/             # 集成测试
    └── e2e/                     # 端到端测试
```

## 架构分层

项目遵循 DDD 四层架构，依赖方向从外向内：

```
presentation → application → domain ← infrastructure
```

**各层职责：**

| 层 | 职责 | 可依赖 |
|------|------|--------|
| `domain` | 实体、值对象、领域服务接口、仓储接口 | 无外部依赖 |
| `application` | 用例编排，协调领域对象和基础设施 | domain |
| `infrastructure` | 实现领域接口（数据库、认证、LLM） | domain |
| `presentation` | HTTP 路由、请求/响应模型、依赖注入 | application, domain |

**关键约束：**

- domain 层不依赖任何外部框架或库
- 仓储接口定义在 domain，实现在 infrastructure
- 用例通过依赖注入获取仓储和其他服务
- 表现层只通过用例与领域交互，不直接操作实体

## 测试规范

使用 pytest 进行三层测试：

- **unit/** — 单元测试，mock 外部依赖，测试单个函数/类
- **integration/** — 集成测试，需要真实数据库连接
- **e2e/** — 端到端测试，通过 HTTP 客户端测试完整 API 流程

```bash
# 运行所有测试
uv run pytest

# 按层级运行
uv run pytest tests/unit/
uv run pytest tests/integration/
uv run pytest tests/e2e/
```

## Git 提交规范

遵循 Conventional Commits：

- 格式：`<type>: <subject>`
- subject 用英文，祈使句，结尾不加句号
- 不追加 `Co-Authored-By` 尾注
- **提交前必须等待用户同意，不得自行 commit**

| 类型 | 用途 |
|------|------|
| `feat` | 新功能 |
| `fix` | Bug 修复 |
| `docs` | 文档变更 |
| `refactor` | 代码重构 |
| `test` | 测试相关 |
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