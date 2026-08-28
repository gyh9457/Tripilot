from dotenv import load_dotenv

from arq.connections import RedisSettings

from src.infrastructure.config import settings
from src.infrastructure.jobs.tasks import generate_itinerary

# 与 src.main 一致：worker 进程同样需要加载 backend/.env
load_dotenv()


class WorkerSettings:
    functions = [generate_itinerary]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
