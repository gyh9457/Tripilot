## Why

行程创建目前是同步的:`POST /api/v1/trips` 在 HTTP 请求内等待 LLM 生成完整行程,LLM 慢时用户要阻塞等待几十秒,体验差。需要把生成移到后台异步执行,前端即时得到反馈。

## What Changes

- `POST /api/v1/trips` 改为入队后立即返回 `status=generating` 的 Trip,不再在请求内调用 LLM。
- 新增后台任务队列(arq + Redis):worker 消费任务,调用现有 LLM planner 生成行程,完成后写库。
- 生成状态通过 Redis Pub/Sub 发布,worker 每次状态跃迁(`generating` → `draft`/`failed`)发事件。
- 新增 SSE 端点 `GET /api/v1/trips/{id}/stream`,订阅该行程的状态事件并实时推送给客户端。
- 前端创建页改为非阻塞:提交后立即跳转详情页,详情页通过 SSE 自动更新生成状态,无需手动刷新。
- 后端引入 Redis 依赖与 `redis` docker 服务;新增 worker 进程与 `make dev-worker` 启动入口。

## Capabilities

### New Capabilities

- `trip-generation`: 行程的异步生成生命周期 —— 创建即返回 `generating`,后台 worker 生成并落库,状态通过 SSE 实时推送给客户端。

### Modified Capabilities

(无 —— `openspec/specs/` 当前为空,这是首个 capability。)

## Impact

- **后端**:`application/use_cases/trip_use_cases.py`(拆分 create 与生成完成逻辑)、`presentation/routes/trips.py`(新增 SSE 端点)、`presentation/dependencies.py`(注入队列与发布器)、`infrastructure/config.py`(redis 配置)、新增 `infrastructure/jobs/` 模块、`domain/interfaces/` 新增端口、`pyproject.toml`(arq/redis)、`docker-compose.yml`(redis 服务)、根 `Makefile`(worker 目标)。
- **前端**:`lib/api.ts`(SSE 流式读取)、`components/trips/trip-form.tsx`(非阻塞提交)、`app/trips/[id]/page.tsx`(SSE 订阅)。
- **依赖**:新增 `arq`、`redis`(Python)、Redis 服务(docker)。
- **API 行为变化**:`POST /trips` 响应从「生成完成后的行程」变为「`status=generating` 的行程」;新增 `GET /trips/{id}/stream`。
