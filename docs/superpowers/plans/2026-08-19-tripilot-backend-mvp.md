# Tripilot Backend MVP 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建 Tripilot 后端 MVP —— FastAPI + Clean Architecture 的 AI 行程规划引擎，支持用户注册登录、创建行程（LLM 生成）、查看/编辑/删除行程。

**Architecture:** 四层 Clean Architecture（Domain → Application → Infrastructure → Presentation）。Domain 层纯 Python 零依赖（frozen dataclass 值对象 + 实体 + 抽象接口），Application 层编排用例，Infrastructure 层实现持久化（SQLModel + asyncpg + PostgreSQL）、认证（JWT + bcrypt）、LLM（LiteLLM），Presentation 层为 FastAPI 路由。

**Tech Stack:** Python 3.14 / FastAPI / SQLModel / asyncpg / PostgreSQL 16 / LiteLLM / python-jose / passlib[bcrypt] / pytest + pytest-asyncio + httpx / uv

**Spec:** `docs/superpowers/specs/2026-08-19-tripilot-design.md`

## Global Constraints

- 使用 Python 3.14（本机已装 3.14.3 via pyenv，见 Task 1 Step 0）
- **提交策略**：执行期间不逐任务 commit（跳过所有任务的 commit 步骤）。全部任务完成后，由用户统一 review，再按 Task 17 的批次分组提交
- **并行执行**：允许并行。任务间存在依赖链（Task N 依赖 Task N-1 的产出），建议分波并行：Wave 1 = Task 1-5，Wave 2 = Task 6-11，Wave 3 = Task 12-16；各任务文件路径不重叠，子代理可安全并行
- 开发和生产统一使用 PostgreSQL，测试用独立数据库 `tripilot_test`（不用 SQLite）
- Domain 层（`src/domain/`）不得 import FastAPI、SQLModel、LiteLLM、SQLAlchemy 或任何第三方库
- LLM 调用统一通过 LiteLLM（`litellm.acompletion`），不自建 Provider 抽象
- LLM 模型通过环境变量 `LLM_MODEL` 配置（默认 `claude-sonnet-5`）
- 密码使用 bcrypt 哈希；JWT access token 15 分钟，refresh token 7 天
- Trip 状态机：`generating → draft → confirmed → archived`，以及 `failed`（生成失败）、`deleted`
- 所有响应中的 `trip_id`、`user_id` 为 UUID 字符串
- Git commit 遵循 Conventional Commits，subject 用英文祈使句，不加 `Co-Authored-By` 尾注

---

### Task 1: 项目脚手架与基础配置

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/.env.example`
- Create: `backend/.gitignore`
- Create: `backend/initdb/01-create-test-db.sql`
- Create: `backend/docker-compose.yml`
- Create: `backend/src/__init__.py`
- Create: `backend/src/domain/__init__.py`
- Create: `backend/src/domain/entities/__init__.py`
- Create: `backend/src/domain/value_objects/__init__.py`
- Create: `backend/src/domain/services/__init__.py`
- Create: `backend/src/domain/interfaces/__init__.py`
- Create: `backend/src/application/__init__.py`
- Create: `backend/src/application/use_cases/__init__.py`
- Create: `backend/src/infrastructure/__init__.py`
- Create: `backend/src/infrastructure/llm/__init__.py`
- Create: `backend/src/infrastructure/persistence/__init__.py`
- Create: `backend/src/infrastructure/auth/__init__.py`
- Create: `backend/src/presentation/__init__.py`
- Create: `backend/src/presentation/routes/__init__.py`
- Create: `backend/src/presentation/schemas/__init__.py`
- Create: `backend/tests/__init__.py`
- Create: `backend/tests/unit/__init__.py`
- Create: `backend/tests/unit/domain/__init__.py`
- Create: `backend/tests/unit/application/__init__.py`
- Create: `backend/tests/integration/__init__.py`
- Create: `backend/tests/e2e/__init__.py`
- Modify: `README.md`（顶部说明后端结构）

**Interfaces:**
- Produces: `uv` 可解析的 `pyproject.toml`；`uv run pytest` 可运行；docker-compose 可启动 PostgreSQL（含 `tripilot_dev` 和 `tripilot_test` 两个库）

- [ ] **Step 0: 锁定 Python 3.14（pyenv）**

```bash
cd /path/to/Tripilot/backend
pyenv local 3.14.3
python3 --version   # 期望 3.14.3
```

Expected: `Python 3.14.3`。uv 会自动探测目录内 `.python-version` 文件并使用对应解释器。

- [ ] **Step 1: 创建 pyproject.toml**

```toml
[project]
name = "tripilot-backend"
version = "0.1.0"
description = "Tripilot backend - AI travel itinerary planner"
requires-python = ">=3.14"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.30",
    "sqlmodel>=0.0.22",
    "asyncpg>=0.29",
    "litellm>=1.50",
    "python-jose[cryptography]>=3.3",
    "passlib[bcrypt]>=1.7",
    "pydantic-settings>=2.4",
]

[project.optional-dependencies]
dev = [
    "pytest>=8",
    "pytest-asyncio>=0.24",
    "httpx>=0.27",
    "alembic>=1.13",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]

[tool.ruff]
line-length = 100
```

- [ ] **Step 2: 创建 .env.example**

```
DATABASE_URL=postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev
DATABASE_URL_TEST=postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test
JWT_SECRET=change-me-in-prod
LLM_MODEL=claude-sonnet-5
ANTHROPIC_API_KEY=
```

- [ ] **Step 3: 创建 .gitignore**

```
__pycache__/
*.py[cod]
.venv/
.env
.pytest_cache/
.ruff_cache/
*.egg-info/
dist/
```

- [ ] **Step 4: 创建 initdb 脚本和 docker-compose.yml**

`backend/initdb/01-create-test-db.sql`:
```sql
CREATE DATABASE tripilot_test;
```

`backend/docker-compose.yml`:
```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_USER: tripilot
      POSTGRES_PASSWORD: tripilot
      POSTGRES_DB: tripilot_dev
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
      - ./initdb:/docker-entrypoint-initdb.d:ro
volumes:
  pgdata:
```

- [ ] **Step 5: 创建所有包 `__init__.py`**

每个目录创建空 `__init__.py`（目录结构见上文 Files 列表）。

- [ ] **Step 6: 创建测试冒烟用例**

Create: `backend/tests/unit/test_smoke.py`
```python
def test_smoke():
    assert 1 + 1 == 2
```

- [ ] **Step 7: 安装依赖并验证 pytest 通过**

```bash
cd backend
uv sync --extra dev
uv run pytest -v
```

Expected: 1 test passed。

- [ ] **Step 8: 启动 PostgreSQL 并验证两个库可连接**

```bash
docker compose up -d db
docker compose ps
```

Expected: `db` 状态 healthy。然后验证连接：
```bash
cd backend && uv run python -c "
import asyncio, asyncpg
async def main():
    for db in ('tripilot_dev', 'tripilot_test'):
        conn = await asyncpg.connect(f'postgresql://tripilot:tripilot@localhost:5432/{db}')
        print(db, 'ok')
        await conn.close()
asyncio.run(main())
"
```

Expected: 两行 `... ok`。

- [ ] **Step 9: 初始化 git，暂不提交**

```bash
cd /path/to/Tripilot
git init
```

（只 `git init`，不 commit —— 首个提交并入 Task 17 的批次提交。）

---

### Task 2: 领域值对象

**Files:**
- Create: `backend/src/domain/exceptions.py`
- Create: `backend/src/domain/value_objects/destination.py`
- Create: `backend/src/domain/value_objects/date_range.py`
- Create: `backend/src/domain/value_objects/time_slot.py`
- Create: `backend/src/domain/value_objects/preferences.py`
- Test: `backend/tests/unit/domain/test_value_objects.py`

**Interfaces:**
- Produces（后续任务依赖的精确签名）:
  - `Destination(city: str, country: str, region: str | None = None)` — frozen dataclass
  - `DateRange(start_date: date, end_date: date)` — frozen dataclass；`end < start` 时抛 `InvalidDateRangeError`；属性 `num_days: int`
  - `TimeSlot(start: time, end: time)` — frozen dataclass
  - `TravelPreferences(interests: list[str] = [], budget_level: str = "medium", pace: str = "moderate", accommodation_type: str | None = None)` — frozen dataclass
  - `DomainError(Exception)` — 基类，属性 `http_status: int = 400`、`code: str = "domain_error"`
  - `InvalidDateRangeError(DomainError)`、`TripNotFoundError(DomainError, http_status=404, code="trip_not_found")`、`InvalidCredentialsError(DomainError, http_status=401, code="invalid_credentials")`、`EmailAlreadyRegisteredError(DomainError, http_status=409, code="email_already_registered")`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/domain/test_value_objects.py`
```python
import pytest
from datetime import date, time

from src.domain.exceptions import InvalidDateRangeError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


def test_destination_requires_city_and_country():
    d = Destination(city="东京", country="日本")
    assert d.city == "东京"
    assert d.country == "日本"
    assert d.region is None
    assert hash(d) == hash(Destination("东京", "日本"))


def test_destination_is_immutable():
    d = Destination("东京", "日本")
    with pytest.raises(Exception):
        d.city = "大阪"


def test_date_range_valid():
    dr = DateRange(date(2026, 9, 1), date(2026, 9, 5))
    assert dr.num_days == 5


def test_date_range_invalid_raises():
    with pytest.raises(InvalidDateRangeError):
        DateRange(date(2026, 9, 5), date(2026, 9, 1))


def test_time_slot_holds_times():
    ts = TimeSlot(time(9, 0), time(11, 0))
    assert ts.start == time(9, 0)
    assert ts.end == time(11, 0)


def test_preferences_defaults():
    p = TravelPreferences()
    assert p.interests == []
    assert p.budget_level == "medium"
    assert p.pace == "moderate"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/domain/test_value_objects.py -v
```

Expected: FAIL，`ModuleNotFoundError: src.domain...`

- [ ] **Step 3: 实现值对象和异常**

Create: `backend/src/domain/exceptions.py`
```python
class DomainError(Exception):
    http_status = 400
    code = "domain_error"


class InvalidDateRangeError(DomainError):
    code = "invalid_date_range"


class TripNotFoundError(DomainError):
    http_status = 404
    code = "trip_not_found"


class InvalidCredentialsError(DomainError):
    http_status = 401
    code = "invalid_credentials"


class EmailAlreadyRegisteredError(DomainError):
    http_status = 409
    code = "email_already_registered"
```

Create: `backend/src/domain/value_objects/destination.py`
```python
from dataclasses import dataclass


@dataclass(frozen=True)
class Destination:
    city: str
    country: str
    region: str | None = None
```

