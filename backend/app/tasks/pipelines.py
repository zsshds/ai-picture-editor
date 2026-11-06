import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select

from app.db import SessionFactory
from app.models import ToolRun
from app.models.tool_run import RunStatus
from app.services import pipelines, runs, tools

logger = logging.getLogger(__name__)
# 高于 Worker 单项 300 秒超时，避免恢复器重发仍在执行的付费请求。
STALE_AFTER = timedelta(seconds=360)


async def run_pipeline_item(_: dict, run_id: uuid.UUID) -> None:
    async with SessionFactory() as session:
        parent_id, item = await pipelines.claim(session, run_id)
        if parent_id is None:
            return
        if item is not None:
            try:
                await tools.execute(session, item)
            except asyncio.CancelledError:
                await session.rollback()
                item = await runs.load(session, run_id)
                if not item.status.is_terminal:
                    await runs.finish(
                        session,
                        item,
                        status=RunStatus.FAILED,
                        error="执行中断或超时，未自动重试，请检查模型调用记录",
                    )
                await pipelines.advance(session, parent_id)
                raise
        await pipelines.advance(session, parent_id)


async def recover_pipelines(_: dict) -> None:
    """补投未领取项，标记超时项失败；绝不重试已经领取的模型请求。"""
    async with SessionFactory() as session:
        ids = list(
            await session.scalars(
                select(ToolRun.id).where(
                    ToolRun.tool == pipelines.PIPELINE_TOOL,
                    or_(
                        ToolRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                        (ToolRun.status == RunStatus.CANCELED)
                        & (ToolRun.result["running"].as_integer() > 0),
                    ),
                )
            )
        )
    for parent_id in ids:
        try:
            async with SessionFactory() as session:
                await pipelines.advance(
                    session,
                    parent_id,
                    stale_before=datetime.now(UTC) - STALE_AFTER,
                )
        except Exception:
            logger.exception("流水线恢复失败 id=%s", parent_id)
