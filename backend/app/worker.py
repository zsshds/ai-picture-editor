from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.tasks import TASKS
from app.tasks.pipelines import recover_pipelines

settings = get_settings()


class WorkerSettings:
    """ARQ worker 入口。新增异步任务需在 app.tasks.TASKS 中注册。"""

    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions = TASKS
    cron_jobs = [cron(recover_pipelines, second=0, run_at_startup=True)]
    max_jobs = 4
    job_timeout = 300
    keep_result = 3600