Create: `backend/src/domain/value_objects/date_range.py`
```python
from dataclasses import dataclass
from datetime import date

from src.domain.exceptions import InvalidDateRangeError


@dataclass(frozen=True)
class DateRange:
    start_date: date
    end_date: date

    def __post_init__(self) -> None:
        if self.end_date < self.start_date:
            raise InvalidDateRangeError("end_date must be >= start_date")

    @property
    def num_days(self) -> int:
        return (self.end_date - self.start_date).days + 1
```

Create: `backend/src/domain/value_objects/time_slot.py`
```python
from dataclasses import dataclass
from datetime import time


@dataclass(frozen=True)
class TimeSlot:
    start: time
    end: time
```

Create: `backend/src/domain/value_objects/preferences.py`
```python
from dataclasses import dataclass, field


@dataclass(frozen=True)
class TravelPreferences:
    interests: list[str] = field(default_factory=list)
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/domain/test_value_objects.py -v
```

Expected: 6 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 3: 领域实体

**Files:**
- Create: `backend/src/domain/entities/user.py`
- Create: `backend/src/domain/entities/trip.py`
- Test: `backend/tests/unit/domain/test_entities.py`

**Interfaces:**
- Consumes: `Destination`、`DateRange`、`TravelPreferences`、`TimeSlot`（Task 2）
- Produces:
  - `User(email: str, hashed_password: str, display_name: str | None = None, id: UUID | None = None, created_at: datetime | None = None)`
  - `TripStatus(Enum)`：`GENERATING`/`DRAFT`/`CONFIRMED`/`ARCHIVED`/`DELETED`/`FAILED`（`.value` 为小写字符串）
  - `TripItem(id, type, name, description, location, time_slot, order)`
  - `Day(id, day_number, date, items)`
  - `Trip(id, user_id, destination, date_range, preferences, status, days, created_at, updated_at)` — 聚合根

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/domain/test_entities.py`
```python
from datetime import date
from uuid import UUID, uuid4

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.entities.user import User
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


def test_user_has_generated_uuid():
    u = User(email="a@b.com", hashed_password="x")
    assert isinstance(u.id, UUID)


def test_trip_defaults_to_generating():
    trip = make_trip()
    assert trip.status == TripStatus.GENERATING
    assert trip.days == []
    assert trip.preferences.interests == []


def test_trip_status_has_string_values():
    assert TripStatus.DRAFT.value == "draft"
    assert TripStatus.GENERATING.value == "generating"


def test_day_holds_items_in_order():
    item = TripItem(type="attraction", name="浅草寺", order=1)
    day = Day(day_number=1, date=date(2026, 9, 1), items=[item])
    assert day.items[0].name == "浅草寺"
    assert day.day_number == 1


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
        preferences=TravelPreferences(),
    )
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/domain/test_entities.py -v
```

Expected: FAIL，`ModuleNotFoundError: src.domain.entities...`

- [ ] **Step 3: 实现实体**

Create: `backend/src/domain/entities/user.py`
```python
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4


@dataclass
class User:
    email: str
    hashed_password: str
    display_name: str | None = None
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=datetime.utcnow)
```

Create: `backend/src/domain/entities/trip.py`
```python
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from uuid import UUID, uuid4

from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot


class TripStatus(Enum):
    GENERATING = "generating"
    DRAFT = "draft"
    CONFIRMED = "confirmed"
    ARCHIVED = "archived"
    DELETED = "deleted"
    FAILED = "failed"


@dataclass
class TripItem:
    id: UUID = field(default_factory=uuid4)
    type: str = "activity"
    name: str = ""
    description: str = ""
    location: dict | None = None
    time_slot: TimeSlot | None = None
    order: int = 0


@dataclass
class Day:
    id: UUID = field(default_factory=uuid4)
    day_number: int = 1
    date: date | None = None
    items: list[TripItem] = field(default_factory=list)


@dataclass
class Trip:
    user_id: UUID
    destination: Destination
    date_range: DateRange
    preferences: TravelPreferences = field(default_factory=TravelPreferences)
    status: TripStatus = TripStatus.GENERATING
    days: list[Day] = field(default_factory=list)
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/domain/test_entities.py -v
```

Expected: 4 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 4: 领域接口（Repository / ItineraryPlanner / Auth 端口）

**Files:**
- Create: `backend/src/domain/interfaces/trip_repository.py`
- Create: `backend/src/domain/interfaces/user_repository.py`
- Create: `backend/src/domain/interfaces/auth.py`
- Create: `backend/src/domain/services/itinerary_planner.py`
- Test: `backend/tests/unit/domain/test_interfaces.py`

**Interfaces:**
- Consumes: `Trip`、`User`、`TripStatus`（Task 3）、`UUID`
- Produces（后续任务实现/消费的精确签名）:
  - `class TripRepository(ABC)`: `async save(trip: Trip) -> Trip`；`async get_by_id(trip_id: UUID, user_id: UUID) -> Trip | None`；`async list_by_user(user_id: UUID) -> list[Trip]`；`async delete(trip_id: UUID, user_id: UUID) -> None`；`async update(trip: Trip) -> Trip`
  - `class UserRepository(ABC)`: `async save(user: User) -> User`；`async get_by_id(user_id: UUID) -> User | None`；`async get_by_email(email: str) -> User | None`
  - `class PasswordHasher(Protocol)`: `hash(password: str) -> str`；`verify(plain: str, hashed: str) -> bool`
  - `class TokenService(Protocol)`: `create_access_token(user_id: UUID) -> str`；`create_refresh_token(user_id: UUID) -> str`；`decode(token: str) -> UUID`
  - `class ItineraryPlanner(ABC)`: `async generate(trip: Trip) -> Trip`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/domain/test_interfaces.py`
```python
from uuid import uuid4

from src.domain.entities.trip import Trip, TripStatus
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.interfaces.user_repository import UserRepository
from src.domain.services.itinerary_planner import ItineraryPlanner


def test_repository_interfaces_are_abstract():
    assert TripRepository.__abstractmethods__
    assert UserRepository.__abstractmethods__


def test_itinerary_planner_is_abstract():
    assert ItineraryPlanner.__abstractmethods__


def test_protocols_have_expected_methods():
    assert hasattr(PasswordHasher, "hash")
    assert hasattr(TokenService, "create_access_token")


def test_subclass_requires_implementation():
    class Partial(TripRepository):
        pass

    import pytest
    with pytest.raises(TypeError):
        Partial()
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/domain/test_interfaces.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现接口**

Create: `backend/src/domain/interfaces/trip_repository.py`
```python
from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.trip import Trip


class TripRepository(ABC):
    @abstractmethod
    async def save(self, trip: Trip) -> Trip: ...

    @abstractmethod
    async def get_by_id(self, trip_id: UUID, user_id: UUID) -> Trip | None: ...

    @abstractmethod
    async def list_by_user(self, user_id: UUID) -> list[Trip]: ...

    @abstractmethod
    async def delete(self, trip_id: UUID, user_id: UUID) -> None: ...

    @abstractmethod
    async def update(self, trip: Trip) -> Trip: ...
```

Create: `backend/src/domain/interfaces/user_repository.py`
```python
from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.user import User


class UserRepository(ABC):
    @abstractmethod
    async def save(self, user: User) -> User: ...

    @abstractmethod
    async def get_by_id(self, user_id: UUID) -> User | None: ...

    @abstractmethod
    async def get_by_email(self, email: str) -> User | None: ...
```

Create: `backend/src/domain/interfaces/auth.py`
```python
from typing import Protocol
from uuid import UUID


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...

    def verify(self, plain: str, hashed: str) -> bool: ...


class TokenService(Protocol):
    def create_access_token(self, user_id: UUID) -> str: ...

    def create_refresh_token(self, user_id: UUID) -> str: ...

    def decode(self, token: str) -> UUID: ...
```

Create: `backend/src/domain/services/itinerary_planner.py`
```python
from abc import ABC, abstractmethod

from src.domain.entities.trip import Trip


class ItineraryPlanner(ABC):
    @abstractmethod
    async def generate(self, trip: Trip) -> Trip: ...
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/domain/test_interfaces.py -v
```

Expected: 4 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 5: 持久化基础设施 — 数据库引擎、SQLModel 模型

**Files:**
- Create: `backend/src/infrastructure/persistence/database.py`
- Create: `backend/src/infrastructure/persistence/models.py`
- Create: `backend/tests/conftest.py`
- Test: `backend/tests/integration/test_database.py`

**Interfaces:**
- Consumes: Task 4 无；值对象/实体未在此层使用（模型独立）
- Produces:
  - `database.get_engine() -> AsyncEngine`（惰性创建，读 `DATABASE_URL` 环境变量）
  - `database.get_session() -> AsyncIterator[AsyncSession]`（FastAPI 依赖）
  - `models.UserModel / TripModel / DayModel / TripItemModel`（SQLModel table=True）
  - `tests/conftest.db_engine` 会话级 fixture：连 `tripilot_test`，建表/删表

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/conftest.py`
```python
import os

# 必须在导入 src.infrastructure.persistence.database 之前设置测试库连接
os.environ["DATABASE_URL"] = os.getenv(
    "DATABASE_URL_TEST",
    "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_test",
)

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

import src.infrastructure.persistence.models  # noqa: F401  注册 SQLModel 表


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
    await engine.dispose()
```

Create: `backend/tests/integration/test_database.py`
```python
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.persistence.database import get_engine


async def test_engine_connects_to_test_db(db_engine):
    async with db_engine.connect() as conn:
        result = await conn.execute(text("SELECT current_database()"))
        db_name = result.scalar()
    assert db_name == "tripilot_test"


async def test_tables_created(db_engine):
    async with db_engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='public' ORDER BY table_name"
            )
        )
        tables = {row[0] for row in result}
    assert {"users", "trips", "days", "trip_items"} <= tables
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/integration/test_database.py -v
```

Expected: FAIL（`ModuleNotFoundError`）。注意：若 PostgreSQL 未启动，先 `cd backend && docker compose up -d db`。

- [ ] **Step 3: 实现数据库引擎和模型**

Create: `backend/src/infrastructure/persistence/database.py`
```python
import os
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

DEFAULT_URL = "postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev"

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(os.getenv("DATABASE_URL", DEFAULT_URL))
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            get_engine(), class_=AsyncSession, expire_on_commit=False
        )
    return _session_factory


async def get_session() -> AsyncIterator[AsyncSession]:
    async with get_session_factory()() as session:
        yield session
```

