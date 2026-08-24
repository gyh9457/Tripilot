# Tripilot 后端开发指南

> 本文件为后端子项目提供技术栈和架构规范。

## 技术栈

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