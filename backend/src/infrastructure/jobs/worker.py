from typing import ClassVar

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


async def on_shutdown(ctx) -> None:
    await stop_readiness(ctx)
    shutdown_metrics()


class WorkerSettings:
    job_timeout = 300
    job_completion_wait = 300
    on_startup = start_readiness
    on_shutdown = on_shutdown
    functions: ClassVar[list] = [generate_itinerary]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