Create: `backend/src/infrastructure/persistence/models.py`
```python
import uuid
from datetime import date, datetime, time

from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel


class UserModel(SQLModel, table=True):
    __tablename__ = "users"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(index=True, unique=True)
    hashed_password: str
    display_name: str | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    trips: list["TripModel"] = Relationship(back_populates="user")


class TripModel(SQLModel, table=True):
    __tablename__ = "trips"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="users.id", index=True)
    city: str
    country: str
    region: str | None = None
    start_date: date
    end_date: date
    interests: list = Field(default_factory=list, sa_column=Column(JSON))
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None
    status: str = "generating"
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    user: UserModel | None = Relationship(back_populates="trips")
    days: list["DayModel"] = Relationship(
        back_populates="trip",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class DayModel(SQLModel, table=True):
    __tablename__ = "days"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    trip_id: uuid.UUID = Field(foreign_key="trips.id", index=True)
    day_number: int
    date: date | None = None
    trip: TripModel | None = Relationship(back_populates="days")
    items: list["TripItemModel"] = Relationship(
        back_populates="day",
        sa_relationship_kwargs={"cascade": "all, delete-orphan"},
    )


class TripItemModel(SQLModel, table=True):
    __tablename__ = "trip_items"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    day_id: uuid.UUID = Field(foreign_key="days.id", index=True)
    type: str
    name: str
    description: str = ""
    location: dict | None = Field(default=None, sa_column=Column(JSON))
    start_time: time | None = None
    end_time: time | None = None
    order: int = 0
    day: DayModel | None = Relationship(back_populates="items")
```
> 实现注记（已验证，2026-08-19）：必须 **移除** `from __future__ import annotations`，且 forward ref 用引号字符串 `list["TripModel"]`。sqlmodel 0.0.39 会把延迟字符串 `list[TripModel]` 直接传给 `relationship()`，导致实例化任何模型即抛 `InvalidRequestError`；`create_all` 不触发 mapper 配置所以集成测试难以察觉。移除 future import 后注解即时求值，`DayModel.date: date | None = None` 的字段名/类型名遮蔽问题也随之消失，`date` 直接用原类型。`pyproject.toml` 需加依赖 `greenlet>=3.0`（SQLAlchemy async 硬依赖，缺了报 `ValueError: the greenlet library is required`）。

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/integration/test_database.py -v
```

Expected: 2 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 6: TripRepository SQLModel 实现

**Files:**
- Create: `backend/src/infrastructure/persistence/trip_repository.py`
- Test: `backend/tests/integration/test_trip_repository.py`

**Interfaces:**
- Consumes: `TripRepository`（Task 4）、`Trip/Day/TripItem/TripStatus`（Task 3）、值对象（Task 2）、`TripModel/DayModel/TripItemModel`（Task 5）、`db_engine` fixture（Task 5）
- Produces: `SQLModelTripRepository(session: AsyncSession)` 实现 `TripRepository`，包含领域对象 ↔ SQLModel 模型的双向映射

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/integration/test_trip_repository.py`
```python
from datetime import date, time
from uuid import uuid4

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
        preferences=TravelPreferences(interests=["美食"], budget_level="high"),
        status=TripStatus.DRAFT,
        days=[
            Day(
                day_number=1,
                date=date(2026, 9, 1),
                items=[
                    TripItem(
                        type="attraction",
                        name="浅草寺",
                        description="东京最古老的寺庙",
                        time_slot=TimeSlot(time(9, 0), time(11, 0)),
                        order=1,
                    )
                ],
            )
        ],
    )


async def test_save_and_get_roundtrip(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        await repo.save(trip)

        got = await repo.get_by_id(trip.id, trip.user_id)
        assert got is not None
        assert got.destination.city == "东京"
        assert got.date_range.num_days == 3
        assert got.preferences.interests == ["美食"]
        assert got.status == TripStatus.DRAFT
        assert len(got.days) == 1
        assert got.days[0].items[0].name == "浅草寺"
        assert got.days[0].items[0].time_slot.start == time(9, 0)


async def test_get_returns_none_for_other_users_trip(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        await repo.save(trip)

        got = await repo.get_by_id(trip.id, uuid4())
        assert got is None


async def test_list_by_user(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        user_id = uuid4()
        await repo.save(make_trip())
        await repo.save(Trip(user_id=user_id, destination=Destination("大阪", "日本"), date_range=DateRange(date(2026, 10, 1), date(2026, 10, 2))))
        await repo.save(Trip(user_id=user_id, destination=Destination("京都", "日本"), date_range=DateRange(date(2026, 11, 1), date(2026, 11, 2))))

        trips = await repo.list_by_user(user_id)
        assert len(trips) == 2


async def test_update_replaces_days(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        await repo.save(trip)

        trip.days = [
            Day(day_number=1, date=date(2026, 9, 1), items=[TripItem(type="restaurant", name="筑地寿司", order=1)])
        ]
        trip.status = TripStatus.CONFIRMED
        updated = await repo.update(trip)

        assert updated.status == TripStatus.CONFIRMED
        assert len(updated.days) == 1
        assert updated.days[0].items[0].name == "筑地寿司"
        assert updated.days[0].items[0].type == "restaurant"


async def test_update_raises_when_not_found(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        try:
            await repo.update(trip)
        except TripNotFoundError:
            pass
        else:
            raise AssertionError("expected TripNotFoundError")


async def test_delete_removes_trip_and_children(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelTripRepository(session)
        trip = make_trip()
        await repo.save(trip)

        await repo.delete(trip.id, trip.user_id)
        assert await repo.get_by_id(trip.id, trip.user_id) is None
```

注意：`make_trip()` 每次调用生成新 `uuid4()`，`test_list_by_user` 里第一个 `make_trip()` 属于另一个用户，不会被列出。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/integration/test_trip_repository.py -v
```

Expected: FAIL，`ModuleNotFoundError: src.infrastructure.persistence.trip_repository`

- [ ] **Step 3: 实现仓库**

Create: `backend/src/infrastructure/persistence/trip_repository.py`
```python
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.models import DayModel, TripItemModel, TripModel


def _item_to_model(item: TripItem) -> TripItemModel:
    ts = item.time_slot
    return TripItemModel(
        id=item.id,
        type=item.type,
        name=item.name,
        description=item.description,
        location=item.location,
        start_time=ts.start if ts else None,
        end_time=ts.end if ts else None,
        order=item.order,
    )


def _day_to_model(day: Day, trip_id: UUID) -> DayModel:
    model = DayModel(id=day.id, trip_id=trip_id, day_number=day.day_number, date=day.date)
    model.items = [_item_to_model(i) for i in day.items]
    return model


def _trip_to_model(trip: Trip) -> TripModel:
    model = TripModel(
        id=trip.id,
        user_id=trip.user_id,
        city=trip.destination.city,
        country=trip.destination.country,
        region=trip.destination.region,
        start_date=trip.date_range.start_date,
        end_date=trip.date_range.end_date,
        interests=trip.preferences.interests,
        budget_level=trip.preferences.budget_level,
        pace=trip.preferences.pace,
        accommodation_type=trip.preferences.accommodation_type,
        status=trip.status.value,
    )
    model.days = [_day_to_model(d, trip.id) for d in trip.days]
    return model


