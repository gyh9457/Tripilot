# Tripilot 设计文档

> 2026-08-19 | AI 旅行行程规划助手

## 1. 产品概述

Tripilot 是一个 AI 驱动的旅行行程规划 SaaS 应用。用户输入目的地、日期、偏好，AI 自动生成每日详细行程，用户可审查和编辑。

### 关键决策

| 维度 | 决策 |
|------|------|
| 产品形态 | 多用户 SaaS |
| 平台 | Web 优先，移动端后续 |
| MVP 策略 | 后端能力先行（AI 行程引擎），前端后续 |
| 技术栈 | Python / FastAPI / SQLModel / PostgreSQL / LiteLLM |
| 旅行数据 | MVP 依赖 LLM 内置知识，后续接入真实 API |

---

## 2. 架构设计

### 2.1 分层架构

四层 Clean Architecture，依赖方向：外层 → 内层，Domain 层零外部依赖。

```
┌──────────────────────────────────────────┐
│  Presentation / API 层                    │
│  FastAPI Routes, DTOs, Auth Middleware    │
├──────────────────────────────────────────┤
│  Application / 用例层                     │
│  Use Cases: PlanTrip, GetTrip, UpdateTrip │
│  编排领域对象，不包含业务规则              │
├──────────────────────────────────────────┤
│  Domain / 领域层（核心，零外部依赖）        │
│  Entities: Trip, Day, TripItem, User      │
│  Value Objects: Destination, DateRange    │
│  Domain Services: ItineraryPlanner        │
│  Interfaces: TripRepository, UserRepo     │
├──────────────────────────────────────────┤
│  Infrastructure / 基础设施层               │
│  LLM: LiteLLM 封装                        │
│  DB: SQLModel + asyncpg + PostgreSQL       │
│  Auth: JWT + bcrypt                       │
│  External: 地图/旅行 API（后期）            │
└──────────────────────────────────────────┘
```

### 2.2 目录结构

```
Tripilot/
├── backend/
│   ├── src/
│   │   ├── domain/          # 实体、值对象、接口（纯 Python）
│   │   │   ├── entities/
│   │   │   ├── value_objects/
│   │   │   ├── services/
│   │   │   └── interfaces/
│   │   ├── application/     # 用例层
│   │   │   └── use_cases/
│   │   ├── infrastructure/  # LLM、数据库、认证实现
│   │   │   ├── llm/
│   │   │   ├── persistence/
│   │   │   └── auth/
│   │   └── presentation/    # FastAPI 路由、依赖注入
│   │       ├── routes/
│   │       └── schemas/
│   ├── tests/
│   │   ├── unit/
│   │   │   ├── domain/
│   │   │   └── application/
│   │   ├── integration/
│   │   └── e2e/
│   ├── pyproject.toml
│   ├── .env.example
│   ├── alembic.ini
│   ├── Dockerfile
│   └── docker-compose.yml
├── frontend/                # 后期
└── README.md
```

---

## 3. 领域模型

### 3.1 实体

| 实体 | 职责 | 关键字段 |
|------|------|----------|
| **User** | 用户账号 | id, email, hashed_password, display_name, preferences |
| **Trip** | 一次旅行计划（聚合根） | id, user_id, destination, date_range, days[], status |
| **Day** | 行程中的一天 | day_number, date, items[] |
| **TripItem** | 一天中的活动/地点 | type, name, description, location, time_slot, order |

### 3.2 值对象

| 值对象 | 字段 |
|--------|------|
| **Destination** | city, country, region |
| **DateRange** | start_date, end_date（校验：end ≥ start） |
| **TimeSlot** | start_time, end_time |
| **TravelPreferences** | budget_level, interests[], pace, accommodation_type |

### 3.3 领域接口

```
TripRepository       → save / get_by_id / list_by_user / delete
UserRepository       → save / get_by_id / get_by_email
```

### 3.4 Trip 状态机

```
draft ──→ confirmed ──→ archived
  │
  └──→ deleted
```

### 3.5 行程生成流程

```
用户输入（目的地、日期、偏好）
        │
        ▼
  Trip 创建（status = "generating"）
        │
        ▼
  ItineraryPlanner.generate(trip)
        │
        ├── 组装 prompt
        ├── 调用 LiteLLM acompletion()
        ├── 解析 LLM JSON → TripItem[]
        │
        ▼
  Trip 填充完成（status = "draft"）
        │
        ▼
  用户审查 / 编辑（后续）
```

---

## 4. API 设计

### 4.1 路由

```
/api/v1/
├── auth/
│   ├── POST /register
│   ├── POST /login
│   └── POST /refresh
│
├── trips/
│   ├── POST /                  # 创建行程（触发 AI 生成）
│   ├── GET  /                  # 我的行程列表
│   ├── GET  /{trip_id}         # 行程详情
│   ├── PATCH /{trip_id}        # 编辑行程
│   └── DELETE /{trip_id}       # 删除行程
│
└── health/
    └── GET  /
```

