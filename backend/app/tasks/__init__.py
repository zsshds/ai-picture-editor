from arq import func

from app.tasks.ping import ping
from app.tasks.pipelines import run_pipeline_item
from app.tasks.tools import run_tool

TASKS = [ping, run_tool, func(run_pipeline_item, keep_result=0, max_tries=1)]

__all__ = ["TASKS", "ping", "run_tool"]