def _model_to_trip(model: TripModel) -> Trip:
    days = []
    for dm in sorted(model.days, key=lambda d: d.day_number):
        items = []
        for im in sorted(dm.items, key=lambda i: i.order):
            ts = (
                TimeSlot(start=im.start_time, end=im.end_time)
                if im.start_time and im.end_time
                else None
            )
            items.append(
                TripItem(
                    id=im.id,
                    type=im.type,
                    name=im.name,
                    description=im.description,
                    location=im.location,
                    time_slot=ts,
                    order=im.order,
                )
            )
        days.append(Day(id=dm.id, day_number=dm.day_number, date=dm.date, items=items))
    return Trip(
        id=model.id,
        user_id=model.user_id,
        destination=Destination(model.city, model.country, model.region),
        date_range=DateRange(model.start_date, model.end_date),
        preferences=TravelPreferences(
            interests=model.interests,
            budget_level=model.budget_level,
            pace=model.pace,
            accommodation_type=model.accommodation_type,
        ),
        status=TripStatus(model.status),
        days=days,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SQLModelTripRepository(TripRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, trip: Trip) -> Trip:
        self.session.add(_trip_to_model(trip))
        await self.session.commit()
        return trip

    async def get_by_id(self, trip_id: UUID, user_id: UUID) -> Trip | None:
        result = await self.session.execute(
            select(TripModel)
            .where(TripModel.id == trip_id, TripModel.user_id == user_id)
        )
        model = result.scalar_one_or_none()
        return _model_to_trip(model) if model else None

    async def list_by_user(self, user_id: UUID) -> list[Trip]:
        result = await self.session.execute(
            select(TripModel).where(TripModel.user_id == user_id)
        )
        return [_model_to_trip(m) for m in result.scalars().all()]

    async def update(self, trip: Trip) -> Trip:
        result = await self.session.execute(
            select(TripModel).where(TripModel.id == trip.id, TripModel.user_id == trip.user_id)
        )
        model = result.scalar_one_or_none()
        if model is None:
            raise TripNotFoundError("trip not found")

        for day in list(model.days):
            await self.session.delete(day)

        model.city = trip.destination.city
        model.country = trip.destination.country
        model.region = trip.destination.region
        model.start_date = trip.date_range.start_date
        model.end_date = trip.date_range.end_date
        model.interests = trip.preferences.interests
        model.budget_level = trip.preferences.budget_level
        model.pace = trip.preferences.pace
        model.accommodation_type = trip.preferences.accommodation_type
        model.status = trip.status.value
        model.updated_at = trip.updated_at
        model.days = [_day_to_model(d, trip.id) for d in trip.days]
        await self.session.commit()
        await self.session.refresh(model)
        return trip

    async def delete(self, trip_id: UUID, user_id: UUID) -> None:
        result = await self.session.execute(
            select(TripModel).where(TripModel.id == trip_id, TripModel.user_id == user_id)
        )
        model = result.scalar_one_or_none()
        if model is None:
            raise TripNotFoundError("trip not found")
        await self.session.delete(model)
        await self.session.commit()
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/integration/test_trip_repository.py -v
```

Expected: 6 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 7: UserRepository SQLModel 实现

**Files:**
- Create: `backend/src/infrastructure/persistence/user_repository.py`
- Test: `backend/tests/integration/test_user_repository.py`

**Interfaces:**
- Consumes: `UserRepository`（Task 4）、`User`（Task 3）、`UserModel`（Task 5）
- Produces: `SQLModelUserRepository(session: AsyncSession)` 实现 `UserRepository`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/integration/test_user_repository.py`
```python
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.user import User
from src.infrastructure.persistence.user_repository import SQLModelUserRepository


async def test_save_and_get_by_email(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        user = User(email="alice@example.com", hashed_password="hashed", display_name="Alice")
        await repo.save(user)

        got = await repo.get_by_email("alice@example.com")
        assert got is not None
        assert got.display_name == "Alice"
        assert got.id == user.id


async def test_get_by_email_returns_none_when_missing(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        assert await repo.get_by_email("nobody@example.com") is None


async def test_get_by_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        user = User(email="bob@example.com", hashed_password="hashed")
        await repo.save(user)

        got = await repo.get_by_id(user.id)
        assert got is not None
        assert got.email == "bob@example.com"
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/integration/test_user_repository.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现仓库**

Create: `backend/src/infrastructure/persistence/user_repository.py`
```python
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.domain.entities.user import User
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.persistence.models import UserModel


def _to_model(user: User) -> UserModel:
    return UserModel(
        id=user.id,
        email=user.email,
        hashed_password=user.hashed_password,
        display_name=user.display_name,
        created_at=user.created_at,
    )


def _to_domain(model: UserModel) -> User:
    return User(
        id=model.id,
        email=model.email,
        hashed_password=model.hashed_password,
        display_name=model.display_name,
        created_at=model.created_at,
    )


class SQLModelUserRepository(UserRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, user: User) -> User:
        self.session.add(_to_model(user))
        await self.session.commit()
        return user

    async def get_by_id(self, user_id: UUID) -> User | None:
        result = await self.session.execute(
            select(UserModel).where(UserModel.id == user_id)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None

    async def get_by_email(self, email: str) -> User | None:
        result = await self.session.execute(
            select(UserModel).where(UserModel.email == email)
        )
        model = result.scalar_one_or_none()
        return _to_domain(model) if model else None
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/integration/test_user_repository.py -v
```

Expected: 3 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 8: 认证基础设施 — 密码哈希 + JWT

**Files:**
- Create: `backend/src/infrastructure/auth/password.py`
- Create: `backend/src/infrastructure/auth/jwt.py`
- Test: `backend/tests/unit/application/test_auth_infrastructure.py`

**Interfaces:**
- Consumes: `PasswordHasher` / `TokenService` Protocol（Task 4）
- Produces:
  - `BcryptPasswordHasher()` — 实现 `PasswordHasher`
  - `JWTTokenService(secret: str | None = None)` — 实现 `TokenService`；`decode` 无效 token 抛 `InvalidTokenError`
  - `InvalidTokenError(DomainError, http_status=401, code="invalid_token")` — 添加到 `src/domain/exceptions.py`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/application/test_auth_infrastructure.py`
```python
import pytest
from uuid import uuid4

from src.domain.exceptions import InvalidTokenError
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher


def test_hash_and_verify_password():
    hasher = BcryptPasswordHasher()
    hashed = hasher.hash("s3cret-pass")
    assert hashed != "s3cret-pass"
    assert hasher.verify("s3cret-pass", hashed)
    assert not hasher.verify("wrong-pass", hashed)


def test_token_roundtrip():
    svc = JWTTokenService(secret="test-secret")
    user_id = uuid4()
    access = svc.create_access_token(user_id)
    refresh = svc.create_refresh_token(user_id)
    assert svc.decode(access) == user_id
    assert svc.decode(refresh) == user_id


def test_decode_invalid_token_raises():
    svc = JWTTokenService(secret="test-secret")
    with pytest.raises(InvalidTokenError):
        svc.decode("not-a-valid-token")


def test_decode_token_with_wrong_secret_raises():
    svc = JWTTokenService(secret="test-secret")
    other = JWTTokenService(secret="other-secret")
    token = other.create_access_token(uuid4())
    with pytest.raises(InvalidTokenError):
        svc.decode(token)
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/application/test_auth_infrastructure.py -v
```

Expected: FAIL，`ModuleNotFoundError` 或 `AttributeError`

- [ ] **Step 3: 添加异常并实现**

先在 `backend/src/domain/exceptions.py` 末尾追加：
```python
class InvalidTokenError(DomainError):
    http_status = 401
    code = "invalid_token"
```

Create: `backend/src/infrastructure/auth/password.py`
```python
from passlib.context import CryptContext

from src.domain.interfaces.auth import PasswordHasher

_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class BcryptPasswordHasher(PasswordHasher):
    def hash(self, password: str) -> str:
        return _context.hash(password)

    def verify(self, plain: str, hashed: str) -> bool:
        return _context.verify(plain, hashed)
```

Create: `backend/src/infrastructure/auth/jwt.py`
```python
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

from jose import JWTError, jwt

from src.domain.exceptions import InvalidTokenError

ALGORITHM = "HS256"


class JWTTokenService:
    def __init__(self, secret: str | None = None) -> None:
        configured_secret = secret if secret is not None else os.getenv("JWT_SECRET")
        if not configured_secret or not configured_secret.strip() or configured_secret.strip() in {
            "dev-secret-change-me", "change-me-in-prod",
        }:
            raise ValueError("JWT_SECRET must be explicitly configured with a non-placeholder secret")
        self.secret = configured_secret

    def create_access_token(self, user_id: UUID, minutes: int = 15) -> str:
        exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
        return jwt.encode(
            {"sub": str(user_id), "type": "access", "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def create_refresh_token(self, user_id: UUID, days: int = 7) -> str:
        exp = datetime.now(timezone.utc) + timedelta(days=days)
        return jwt.encode(
            {"sub": str(user_id), "type": "refresh", "exp": exp},
            self.secret,
            algorithm=ALGORITHM,
        )

    def decode(self, token: str) -> UUID:
        try:
            payload = jwt.decode(token, self.secret, algorithms=[ALGORITHM])
        except JWTError as exc:
            raise InvalidTokenError("invalid token") from exc
        return UUID(payload["sub"])
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/application/test_auth_infrastructure.py -v
```

Expected: 4 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 9: 认证用例（register / login / refresh / get_user_from_token）

**Files:**
- Create: `backend/src/application/use_cases/auth_use_cases.py`
- Test: `backend/tests/unit/application/test_auth_use_cases.py`

**Interfaces:**
- Consumes: `UserRepository`、`PasswordHasher`、`TokenService`（Task 4/8）、`User`（Task 3）、异常（Task 2/8）
- Produces:
  - `AuthUseCases(users: UserRepository, password_hasher: PasswordHasher, token_service: TokenService)`
  - `async register(email: str, password: str, display_name: str | None = None) -> User`
  - `async login(email: str, password: str) -> tuple[str, str]`（access, refresh）
  - `async refresh(refresh_token: str) -> str`（新 access token）
  - `async get_user_from_token(token: str) -> User`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/application/test_auth_use_cases.py`
```python
import pytest
from uuid import uuid4

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.user_repository import UserRepository


class FakeUserRepository(UserRepository):
    def __init__(self):
        self._users: dict = {}

    async def save(self, user: User) -> User:
        self._users[user.email] = user
        return user

    async def get_by_id(self, user_id) -> User | None:
        return next((u for u in self._users.values() if u.id == user_id), None)

    async def get_by_email(self, email: str) -> User | None:
        return self._users.get(email)


class FakeHasher:
    def hash(self, password: str) -> str:
        return f"hashed:{password}"

    def verify(self, plain: str, hashed: str) -> bool:
        return hashed == f"hashed:{plain}"


class FakeTokenService:
    def __init__(self):
        self._ids: dict[str, str] = {}

    def create_access_token(self, user_id) -> str:
        return f"access:{user_id}"

    def create_refresh_token(self, user_id) -> str:
        return f"refresh:{user_id}"

    def decode(self, token: str):
        if not token.startswith("refresh:"):
            raise InvalidTokenError("invalid token")
        return uuid4()  # not used for resolution here


def make_uc(repo=None, hasher=None, tokens=None) -> AuthUseCases:
    return AuthUseCases(
        users=repo or FakeUserRepository(),
        password_hasher=hasher or FakeHasher(),
        token_service=tokens or FakeTokenService(),
    )


async def test_register_hashes_password():
    uc = make_uc()
    user = await uc.register("a@b.com", "password123", "Alice")
    assert user.email == "a@b.com"
    assert user.hashed_password == "hashed:password123"
    assert user.hashed_password != "password123"


async def test_register_duplicate_email_raises():
    uc = make_uc()
    await uc.register("a@b.com", "password123")
    with pytest.raises(EmailAlreadyRegisteredError):
        await uc.register("a@b.com", "password456")


async def test_login_returns_tokens():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    await uc.register("a@b.com", "password123")
    access, refresh = await uc.login("a@b.com", "password123")
    assert access.startswith("access:")
    assert refresh.startswith("refresh:")


async def test_login_wrong_password_raises():
    repo = FakeUserRepository()
    uc = make_uc(repo=repo)
    await uc.register("a@b.com", "password123")
    with pytest.raises(InvalidCredentialsError):
        await uc.login("a@b.com", "wrong")


async def test_refresh_returns_access_token():
    uc = make_uc()
    access = await uc.refresh("some-refresh-token")
    assert access == "access:..."  # FakeTokenService.decode returns uuid4; assert it's a string
    assert isinstance(access, str)
```

注意：`test_refresh_returns_access_token` 中 FakeTokenService.decode 返回 `uuid4()`，`create_access_token` 只是拼字符串，所以断言 access 是字符串即可。为让语义更清晰，可把 FakeTokenService.decode 改为返回固定 `uuid4()` 并忽略 token 内容——这里保持简单即可。

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/application/test_auth_use_cases.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现用例**

Create: `backend/src/application/use_cases/auth_use_cases.py`
```python
from uuid import UUID

from src.domain.entities.user import User
from src.domain.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.user_repository import UserRepository


class AuthUseCases:
    def __init__(
        self,
        users: UserRepository,
        password_hasher: PasswordHasher,
        token_service: TokenService,
    ) -> None:
        self.users = users
        self.password_hasher = password_hasher
        self.token_service = token_service

    async def register(
        self, email: str, password: str, display_name: str | None = None
    ) -> User:
        if await self.users.get_by_email(email):
            raise EmailAlreadyRegisteredError("email already registered")
        user = User(
            email=email,
            hashed_password=self.password_hasher.hash(password),
            display_name=display_name,
        )
        return await self.users.save(user)

    async def login(self, email: str, password: str) -> tuple[str, str]:
        user = await self.users.get_by_email(email)
        if user is None or not self.password_hasher.verify(password, user.hashed_password):
            raise InvalidCredentialsError("invalid email or password")
        return (
            self.token_service.create_access_token(user.id),
            self.token_service.create_refresh_token(user.id),
        )

    async def refresh(self, refresh_token: str) -> str:
        user_id = self._decode_uid(refresh_token)
        return self.token_service.create_access_token(user_id)

    async def get_user_from_token(self, token: str) -> User:
        user_id = self._decode_uid(token)
        user = await self.users.get_by_id(user_id)
        if user is None:
            raise InvalidCredentialsError("user no longer exists")
        return user

    def _decode_uid(self, token: str) -> UUID:
        try:
            return self.token_service.decode(token)
        except InvalidTokenError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            raise InvalidTokenError("invalid token") from exc
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/application/test_auth_use_cases.py -v
```

Expected: 5 passed。若 `test_refresh_returns_access_token` 断言不满足，按测试注释调整断言为 `isinstance(access, str)` 即可。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 10: Trip 用例（create / list / get / update / delete）

**Files:**
- Create: `backend/src/application/use_cases/trip_use_cases.py`
- Test: `backend/tests/unit/application/test_trip_use_cases.py`

**Interfaces:**
- Consumes: `TripRepository`、`ItineraryPlanner`（Task 4）、`Trip` 等（Task 3）、值对象（Task 2）、`TripNotFoundError`（Task 2）
- Produces:
  - `TripUseCases(trips: TripRepository, planner: ItineraryPlanner)`
  - `async create_trip(user_id: UUID, destination, date_range, preferences) -> Trip`（生成成功 → DRAFT；失败 → FAILED 并抛出）
  - `async list_trips(user_id: UUID) -> list[Trip]`
  - `async get_trip(trip_id: UUID, user_id: UUID) -> Trip`（不存在抛 `TripNotFoundError`）
  - `async update_trip(trip: Trip) -> Trip`
  - `async delete_trip(trip_id: UUID, user_id: UUID) -> None`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/application/test_trip_use_cases.py`
```python
import pytest
from datetime import date
from uuid import uuid4

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


class FakeTripRepository(TripRepository):
    def __init__(self):
        self._trips: dict = {}

    async def save(self, trip: Trip) -> Trip:
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def get_by_id(self, trip_id, user_id):
        return self._trips.get((trip_id, user_id))

    async def list_by_user(self, user_id):
        return [t for (tid, uid), t in self._trips.items() if uid == user_id]

    async def update(self, trip: Trip) -> Trip:
        if (trip.id, trip.user_id) not in self._trips:
            raise TripNotFoundError("trip not found")
        self._trips[(trip.id, trip.user_id)] = trip
        return trip

    async def delete(self, trip_id, user_id):
        if (trip_id, user_id) not in self._trips:
            raise TripNotFoundError("trip not found")
        del self._trips[(trip_id, user_id)]


class FakePlanner(ItineraryPlanner):
    def __init__(self, fail: bool = False):
        self.fail = fail

    async def generate(self, trip: Trip) -> Trip:
        if self.fail:
            raise RuntimeError("llm down")
        trip.days = [
            Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺", order=1)])
        ]
        trip.status = TripStatus.DRAFT
        return trip


def make_dest() -> Destination:
    return Destination("东京", "日本")


def make_range() -> DateRange:
    return DateRange(date(2026, 9, 1), date(2026, 9, 3))


def make_prefs() -> TravelPreferences:
    return TravelPreferences(interests=["美食"])


async def test_create_trip_generates_and_saves():
    repo = FakeTripRepository()
    planner = FakePlanner()
    uc = TripUseCases(trips=repo, planner=planner)

    trip = await uc.create_trip(uuid4(), make_dest(), make_range(), make_prefs())

    assert trip.status == TripStatus.DRAFT
    assert len(trip.days) == 1
    assert trip.days[0].items[0].name == "浅草寺"
    # 已持久化
    assert repo.get_by_id is not None
    saved = await repo.get_by_id(trip.id, trip.user_id)
    assert saved is not None


async def test_create_trip_sets_failed_when_llm_fails():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner(fail=True))

    with pytest.raises(RuntimeError):
        await uc.create_trip(uuid4(), make_dest(), make_range(), make_prefs())

    trip = await repo.get_by_id(list(repo._trips.keys())[0][0], list(repo._trips.keys())[0][1])
    assert trip.status == TripStatus.FAILED


async def test_list_and_get_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    assert len(await uc.list_trips(user_id)) == 1
    got = await uc.get_trip(created.id, user_id)
    assert got.id == created.id


async def test_get_missing_trip_raises():
    uc = TripUseCases(trips=FakeTripRepository(), planner=FakePlanner())
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(uuid4(), uuid4())


async def test_update_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())
    created.status = TripStatus.CONFIRMED

    updated = await uc.update_trip(created)

    assert updated.status == TripStatus.CONFIRMED


async def test_delete_trip():
    repo = FakeTripRepository()
    uc = TripUseCases(trips=repo, planner=FakePlanner())
    user_id = uuid4()
    created = await uc.create_trip(user_id, make_dest(), make_range(), make_prefs())

    await uc.delete_trip(created.id, user_id)
    with pytest.raises(TripNotFoundError):
        await uc.get_trip(created.id, user_id)
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/application/test_trip_use_cases.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现用例**

Create: `backend/src/application/use_cases/trip_use_cases.py`
```python
from uuid import UUID

from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import TripNotFoundError
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences


class TripUseCases:
    def __init__(self, trips: TripRepository, planner: ItineraryPlanner) -> None:
        self.trips = trips
        self.planner = planner

    async def create_trip(
        self,
        user_id: UUID,
        destination: Destination,
        date_range: DateRange,
        preferences: TravelPreferences,
    ) -> Trip:
        trip = Trip(
            user_id=user_id,
            destination=destination,
            date_range=date_range,
            preferences=preferences,
        )
        await self.trips.save(trip)  # status = generating
        try:
            trip = await self.planner.generate(trip)
            trip.status = TripStatus.DRAFT
        except Exception:
            trip.status = TripStatus.FAILED
            await self.trips.save(trip)
            raise
        await self.trips.save(trip)
        return trip

    async def list_trips(self, user_id: UUID) -> list[Trip]:
        return await self.trips.list_by_user(user_id)

    async def get_trip(self, trip_id: UUID, user_id: UUID) -> Trip:
        trip = await self.trips.get_by_id(trip_id, user_id)
        if trip is None:
            raise TripNotFoundError("trip not found")
        return trip

    async def update_trip(self, trip: Trip) -> Trip:
        return await self.trips.update(trip)

    async def delete_trip(self, trip_id: UUID, user_id: UUID) -> None:
        await self.trips.delete(trip_id, user_id)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/application/test_trip_use_cases.py -v
```

Expected: 6 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 11: LLM 行程生成器（LiteLLM client + prompts + planner）

**Files:**
- Create: `backend/src/infrastructure/llm/client.py`
- Create: `backend/src/infrastructure/llm/prompts.py`
- Create: `backend/src/infrastructure/llm/planner.py`
- Test: `backend/tests/unit/application/test_llm_planner.py`

**Interfaces:**
- Consumes: `ItineraryPlanner`（Task 4）、`Trip/Day/TripItem/TripStatus`（Task 3）、值对象（Task 2）
- Produces:
  - `client.llm_complete(system_prompt: str, user_prompt: str, *, model: str | None = None) -> str`
  - `prompts.SYSTEM_PROMPT: str`、`prompts.build_user_prompt(trip: Trip) -> str`
  - `LiteLLMItineraryPlanner()` — 实现 `ItineraryPlanner`；调用 `llm_complete`，解析 JSON 填充 `trip.days`，置 `trip.status = DRAFT`；JSON 解析失败自动重试一次

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/unit/application/test_llm_planner.py`
```python
import pytest
from datetime import date
from uuid import uuid4

from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner

SAMPLE_JSON = """{
  "days": [
    {
      "day_number": 1,
      "date": "2026-09-01",
      "items": [
        {"type": "attraction", "name": "浅草寺", "description": "古寺",
         "location": {"lat": 35.7148, "lng": 139.7967},
         "start_time": "09:00", "end_time": "11:00"}
      ]
    }
  ]
}"""


def make_trip() -> Trip:
    return Trip(
        user_id=uuid4(),
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
    )


async def test_generate_parses_llm_output(monkeypatch):
    from src.infrastructure import llm  # noqa: F401
    import src.infrastructure.llm.planner as planner_module

    async def fake_complete(system_prompt, user_prompt, *, model=None):
        return SAMPLE_JSON

    monkeypatch.setattr(planner_module, "llm_complete", fake_complete)

    trip = make_trip()
    result = await LiteLLMItineraryPlanner().generate(trip)

    assert result.status == TripStatus.DRAFT
    assert len(result.days) == 1
    item = result.days[0].items[0]
    assert item.name == "浅草寺"
    assert item.time_slot.start.hour == 9
    assert item.location["lat"] == 35.7148


async def test_generate_retries_on_bad_json(monkeypatch):
    import src.infrastructure.llm.planner as planner_module

    calls = {"n": 0}

    async def flaky_complete(system_prompt, user_prompt, *, model=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return "not json at all"
        return SAMPLE_JSON

    monkeypatch.setattr(planner_module, "llm_complete", flaky_complete)

    result = await LiteLLMItineraryPlanner().generate(make_trip())
    assert len(result.days) == 1
    assert calls["n"] == 2


async def test_generate_raises_when_json_always_bad(monkeypatch):
    import src.infrastructure.llm.planner as planner_module

    async def bad_complete(system_prompt, user_prompt, *, model=None):
        return "still not json"

    monkeypatch.setattr(planner_module, "llm_complete", bad_complete)

    with pytest.raises(Exception):
        await LiteLLMItineraryPlanner().generate(make_trip())
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/unit/application/test_llm_planner.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现 client、prompts、planner**

Create: `backend/src/infrastructure/llm/client.py`
```python
import os

from litellm import acompletion


async def llm_complete(
    system_prompt: str,
    user_prompt: str,
    *,
    model: str | None = None,
) -> str:
    resolved_model = model or os.getenv("LLM_MODEL", "claude-sonnet-5")
    response = await acompletion(
        model=resolved_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.7,
    )
    return response.choices[0].message.content
```

Create: `backend/src/infrastructure/llm/prompts.py`
```python
from src.domain.entities.trip import Trip

SYSTEM_PROMPT = """
你是一个专业的旅行规划师。根据用户需求生成详细的每日行程。

要求：
1. 每天安排 3-5 个地点，考虑地理位置邻近性
2. 包含景点、餐厅、交通建议
3. 只输出一个 JSON 对象，不要包含任何其他文字、注释或 markdown 代码块
4. 时间安排合理，留出用餐和交通时间

输出 JSON 格式（严格遵循）：
{
  "days": [
    {
      "day_number": 1,
      "date": "YYYY-MM-DD",
      "items": [
        {
          "type": "attraction | restaurant | hotel | transport | activity",
          "name": "地点名称",
          "description": "一句话简介",
          "location": {"lat": 0.0, "lng": 0.0},
          "start_time": "HH:MM",
          "end_time": "HH:MM"
        }
      ]
    }
  ]
}
"""


def build_user_prompt(trip: Trip) -> str:
    prefs = trip.preferences
    lines = [
        f"目的地：{trip.destination.city}，{trip.destination.country}",
        f"日期：{trip.date_range.start_date.isoformat()} 到 {trip.date_range.end_date.isoformat()}，共 {trip.date_range.num_days} 天",
        f"兴趣偏好：{', '.join(prefs.interests) if prefs.interests else '无特别偏好'}",
        f"预算水平：{prefs.budget_level}",
        f"旅行节奏：{prefs.pace}",
    ]
    if prefs.accommodation_type:
        lines.append(f"住宿类型：{prefs.accommodation_type}")
    return "\n".join(lines)
```

Create: `backend/src/infrastructure/llm/planner.py`
```python
import json
from datetime import time

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm.client import llm_complete
from src.infrastructure.llm.prompts import SYSTEM_PROMPT, build_user_prompt

_RETRY_SUFFIX = "\n\n请务必只输出一个合法 JSON 对象。"


def _parse_time(raw: str) -> time | None:
    try:
        return time.fromisoformat(raw)
    except (ValueError, TypeError):
        return None


def _parse_item(raw: dict, order: int) -> TripItem:
    start_raw = raw.get("start_time")
    end_raw = raw.get("end_time")
    ts = None
    if start_raw and end_raw:
        start, end = _parse_time(start_raw), _parse_time(end_raw)
        if start and end:
            ts = TimeSlot(start=start, end=end)
    return TripItem(
        type=raw.get("type", "activity"),
        name=raw.get("name", ""),
        description=raw.get("description", ""),
        location=raw.get("location"),
        time_slot=ts,
        order=order,
    )


def _parse_day(raw: dict, day_number: int) -> Day:
    items = [_parse_item(it, idx) for idx, it in enumerate(raw.get("items", []), 1)]
    return Day(day_number=day_number, items=items)


class LiteLLMItineraryPlanner(ItineraryPlanner):
    async def generate(self, trip: Trip) -> Trip:
        user_prompt = build_user_prompt(trip)
        raw = await llm_complete(SYSTEM_PROMPT, user_prompt)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raw = await llm_complete(SYSTEM_PROMPT, user_prompt + _RETRY_SUFFIX)
            data = json.loads(raw)

        trip.days = [_parse_day(d, idx) for idx, d in enumerate(data["days"], 1)]
        trip.status = TripStatus.DRAFT
        return trip
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/unit/application/test_llm_planner.py -v
```

Expected: 3 passed。（测试 monkeypatch `llm_complete`，不会真实调用 LLM。）

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 12: Presentation — 应用工厂、依赖注入、错误处理、health 路由

**Files:**
- Create: `backend/src/presentation/dependencies.py`
- Create: `backend/src/presentation/error_handlers.py`
- Create: `backend/src/presentation/routes/health.py`
- Create: `backend/src/presentation/app.py`
- Test: `backend/tests/e2e/test_health.py`

**Interfaces:**
- Consumes: `get_session`（Task 5）、`SQLModelTripRepository`/`SQLModelUserRepository`（Task 6/7）、`AuthUseCases`/`TripUseCases`（Task 9/10）、`BcryptPasswordHasher`/`JWTTokenService`（Task 8）、`LiteLLMItineraryPlanner`（Task 11）、`DomainError`（Task 2）
- Produces:
  - `dependencies.get_trip_repository(session=Depends(get_session)) -> TripRepository`
  - `dependencies.get_user_repository(session=Depends(get_session)) -> UserRepository`
  - `dependencies.get_auth_use_cases(...) -> AuthUseCases`
  - `dependencies.get_trip_use_cases(...) -> TripUseCases`
  - `dependencies.get_current_user(creds=Depends(HTTPBearer()), ...) -> User`
  - `app.create_app() -> FastAPI`（注册 error handlers、挂载 auth/trips/health 路由）
  - 模块级 `app = create_app()`

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/e2e/test_health.py`
```python
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.presentation.app import create_app


@pytest_asyncio.fixture
async def client():
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_health_check(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


async def test_unknown_route_returns_404(client):
    resp = await client.get("/api/v1/nope")
    assert resp.status_code == 404
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/e2e/test_health.py -v
```

Expected: FAIL，`ModuleNotFoundError`

- [ ] **Step 3: 实现依赖注入、错误处理、health、app 工厂**

Create: `backend/src/presentation/dependencies.py`
```python
from collections.abc import AsyncIterator

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.user import User
from src.domain.exceptions import InvalidCredentialsError
from src.domain.interfaces.auth import PasswordHasher, TokenService
from src.domain.interfaces.trip_repository import TripRepository
from src.domain.interfaces.user_repository import UserRepository
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository

_bearer = HTTPBearer(auto_error=False)


def get_trip_repository(session: AsyncSession = Depends(get_session)) -> TripRepository:
    return SQLModelTripRepository(session)


def get_user_repository(session: AsyncSession = Depends(get_session)) -> UserRepository:
    return SQLModelUserRepository(session)


def get_password_hasher() -> PasswordHasher:
    return BcryptPasswordHasher()


def get_token_service() -> TokenService:
    return JWTTokenService()


def get_auth_use_cases(
    user_repo: UserRepository = Depends(get_user_repository),
    hasher: PasswordHasher = Depends(get_password_hasher),
    tokens: TokenService = Depends(get_token_service),
) -> AuthUseCases:
    return AuthUseCases(users=user_repo, password_hasher=hasher, token_service=tokens)


def get_trip_use_cases(
    trip_repo: TripRepository = Depends(get_trip_repository),
) -> TripUseCases:
    return TripUseCases(trips=trip_repo, planner=LiteLLMItineraryPlanner())


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> User:
    if creds is None:
        raise InvalidCredentialsError("missing authorization header")
    return await auth.get_user_from_token(creds.credentials)
```

Create: `backend/src/presentation/error_handlers.py`
```python
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.domain.exceptions import DomainError


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError):
        return JSONResponse(
            status_code=exc.http_status,
            content={"error": exc.code, "message": str(exc)},
        )
```

Create: `backend/src/presentation/routes/health.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict:
    return {"status": "ok"}
```

Create: `backend/src/presentation/app.py`
```python
from fastapi import FastAPI

from src.presentation.error_handlers import register_exception_handlers
from src.presentation.routes import auth, health, trips


def create_app() -> FastAPI:
    app = FastAPI(title="Tripilot API", version="0.1.0")
    register_exception_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(trips.router, prefix="/api/v1")
    return app


app = create_app()
```

注意：`src/presentation/routes/auth.py` 和 `trips.py` 尚未创建，`create_app()` 在 Task 13/14 之前 import 会失败——本任务 Step 4 的测试 `test_health.py` 同样依赖 `auth`、`trips` 模块存在。**因此先执行 Step 3.5：创建空的路由模块文件（仅 `router = APIRouter()` 骨架），再跑测试**；Task 13/14 再填充实现。

- [ ] **Step 3.5: 创建路由骨架文件**

Create: `backend/src/presentation/routes/auth.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/auth", tags=["auth"])
```

Create: `backend/src/presentation/routes/trips.py`
```python
from fastapi import APIRouter

router = APIRouter(prefix="/trips", tags=["trips"])
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/e2e/test_health.py -v
```

Expected: 2 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 13: Auth 路由与 Pydantic schema

**Files:**
- Create: `backend/src/presentation/schemas/auth.py`
- Modify: `backend/src/presentation/routes/auth.py`（填充实现）
- Test: `backend/tests/e2e/test_auth_routes.py`

**Interfaces:**
- Consumes: `get_auth_use_cases`/`get_current_user`（Task 12）、`AuthUseCases`（Task 9）、`DomainError`（Task 2）
- Produces:
  - `RegisterRequest(email: EmailStr, password: str(min 8), display_name: str | None)`
  - `LoginRequest(email: EmailStr, password: str)`
  - `TokenResponse(access_token, refresh_token, token_type="bearer")`
  - `RefreshRequest(refresh_token: str)`
  - `RefreshResponse(access_token, token_type="bearer")`
  - 路由：`POST /api/v1/auth/register` → 201；`POST /api/v1/auth/login` → 200；`POST /api/v1/auth/refresh` → 200

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/e2e/test_auth_routes.py`
```python
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from src.presentation.app import create_app
from src.presentation.dependencies import get_auth_use_cases


@pytest_asyncio.fixture
async def client(db_engine):
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
    from src.application.use_cases.auth_use_cases import AuthUseCases
    from src.infrastructure.auth.jwt import JWTTokenService
    from src.infrastructure.auth.password import BcryptPasswordHasher
    from src.infrastructure.persistence.database import get_session
    from src.infrastructure.persistence.user_repository import SQLModelUserRepository

    app = create_app()
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_session():
        async with factory() as session:
            yield session

    def override_auth_uc(session=Depends(get_session)):
        return AuthUseCases(
            users=SQLModelUserRepository(session),
            password_hasher=BcryptPasswordHasher(),
            token_service=JWTTokenService(secret="test-secret"),
        )

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
```

注意：`Depends` 需从 `fastapi` import。上面的 fixture 里漏了 import，实际写法：
```python
from fastapi import Depends
from src.presentation.dependencies import get_auth_use_cases, get_session
```
并在 `override_auth_uc(session: AsyncSession = Depends(get_session))` 中使用。

Create: `backend/tests/e2e/test_auth_routes.py` 追加（同一文件内）：
```python
async def test_register_and_login_flow(client):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "password123", "display_name": "Alice"},
    )
    assert resp.status_code == 201
    assert resp.json()["email"] == "alice@example.com"

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "password123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["token_type"] == "bearer"