### 4.2 核心请求/响应

**POST /trips/** — 创建行程：
```json
{
  "destination": {"city": "东京", "country": "日本"},
  "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
  "preferences": {
    "interests": ["美食", "历史", "购物"],
    "budget_level": "medium",
    "pace": "moderate"
  }
}
```

**GET /trips/{trip_id}** — 行程详情：
```json
{
  "id": "uuid",
  "destination": {"city": "东京", "country": "日本"},
  "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
  "status": "draft",
  "days": [
    {
      "day_number": 1,
      "date": "2026-09-01",
      "items": [
        {
          "type": "attraction",
          "name": "浅草寺",
          "description": "东京最古老的寺庙",
          "location": {"lat": 35.7148, "lng": 139.7967},
          "time_slot": {"start": "09:00", "end": "11:00"},
          "order": 1
        }
      ]
    }
  ]
}
```

### 4.3 认证

- JWT（access + refresh token）
- access token 15 分钟，refresh token 7 天
- 密码 bcrypt 哈希
- 中间件 `get_current_user` 解析 JWT 注入路由

### 4.4 生成策略

MVP 使用同步生成（POST 等待 LLM 返回后响应），后续可优化为异步 + 轮询。

---

## 5. LLM 集成

### 5.1 技术选型

使用 **LiteLLM** 统一 LLM 调用，通过模型名切换提供商：

```python
from litellm import acompletion

# Claude
response = await acompletion(model="claude-sonnet-5", messages=[...])

# OpenAI
response = await acompletion(model="gpt-4o", messages=[...])

# 国内模型
response = await acompletion(model="openai/qwen-plus", api_base="...", messages=[...])
```

通过环境变量 `LLM_MODEL` 配置，无需改代码。

### 5.2 基础设施层结构

```
infrastructure/llm/
├── __init__.py
├── client.py         # 封装 litellm，重试/fallback
├── prompts.py        # 行程规划 prompt 模板
└── planner.py        # ItineraryPlanner 实现
```

### 5.3 Prompt 策略

使用模板化 prompt，system prompt 定义角色和输出格式，user prompt 注入具体行程参数。后续可抽成 `PromptTemplate` 类支持模板文件。

### 5.4 错误处理

| 场景 | 处理 |
|------|------|
| LLM 超时/网络错误 | 重试一次，失败后 Trip 状态 → `failed` |
| JSON 解析失败 | 重试一次（强化 prompt 格式要求），仍失败 → `failed` |
| Token 超额 | 减少信息量后重试 |

---

## 6. 错误处理

分层异常策略：

| 层 | 处理方式 |
|----|----------|
| Domain | 领域异常：`InvalidDestinationError`、`TripNotFoundError`，不含 HTTP 概念 |
| Application | 捕获领域异常，映射为应用异常 |
| Presentation | FastAPI exception handler 统一捕获，映射 HTTP 状态码 + JSON |

---

## 7. 测试策略

| 层 | 测试类型 | 覆盖目标 |
|----|----------|----------|
| Domain | 单元测试（pytest） | 实体、值对象、领域服务 —— 100% |
| Application | 单元测试（mock 基础设施） | 用例编排逻辑 |
| Infrastructure | 集成测试 | Repository 真实读写、LLM 可选跳过 |
| Presentation | E2E（httpx + TestClient） | 完整请求-响应流程 |

- 开发和生产统一使用 PostgreSQL，测试用独立数据库
- LLM 调用在单元测试中 mock，集成测试通过环境变量控制跳过

---

## 8. 部署

- **开发环境**：Docker Compose 启动 PostgreSQL + FastAPI
- **生产环境**：Docker 容器化，PostgreSQL，uvicorn + gunicorn
- **部署平台**：待定（Railway / Fly.io / 阿里云等）

### 依赖清单

```
fastapi + uvicorn[standard]
sqlmodel + asyncpg
alembic
litellm
python-jose + passlib[bcrypt]
pytest + pytest-asyncio + httpx
```

> **SQLModel 选型说明**：SQLModel 由 FastAPI 作者 tiangolo 开发，融合 SQLAlchemy + Pydantic。一个模型类同时作为数据库表和 Pydantic schema，减少 FastAPI 项目中 SQLAlchemy model 与 Pydantic schema 之间的样板映射。底层仍是 SQLAlchemy，复杂查询可降级使用 SQLAlchemy Core。注意：Clean Architecture 下，Domain 层纯 Python 实体与 Infrastructure 层 SQLModel 模型仍为两层，SQLModel 仅替代 SQLAlchemy 在持久化层的角色。

---

## 9. 后续扩展

- 接入高德/百度地图 POI API 验证和丰富景点数据
- 行程异步生成（任务队列）
- 移动端适配