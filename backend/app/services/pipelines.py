import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import events
from app.models import Asset, ToolRun
from app.models.tool_run import RunStatus
from app.queue import queue
from app.schemas.asset import AssetOut
from app.schemas.pipeline import PipelineIn, PipelineItemOut, PipelineOut, PipelineSummary
from app.schemas.run import RunOut
from app.services import assets, runs

PIPELINE_TOOL = "pipeline_generate"
ITEM_TASK = "run_pipeline_item"


def summary(parent: ToolRun) -> PipelineSummary:
    return PipelineSummary(
        run=RunOut.of(parent),
        name=parent.params["name"],
        created_at=parent.created_at,
        **parent.result,
    )


async def enqueue_item(item_id: uuid.UUID) -> None:
    pool = await queue()
    # 每次投递使用新队列 ID，避免旧 ARQ 失败结果阻塞恢复；数据库领取锁负责去重。
    job = await pool.enqueue_job(ITEM_TASK, item_id)
    if job is None:
        raise RuntimeError("流水线任务未成功投递")


async def create(
    session: AsyncSession,
    user_id: uuid.UUID,
    params: dict,
    *,
    input_params: dict,
) -> ToolRun:
    """父子记录一起落库；每个子任务只请求一张图，不重用随机种子。"""
    total = params["count"]
    parent_id = uuid.uuid4()
    item_ids = [uuid.uuid4() for _ in range(total)]
    parent = ToolRun(
        id=parent_id,
        user_id=user_id,
        tool=PIPELINE_TOOL,
        stage="等待开始",
        params={
            **params,
            "input": input_params,
            "item_ids": [str(item_id) for item_id in item_ids],
        },
        result={
            "total": total,
            "succeeded": 0,
            "failed": 0,
            "canceled": 0,
            "running": 0,
            "queued": total,
        },
    )
    session.add(parent)
    seeds: set[int] = set()
    for item_id in item_ids:
        seed = secrets.randbelow(2147483648)
        while seed in seeds:
            seed = secrets.randbelow(2147483648)
        seeds.add(seed)
        child_params = {key: value for key, value in params.items() if key != "name"}
        session.add(
            ToolRun(
                id=item_id,
                user_id=user_id,
                tool="generate_image",
                stage="等待开始",
                params={**child_params, "count": 1, "seed": seed, "pipeline_id": str(parent_id)},
            )
        )
    await session.commit()
    await session.refresh(parent)
    # 投递失败时记录仍然完整，周期恢复会补投，不让用户误以为创建失败而重复提交。
    try:
        await enqueue_item(item_ids[0])
    except Exception:
        import logging

        logging.getLogger(__name__).exception("流水线等待恢复投递 id=%s", parent.id)
    return parent


async def get(session: AsyncSession, pipeline_id: uuid.UUID, user_id: uuid.UUID) -> ToolRun:
    parent = await runs.get(session, pipeline_id, user_id)
    if parent.tool != PIPELINE_TOOL:
        raise runs.RunNotFound
    return parent


async def list_for_user(
    session: AsyncSession,
    user_id: uuid.UUID,
    limit: int = 20,
) -> list[ToolRun]:
    return list(
        await session.scalars(
            select(ToolRun)
            .where(ToolRun.user_id == user_id, ToolRun.tool == PIPELINE_TOOL)
            .order_by(ToolRun.created_at.desc())
            .limit(limit)
        )
    )


async def children(session: AsyncSession, parent: ToolRun) -> list[ToolRun]:
    ids = [uuid.UUID(raw) for raw in parent.params["item_ids"]]
    rows = await session.scalars(
        select(ToolRun)
        .where(ToolRun.id.in_(ids), ToolRun.user_id == parent.user_id)
        .execution_options(populate_existing=True)
    )
    by_id = {row.id: row for row in rows}
    return [by_id[item_id] for item_id in ids if item_id in by_id]