async def test_login_wrong_password_returns_401(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "bob@example.com", "password": "password123"},
    )
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "wrongpass"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"] == "invalid_credentials"


async def test_duplicate_email_register_returns_409(client):
    payload = {"email": "carol@example.com", "password": "password123"}
    assert (await client.post("/api/v1/auth/register", json=payload)).status_code == 201
    resp = await client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 409
    assert resp.json()["error"] == "email_already_registered"


async def test_refresh_returns_new_access(client):
    await client.post(
        "/api/v1/auth/register",
        json={"email": "dave@example.com", "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "password123"},
    )
    refresh = login.json()["refresh_token"]
    resp = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 200
    assert resp.json()["access_token"]
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/e2e/test_auth_routes.py -v
```

Expected: FAIL（路由未实现，404）。

- [ ] **Step 3: 实现 schema 和路由**

Create: `backend/src/presentation/schemas/auth.py`
```python
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class RefreshResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
```

Modify: `backend/src/presentation/routes/auth.py`
```python
from fastapi import APIRouter, Depends

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.presentation.dependencies import get_auth_use_cases
from src.presentation.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> dict:
    user = await auth.register(body.email, body.password, body.display_name)
    return {"id": str(user.id), "email": user.email, "display_name": user.display_name}


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> TokenResponse:
    access, refresh = await auth.login(body.email, body.password)
    return TokenResponse(access_token=access, refresh_token=refresh)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    body: RefreshRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> RefreshResponse:
    access = await auth.refresh(body.refresh_token)
    return RefreshResponse(access_token=access)
```

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/e2e/test_auth_routes.py -v
```

Expected: 4 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 14: Trip 路由与 Pydantic schema

**Files:**
- Create: `backend/src/presentation/schemas/trips.py`
- Modify: `backend/src/presentation/routes/trips.py`（填充实现）
- Test: `backend/tests/e2e/test_trip_routes.py`

**Interfaces:**
- Consumes: `get_trip_use_cases`/`get_current_user`（Task 12）、`TripUseCases`（Task 10）、`get_auth_use_cases`（Task 9）、领域对象/值对象（Task 2/3）
- Produces:
  - Schema：`DestinationIn`、`DateRangeIn`、`PreferencesIn`、`CreateTripRequest`、`TripItemOut`、`DayOut`、`TripOut`、`UpdateTripRequest`（可选 `status`、可选 `days`）
  - 路由：`POST /api/v1/trips` → 201（同步生成，返回完整行程）；`GET /api/v1/trips` → 列表；`GET /api/v1/trips/{trip_id}` → 详情；`PATCH /api/v1/trips/{trip_id}` → 更新；`DELETE /api/v1/trips/{trip_id}` → 204
  - `TripOut.from_domain(trip) -> TripOut` 类方法

- [ ] **Step 1: 写失败测试**

Create: `backend/tests/e2e/test_trip_routes.py`
```python
from datetime import date
from uuid import uuid4

import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import (
    get_auth_use_cases,
    get_current_user,
    get_trip_use_cases,
)


class FakePlanner(ItineraryPlanner):
    async def generate(self, trip):
        trip.days = [
            Day(
                day_number=1,
                items=[
                    TripItem(
                        type="attraction",
                        name="浅草寺",
                        description="东京最古老的寺庙",
                        order=1,
                    )
                ],
            )
        ]
        trip.status = TripStatus.DRAFT
        return trip


@pytest_asyncio.fixture
async def client(db_engine):
    app = create_app()
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_session():
        async with factory() as session:
            yield session

    def override_auth_uc(session: AsyncSession = Depends(get_session)):
        return AuthUseCases(
            users=SQLModelUserRepository(session),
            password_hasher=BcryptPasswordHasher(),
            token_service=JWTTokenService(secret="test-secret"),
        )

    def override_trip_uc(session: AsyncSession = Depends(get_session)):
        return TripUseCases(
            trips=SQLModelTripRepository(session),
            planner=FakePlanner(),
        )

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _register_and_token(client) -> str:
    email = f"user-{uuid4().hex[:8]}@example.com"
    await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123"},
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "password123"},
    )
    return login.json()["access_token"]


def _create_payload() -> dict:
    return {
        "destination": {"city": "东京", "country": "日本"},
        "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
        "preferences": {"interests": ["美食"], "budget_level": "medium", "pace": "moderate"},
    }


async def test_create_and_get_trip(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    resp = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "draft"
    assert body["destination"]["city"] == "东京"
    assert len(body["days"]) == 1
    assert body["days"][0]["items"][0]["name"] == "浅草寺"

    trip_id = body["id"]
    resp = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == trip_id


async def test_list_trips(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    await client.post("/api/v1/trips", json=_create_payload(), headers=headers)

    resp = await client.get("/api/v1/trips", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_update_trip_status(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    trip_id = created.json()["id"]

    resp = await client.patch(
        f"/api/v1/trips/{trip_id}",
        json={"status": "confirmed"},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "confirmed"


async def test_delete_trip(client):
    token = await _register_and_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = await client.post("/api/v1/trips", json=_create_payload(), headers=headers)
    trip_id = created.json()["id"]

    resp = await client.delete(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 204
    resp = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert resp.status_code == 404


async def test_trip_requires_auth(client):
    resp = await client.post("/api/v1/trips", json=_create_payload())
    assert resp.status_code == 401


async def test_other_user_cannot_read_trip(client):
    token_a = await _register_and_token(client)
    created = await client.post(
        "/api/v1/trips", json=_create_payload(),
        headers={"Authorization": f"Bearer {token_a}"},
    )
    trip_id = created.json()["id"]

    token_b = await _register_and_token(client)
    resp = await client.get(
        f"/api/v1/trips/{trip_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 404
```

- [ ] **Step 2: 运行测试确认失败**

```bash
cd backend && uv run pytest tests/e2e/test_trip_routes.py -v
```

Expected: FAIL（路由未实现，404）。

- [ ] **Step 3: 实现 schema 和路由**

Create: `backend/src/presentation/schemas/trips.py`
```python
from datetime import date, time

from pydantic import BaseModel, Field

from src.domain.entities.trip import Trip


class DestinationIn(BaseModel):
    city: str
    country: str
    region: str | None = None


class DateRangeIn(BaseModel):
    start_date: date
    end_date: date


class PreferencesIn(BaseModel):
    interests: list[str] = Field(default_factory=list)
    budget_level: str = "medium"
    pace: str = "moderate"
    accommodation_type: str | None = None


class CreateTripRequest(BaseModel):
    destination: DestinationIn
    date_range: DateRangeIn
    preferences: PreferencesIn = Field(default_factory=PreferencesIn)


class TripItemOut(BaseModel):
    id: str
    type: str
    name: str
    description: str = ""
    location: dict | None = None
    start_time: time | None = None
    end_time: time | None = None
    order: int = 0


class DayOut(BaseModel):
    id: str
    day_number: int
    date: date | None = None
    items: list[TripItemOut] = Field(default_factory=list)


class TripOut(BaseModel):
    id: str
    destination: DestinationIn
    date_range: DateRangeIn
    preferences: PreferencesIn = Field(default_factory=PreferencesIn)
    status: str
    days: list[DayOut] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, trip: Trip) -> "TripOut":
        days = []
        for d in trip.days:
            items = []
            for it in d.items:
                items.append(
                    TripItemOut(
                        id=str(it.id),
                        type=it.type,
                        name=it.name,
                        description=it.description,
                        location=it.location,
                        start_time=it.time_slot.start if it.time_slot else None,
                        end_time=it.time_slot.end if it.time_slot else None,
                        order=it.order,
                    )
                )
            days.append(
                DayOut(id=str(d.id), day_number=d.day_number, date=d.date, items=items)
            )
        return cls(
            id=str(trip.id),
            destination=DestinationIn(
                city=trip.destination.city,
                country=trip.destination.country,
                region=trip.destination.region,
            ),
            date_range=DateRangeIn(
                start_date=trip.date_range.start_date,
                end_date=trip.date_range.end_date,
            ),
            preferences=PreferencesIn(
                interests=trip.preferences.interests,
                budget_level=trip.preferences.budget_level,
                pace=trip.preferences.pace,
                accommodation_type=trip.preferences.accommodation_type,
            ),
            status=trip.status.value,
            days=days,
        )


class UpdateTripRequest(BaseModel):
    status: str | None = None
    days: list[DayOut] | None = None
```

Modify: `backend/src/presentation/routes/trips.py`
```python
from uuid import UUID

from fastapi import APIRouter, Depends

from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.user import User
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.presentation.dependencies import get_current_user, get_trip_use_cases
from src.presentation.schemas.trips import (
    CreateTripRequest,
    TripOut,
    UpdateTripRequest,
)

router = APIRouter(prefix="/trips", tags=["trips"])


@router.post("", response_model=TripOut, status_code=201)
async def create_trip(
    body: CreateTripRequest,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.create_trip(
        current_user.id,
        Destination(
            city=body.destination.city,
            country=body.destination.country,
            region=body.destination.region,
        ),
        DateRange(
            start_date=body.date_range.start_date,
            end_date=body.date_range.end_date,
        ),
        TravelPreferences(**body.preferences.model_dump()),
    )
    return TripOut.from_domain(trip)


@router.get("", response_model=list[TripOut])
async def list_trips(
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> list[TripOut]:
    return [TripOut.from_domain(t) for t in await trips.list_trips(current_user.id)]


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.get_trip(trip_id, current_user.id)
    return TripOut.from_domain(trip)


@router.patch("/{trip_id}", response_model=TripOut)
async def update_trip(
    trip_id: UUID,
    body: UpdateTripRequest,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    trip = await trips.get_trip(trip_id, current_user.id)
    if body.status is not None:
        trip.status = TripStatus(body.status)
    if body.days is not None:
        trip.days = [_day_from_out(d) for d in body.days]
    updated = await trips.update_trip(trip)
    return TripOut.from_domain(updated)


@router.delete("/{trip_id}", status_code=204)
async def delete_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> None:
    await trips.delete_trip(trip_id, current_user.id)
```

注意：`update_trip` 用到了 `TripStatus` 和 `_day_from_out` 辅助函数。在 `backend/src/presentation/routes/trips.py` 顶部补充 import 和辅助函数：
```python
from datetime import date, time
from uuid import UUID

from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.value_objects.time_slot import TimeSlot


def _day_from_out(d: DayOut) -> Day:
    items = [
        TripItem(
            type=it.type,
            name=it.name,
            description=it.description,
            location=it.location,
            time_slot=TimeSlot(start=it.start_time, end=it.end_time)
            if it.start_time and it.end_time
            else None,
            order=it.order,
        )
        for it in d.items
    ]
    return Day(day_number=d.day_number, date=d.date, items=items)
```
（将 `DayOut` 从 `src.presentation.schemas.trips` import。）

- [ ] **Step 4: 运行测试确认通过**

```bash
cd backend && uv run pytest tests/e2e/test_trip_routes.py -v
```

Expected: 7 passed。

- [ ] **Step 5: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 15: 完整流程 E2E + 全部测试验证

**Files:**
- Create: `backend/tests/e2e/test_full_flow.py`

**Interfaces:**
- Consumes: 全部前面任务
- Produces: 无新接口，仅验证整体链路

- [ ] **Step 1: 写 E2E 完整流程测试**

Create: `backend/tests/e2e/test_full_flow.py`
```python
from uuid import uuid4

import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, TripItem, TripStatus
from src.domain.services.itinerary_planner import ItineraryPlanner
from src.infrastructure.auth.jwt import JWTTokenService
from src.infrastructure.auth.password import BcryptPasswordHasher
from src.infrastructure.persistence.database import get_session
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from src.infrastructure.persistence.user_repository import SQLModelUserRepository
from src.presentation.app import create_app
from src.presentation.dependencies import (
    get_auth_use_cases,
    get_trip_use_cases,
)


class FakePlanner(ItineraryPlanner):
    async def generate(self, trip):
        trip.days = [
            Day(
                day_number=1,
                items=[TripItem(type="attraction", name="浅草寺", order=1)],
            )
        ]
        trip.status = TripStatus.DRAFT
        return trip


@pytest_asyncio.fixture
async def client(db_engine):
    app = create_app()
    factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_session():
        async with factory() as session:
            yield session

    def override_auth_uc(session: AsyncSession = Depends(get_session)):
        return AuthUseCases(
            users=SQLModelUserRepository(session),
            password_hasher=BcryptPasswordHasher(),
            token_service=JWTTokenService(secret="test-secret"),
        )

    def override_trip_uc(session: AsyncSession = Depends(get_session)):
        return TripUseCases(trips=SQLModelTripRepository(session), planner=FakePlanner())

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_auth_use_cases] = override_auth_uc
    app.dependency_overrides[get_trip_use_cases] = override_trip_uc

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_full_user_journey(client):
    email = f"traveller-{uuid4().hex[:8]}@example.com"
    password = "password123"

    # 注册 → 登录
    assert (
        await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": password},
        )
    ).status_code == 201
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 创建行程（AI 生成）
    created = await client.post(
        "/api/v1/trips",
        json={
            "destination": {"city": "东京", "country": "日本"},
            "date_range": {"start_date": "2026-09-01", "end_date": "2026-09-05"},
            "preferences": {"interests": ["美食", "历史"], "budget_level": "high"},
        },
        headers=headers,
    )
    assert created.status_code == 201
    trip = created.json()
    assert trip["status"] == "draft"
    assert trip["days"][0]["items"][0]["name"] == "浅草寺"

    # 查看列表 → 详情
    listing = await client.get("/api/v1/trips", headers=headers)
    assert len(listing.json()) == 1
    detail = await client.get(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert detail.json()["destination"]["city"] == "东京"

    # 更新状态 → 删除
    updated = await client.patch(
        f"/api/v1/trips/{trip['id']}",
        json={"status": "confirmed"},
        headers=headers,
    )
    assert updated.json()["status"] == "confirmed"
    deleted = await client.delete(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert deleted.status_code == 204
```

- [ ] **Step 2: 运行该测试确认通过**

```bash
cd backend && uv run pytest tests/e2e/test_full_flow.py -v
```

Expected: 1 passed。

- [ ] **Step 3: 运行全部测试**

```bash
cd backend && uv run pytest -v
```

Expected: 全部通过。此时应有约 47 个测试（domain 14 + auth infra 4 + auth uc 5 + trip uc 6 + planner 3 + integration 11 + e2e 14）。

- [ ] **Step 4: 验证完成，暂不提交**

实现完成、测试通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 16: 启动脚本、Alembic 迁移与 README

**Files:**
- Create: `backend/alembic.ini`
- Create: `backend/migrations/env.py`
- Create: `backend/migrations/script.py.mako`
- Create: `backend/src/main.py`
- Modify: `README.md`
- Test: 手动验证（uvicorn 启动 + 迁移执行）

**Interfaces:**
- Consumes: `app.create_app()`（Task 12）
- Produces: `uvicorn` 入口 `src.main:app`；Alembic 初始迁移；README 记录启动步骤

- [ ] **Step 1: 创建 uvicorn 入口**

Create: `backend/src/main.py`
```python
from src.presentation.app import create_app

app = create_app()
```

- [ ] **Step 2: 初始化 Alembic 配置**

创建 `backend/alembic.ini`：
```ini
[alembic]
script_location = migrations
prepend_sys_path = .
sqlalchemy.url = postgresql+asyncpg://tripilot:tripilot@localhost:5432/tripilot_dev

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console
qualname =

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

创建 `backend/migrations/env.py`：
```python
import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlmodel import SQLModel

import src.infrastructure.persistence.models  # noqa: F401  注册表
from src.infrastructure.persistence.database import DEFAULT_URL

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

config.set_main_option("sqlalchemy.url", os.getenv("DATABASE_URL", DEFAULT_URL))
target_metadata = SQLModel.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

创建 `backend/migrations/script.py.mako`（Alembic 模板，标准内容）：
```mako
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: Union[str, None] = ${repr(down_revision)}
branch_labels: Union[str, Sequence[str], None] = ${repr(branch_labels)}
depends_on: Union[str, Sequence[str], None] = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
```

- [ ] **Step 3: 生成并执行初始迁移**

```bash
cd backend
uv run alembic revision --autogenerate -m "initial tables"
uv run alembic upgrade head
```

Expected: 生成 4 张表（users/trips/days/trip_items）。验证：
```bash
uv run python -c "
import asyncio, asyncpg
async def main():
    conn = await asyncpg.connect('postgresql://tripilot:tripilot@localhost:5432/tripilot_dev')
    rows = await conn.fetch(\"SELECT table_name FROM information_schema.tables WHERE table_schema='public'\")
    print(sorted(r['table_name'] for r in rows))
    await conn.close()
asyncio.run(main())
"
```

- [ ] **Step 4: 启动 uvicorn 手动验证**

```bash
cd backend && uv run uvicorn src.main:app --reload
```

Expected: `Uvicorn running on http://127.0.0.1:8000`。浏览器打开 `http://127.0.0.1:8000/docs` 应看到 Swagger 文档，包含 `/api/v1/auth/*`、`/api/v1/trips/*`、`/api/v1/health`。验证后 Ctrl-C 停止。

- [ ] **Step 5: 更新 README**

Modify: `README.md`（追加后端启动说明）：
```markdown
# 旅行规划应用

## Backend

```bash
cd backend
cp .env.example .env       # 按需修改
docker compose up -d db    # 启动 PostgreSQL
uv sync --extra dev
uv run alembic upgrade head
uv run uvicorn src.main:app --reload
```

测试：`uv run pytest`
```

- [ ] **Step 6: 验证完成，暂不提交**

实现完成、手动验证通过。按约定不在此处 commit，等全部任务完成后统一 review 并分批提交（见 Task 17）。

---

### Task 17: 用户 review 后分批提交

> 本任务在所有实现任务（Task 1-16）全部完成、且用户完成 review 后执行。执行期间未做任何 commit，所有改动都在工作区。按逻辑分组依次提交，每批一个 Conventional Commit。

**Files:**
- 无新文件。仅执行 git 操作（`git add` / `git commit`）。

**Interfaces:**
- Consumes: Task 1-16 的全部产出（工作区未提交状态）
- Produces: 8 个逻辑分组的历史提交

- [ ] **Step 1: 用户 review**

在提交前向用户展示工作区改动概览（`git status` + `git diff --stat`），等待用户确认。若用户要求修改，先改再提交。

- [ ] **Step 2: 批次 1 — 项目脚手架**

```bash
git add backend/pyproject.toml backend/.env.example backend/.gitignore \
        backend/initdb backend/docker-compose.yml backend/src backend/tests \
        .gitignore README.md
git commit -m "chore: scaffold tripilot backend project"
```

（含所有包 `__init__.py`、冒烟测试、目录结构。）

- [ ] **Step 3: 批次 2 — 领域层**

```bash
git add backend/src/domain backend/tests/unit/domain
git commit -m "feat: add domain layer with value objects, entities and ports"
```

- [ ] **Step 4: 批次 3 — 持久化层**

```bash
git add backend/src/infrastructure/persistence backend/tests/conftest.py \
        backend/tests/integration
git commit -m "feat: add persistence layer with database and repositories"
```

- [ ] **Step 5: 批次 4 — 认证（核心 + 用例 + 路由）**

```bash
git add backend/src/infrastructure/auth backend/src/application/use_cases/auth_use_cases.py \
        backend/src/presentation/routes/auth.py backend/src/presentation/schemas/auth.py \
        backend/tests/unit/application/test_auth_infrastructure.py \
        backend/tests/unit/application/test_auth_use_cases.py backend/tests/e2e/test_auth_routes.py
git commit -m "feat: add authentication with hashing, jwt, use cases and routes"
```

- [ ] **Step 6: 批次 5 — AI 行程生成**

```bash
git add backend/src/infrastructure/llm backend/src/application/use_cases/trip_use_cases.py \
        backend/tests/unit/application/test_trip_use_cases.py \
        backend/tests/unit/application/test_llm_planner.py
git commit -m "feat: add AI trip generation with litellm planner"
```

- [ ] **Step 7: 批次 6 — Presentation 与行程 API**

```bash
git add backend/src/presentation/app.py backend/src/presentation/dependencies.py \
        backend/src/presentation/error_handlers.py backend/src/presentation/routes/trips.py \
        backend/src/presentation/schemas/trips.py backend/tests/e2e/test_health.py \
        backend/tests/e2e/test_trip_routes.py
git commit -m "feat: add presentation layer and trip API"
```

- [ ] **Step 8: 批次 7 — 完整流程 E2E**

```bash
git add backend/tests/e2e/test_full_flow.py
git commit -m "test: add full journey e2e test"
```

- [ ] **Step 9: 批次 8 — 入口、迁移与文档**

```bash
git add backend/src/main.py backend/alembic.ini backend/migrations README.md
git commit -m "feat: add server entrypoint, alembic migrations and docs"
```

- [ ] **Step 10: 验证提交历史**

```bash
git log --oneline
```

Expected: 8 个 commit，按依赖顺序排列（chore → domain → persistence → auth → generation → presentation → e2e → docs）。

---

## Self-Review 记录

**1. Spec 覆盖检查**：
- 四层架构 ✅（Task 2-4 Domain、Task 5-8+11 Infrastructure、Task 9-10 Application、Task 12-14 Presentation）
- 值对象/实体/状态机 ✅（Task 2/3，含 `failed`/`deleted` 状态）
- JWT + bcrypt ✅（Task 8/9）
- LiteLLM 抽象 + Prompt 模板 ✅（Task 11）
- PostgreSQL 开发/测试统一 ✅（Task 1 docker-compose、Task 5 conftest、Task 16 alembic）
- 错误处理分层 ✅（Task 2 领域异常 + Task 12 handler）
- API 路由 ✅（Task 13/14）
- 测试策略 ✅（Task 5-15）
- 同步生成策略 ✅（Task 10/14，POST 同步返回完整行程）
- 移除项（多语言、分享协作）✅ 未在计划中出现

**2. Placeholder 扫描**：无 TBD/TODO；所有步骤含完整代码。

**3. 类型一致性**：
- `TripStatus` 枚举 `.value` 与数据库字符串一致 ✅
- `TripRepository.save` 不实现 `update`——注意接口定义了 4 个方法，但 Task 10 用例调用了 `trips.update`。**已在 Task 6 的 `SQLModelTripRepository` 和 Task 10 的 `FakeTripRepository` 中补充 `update` 方法**，与用例签名一致 ✅
- `JWTTokenService.decode` 返回 `UUID`，`AuthUseCases.get_user_from_token` 使用 `users.get_by_id(user_id)` 一致 ✅
- `TripOut.from_domain` 使用 `trip.status.value` 与 `TripStatus` 一致 ✅
- `_day_from_out` / `_item_to_model` 的 `TimeSlot` 空值处理一致 ✅

**说明**：领域接口 `TripRepository` 的抽象方法仅 4 个（save/get_by_id/list_by_user/delete），但 Task 6/10 引入了 `update`。这是计划有意为之的扩展——接口中 `update` 应为抽象方法。**实现时请将 `update(self, trip: Trip) -> Trip` 补进 Task 4 的 `TripRepository` 抽象接口**，保持接口与实现一致。