# 旅行规划应用

## 后端结构（backend/）

后端为 FastAPI 项目，采用领域驱动设计（DDD）分层，由 `uv` 管理依赖（Python 3.14）：

```
backend/
├── pyproject.toml          # 项目元数据与依赖（uv 管理）
├── .env.example            # 环境变量示例
├── docker-compose.yml      # PostgreSQL 16（含 tripilot_dev / tripilot_test 两个库）
├── initdb/                 # 数据库初始化脚本
├── src/
│   ├── domain/             # 领域层：entities / value_objects / services / interfaces
│   ├── application/        # 应用层：use_cases
│   ├── infrastructure/     # 基础设施层：llm / persistence / auth
│   └── presentation/       # 表现层：routes / schemas
└── tests/                  # unit / integration / e2e 三层层级测试
```

## Backend 启动指南

```bash
cd backend
cp .env.example .env       # 按需修改
docker compose up -d db    # 启动 PostgreSQL
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn src.main:app --reload
```

测试：`uv run pytest`