async def _lock(session: AsyncSession, parent_id: uuid.UUID) -> ToolRun | None:
    return await session.scalar(
        select(ToolRun)
        .where(ToolRun.id == parent_id, ToolRun.tool == PIPELINE_TOOL)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _sync(parent: ToolRun, items: list[ToolRun]) -> None:
    counts = {status.value: sum(item.status == status for item in items) for status in RunStatus}
    parent.result = {"total": len(items), **counts}
    total = len(items)
    finished = counts["succeeded"] + counts["failed"] + counts["canceled"]
    parent.progress = int(100 * finished / total) if total else 100
    if parent.status == RunStatus.CANCELED:
        parent.stage = "已取消，等待当前请求结束" if counts["running"] else "已取消"
        return
    if finished == total:
        parent.status = RunStatus.SUCCEEDED if counts["succeeded"] else RunStatus.FAILED
        parent.stage = f"已完成 · 成功 {counts['succeeded']}，失败 {counts['failed']}"
        parent.error = "全部图片生成失败，请查看逐张错误" if not counts["succeeded"] else None
        parent.finished_at = datetime.now(UTC)
    elif counts["running"]:
        parent.status = RunStatus.RUNNING
        parent.started_at = parent.started_at or datetime.now(UTC)
        index = next(i for i, item in enumerate(items, 1) if item.status == RunStatus.RUNNING)
        parent.stage = f"正在生成第 {index} / {total} 张"
    else:
        parent.status = RunStatus.RUNNING if finished else RunStatus.QUEUED
        parent.stage = f"等待生成第 {finished + 1} / {total} 张"


async def _publish(session: AsyncSession, parent: ToolRun) -> None:
    await session.commit()
    await events.publish(parent.id, runs.snapshot(parent))


async def claim(
    session: AsyncSession, item_id: uuid.UUID
) -> tuple[uuid.UUID | None, ToolRun | None]:
    item = await session.get(ToolRun, item_id)
    if item is None or not item.params.get("pipeline_id"):
        return None, None
    parent_id = uuid.UUID(item.params["pipeline_id"])
    parent = await _lock(session, parent_id)
    if parent is None:
        return None, None
    items = await children(session, parent)
    first = next((child for child in items if not child.status.is_terminal), None)
    if parent.status.is_terminal or first is None or first.id != item_id:
        return parent_id, None
    if first.status != RunStatus.QUEUED:
        return parent_id, None
    first.status = RunStatus.RUNNING
    first.started_at = datetime.now(UTC)
    first.stage = "已开始"
    _sync(parent, items)
    await _publish(session, parent)
    return parent_id, first


async def advance(
    session: AsyncSession,
    parent_id: uuid.UUID,
    *,
    stale_before: datetime | None = None,
) -> None:
    parent = await _lock(session, parent_id)
    if parent is None:
        return
    items = await children(session, parent)
    if stale_before is not None:
        for item in items:
            if (
                item.status == RunStatus.RUNNING
                and item.started_at is not None
                and item.started_at < stale_before
            ):
                item.status = RunStatus.FAILED
                item.error = "执行中断或超时，未自动重试，请检查模型调用记录"
                item.stage = "已结束"
                item.finished_at = datetime.now(UTC)
    _sync(parent, items)
    next_item = None
    if not parent.status.is_terminal and not parent.result["running"]:
        next_item = next((item for item in items if item.status == RunStatus.QUEUED), None)
    await _publish(session, parent)
    if next_item is not None:
        await enqueue_item(next_item.id)


async def cancel(session: AsyncSession, parent: ToolRun) -> ToolRun:
    parent = await _lock(session, parent.id)
    if parent.status.is_terminal:
        return parent
    items = await children(session, parent)
    now = datetime.now(UTC)
    for item in items:
        if item.status == RunStatus.QUEUED:
            item.status = RunStatus.CANCELED
            item.stage = "已取消"
            item.finished_at = now
    parent.status = RunStatus.CANCELED
    parent.finished_at = now
    _sync(parent, items)
    await _publish(session, parent)
    return parent


async def detail(
    session: AsyncSession,
    parent: ToolRun,
    offset: int = 0,
    limit: int = 48,
) -> PipelineOut:
    ids = parent.params["item_ids"][offset : offset + limit]
    rows = list(
        await session.scalars(
            select(ToolRun).where(ToolRun.id.in_([uuid.UUID(raw) for raw in ids]))
        )
    )
    by_id = {str(row.id): row for row in rows}
    asset_ids = [uuid.UUID(raw) for row in rows for raw in row.result.get("asset_ids", [])[:1]]
    references = []
    for raw in parent.params.get("reference_asset_ids", []):
        asset = await assets.get_for_user(session, parent.user_id, uuid.UUID(raw))
        if asset is not None:
            references.append(AssetOut.of(asset))
    outputs = (
        {
            str(asset.id): asset
            for asset in await session.scalars(
                select(Asset).where(Asset.id.in_(asset_ids), Asset.user_id == parent.user_id)
            )
        }
        if asset_ids
        else {}
    )
    items = []
    for index, raw in enumerate(ids, offset + 1):
        row = by_id[raw]
        output_ids = row.result.get("asset_ids", [])
        output = outputs.get(output_ids[0]) if output_ids else None
        items.append(
            PipelineItemOut(
                index=index,
                run_id=row.id,
                status=row.status,
                error=row.error,
                output=AssetOut.of(output) if output is not None else None,
            )
        )
    return PipelineOut(
        **summary(parent).model_dump(),
        input=PipelineIn.model_validate(parent.params["input"]),
        references=references,
        items=items,
        offset=offset,
        limit=limit,
    )
