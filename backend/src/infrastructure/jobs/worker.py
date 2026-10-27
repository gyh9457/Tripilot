from typing import ClassVar
from math import ceil

from arq.connections import RedisSettings
from dotenv import load_dotenv

from src.infrastructure.config import settings
from src.infrastructure.jobs.readiness import start_readiness, stop_readiness
from src.infrastructure.jobs.tasks import generate_itinerary
from src.infrastructure.observability.metrics import shutdown_metrics
from src.infrastructure.observability.tracing import configure_observability

# 与 src.main 一致：worker 进程同样需要加载 backend/.env
load_dotenv()
configure_observability("tripilot-worker")
from src.infrastructure.observability.diagnostics import protect_arq_job_arguments
protect_arq_job_arguments()


async def on_startup(ctx):
    from src.infrastructure.llm.prompt_versions import definitions
    definitions()
    from src.infrastructure.jobs.maintenance import start_maintenance
    from src.infrastructure.runtime_resources import get_business_redis
    get_business_redis(worker=True)
    ctx["planning_maintenance"] = await start_maintenance()
    try:
        await start_readiness(ctx)
    except BaseException:
        from src.infrastructure.jobs.maintenance import stop_maintenance
        from src.infrastructure.runtime_resources import close_resources
        from src.infrastructure.persistence.database import dispose_database
        await stop_maintenance(ctx["planning_maintenance"])
        await close_resources()
        await dispose_database()
        raise


async def on_shutdown(ctx) -> None:
    from src.infrastructure.jobs.maintenance import stop_maintenance
    from src.infrastructure.runtime_resources import close_resources
    from src.infrastructure.jobs.queue import close_queue_pool
    from src.infrastructure.persistence.database import dispose_database
    if ctx.get("planning_maintenance"):
        await stop_maintenance(ctx["planning_maintenance"])
    await stop_readiness(ctx)
    await close_queue_pool()
    await close_resources()
    await dispose_database()
    shutdown_metrics()


class WorkerSettings:
    # Let generate_itinerary's own timeout classify the run and persist its
    # terminal state before ARQ cancels the job.
    job_timeout = settings.planning_job_timeout_seconds + settings.database_pool_timeout_seconds + 20
    job_completion_wait = job_timeout
    max_jobs = settings.planning_execution_limit
    retry_jobs = True
    max_tries = ceil(settings.planning_queue_timeout_seconds / 2) + 2
    log_results = False
    keep_result = 60
    on_startup = on_startup
    on_shutdown = on_shutdown
    functions: ClassVar[list] = [generate_itinerary]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    redis_settings.max_connections = settings.redis_arq_pool_size
    redis_settings.conn_timeout = settings.redis_socket_timeout_seconds
