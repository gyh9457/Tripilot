## 1. 后端基础设施

- [x] 1.1 在 `backend/pyproject.toml` 添加 `arq`、`redis` 依赖,验证 `uv sync` 成功且 `uv pip list | grep -E 'arq|redis'` 可见两者
- [x] 1.2 在 `backend/docker-compose.yml` 添加 `redis` 服务(redis:7-alpine,端口 6379),验证 `docker compose up -d redis` 后 `redis-cli ping` 返回 PONG
- [x] 1.3 在 `src/infrastructure/config.py` 添加 `redis_url`(默认 `redis://localhost:6379`),并在 `backend/.env.example` 加 `REDIS_URL`,验证 `uv run python -c "from src.infrastructure.config import settings; print(settings.redis_url)"` 正常输出
- [x] 1.4 新增 domain 端口 `src/domain/interfaces/job_queue.py`(`JobQueue.enqueue_trip_generation`)、`src/domain/interfaces/status_publisher.py`(`StatusPublisher.publish`),验证模块可 import

## 2. 后端任务队列与 worker

- [x] 2.1 新增 `src/infrastructure/jobs/queue.py`(`ArqJobQueue` 用 arq pool `enqueue_job`),验证单测可 mock arq pool 断言入队参数
- [x] 2.2 新增 `src/infrastructure/jobs/publisher.py`(`RedisStatusPublisher` 发布到 `trip:{id}:status`),验证单测断言发布 channel 与 payload
- [x] 2.3 新增 `src/infrastructure/jobs/worker.py`(`arq.worker.WorkerSettings` + function map + `RedisSettings`),验证 `cd backend && uv run arq src.infrastructure.jobs.worker.WorkerSettings --help` 可启动

## 3. 后端 use case 与 DI

- [x] 3.1 `TripUseCases` 构造器注入 `queue`、`events`;`create_trip` 改为「保存(generating)→ 入队 → 返回」,不再调用 planner;验证单测断言 create 入队且未调 planner
- [x] 3.2 新增 `TripUseCases.complete_generation(trip_id)`:取行程 → 非 generating 直接返回 → `planner.generate` → 置 draft/failed → 保存 → `events.publish`;新增 worker 任务 `generate_itinerary` 装配依赖并调用它;验证单测覆盖成功/失败/幂等三例
- [x] 3.3 在 `src/presentation/dependencies.py` 注入 `ArqJobQueue` + `RedisStatusPublisher`,验证 `uv run pytest tests/unit/` 现有用例仍通过

## 4. 后端 SSE 端点

- [x] 4.1 新增 `GET /trips/{id}/stream`(`StreamingResponse`, pubsub 订阅 + 首查补发 + 终态关闭),复用 `get_current_user` 与 `get_by_id` 鉴权/归属校验;验证 e2e 用例通过 httpx 流式读取断言事件序列与终态关闭
- [x] 4.2 根 `Makefile` 添加 `dev-worker` 目标,并把 `dev-db` 扩展为同时拉起 db + redis;验证 `make dev-db` 后两个容器均在运行

## 5. 后端测试

- [x] 5.1 更新 `tests/unit/test_trip_use_cases.py`(create 入队 + complete_generation 三态)与新增 jobs 单测;验证 `make test-backend` 全绿
- [x] 5.2 更新 e2e `tests/e2e/test_trip_routes.py`:fake queue(入队即同步执行)+ fake publisher,覆盖 POST 返回 generating、SSE 端点事件流;验证 `make test-backend` 全绿

## 6. 前端实现

- [x] 6.1 在 `src/lib/api.ts` 新增 `streamTripStatus(id, onEvent, onClose)`(fetch + ReadableStream 解析 SSE 帧,`credentials:'include'`);验证单测覆盖帧解析与错误处理
- [x] 6.2 `src/components/trips/trip-form.tsx` `handleSubmit` 改为 create 返回后立即 `router.push` 到详情页,移除阻塞态文案;验证手动创建后不再等待、立即跳转
- [x] 6.3 `src/app/trips/[id]/page.tsx`:`status === 'generating'` 时打开 SSE,事件更新状态,终态时 `api.trips.get(id)` 拉全量,卸载时关闭;验证详情页生成中→draft 自动刷新、无手动操作

## 7. 前端测试

- [x] 7.1 为 `streamTripStatus` 解析逻辑新增 Vitest 用例(mock fetch ReadableStream);验证 `make test-frontend` 全绿
- [x] 7.2 为 `TripForm` 提交后跳转行为新增用例;验证 `make test-frontend` 全绿

## 8. 端到端验证

- [x] 8.1 起全栈(`make dev-db` + `make dev-worker` + `make dev-backend` + `make dev-frontend`),登录→新建行程→详情页「生成中」→ 自动变「草稿」且 days 渲染;验证 LLM 失败路径变「生成失败」
