import tempfile
import uuid
import zipfile
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import storage
from app.models import Asset, ToolRun
from app.models.tool_run import RunStatus
from app.services import pipelines
from app.services.images import EXTENSIONS


class EmptyPipeline(Exception):
    pass


async def pack(session: AsyncSession, parent: ToolRun) -> BinaryIO:
    """逐张写临时文件，不把整条流水线的图片和 ZIP 一起放进内存。"""
    items = await pipelines.children(session, parent)
    output_ids = [
        uuid.UUID(raw)
        for item in items
        if item.status == RunStatus.SUCCEEDED
        for raw in item.result.get("asset_ids", [])
    ]
    outputs = (
        {
            asset.id: asset
            for asset in await session.scalars(
                select(Asset).where(Asset.id.in_(output_ids), Asset.user_id == parent.user_id)
            )
        }
        if output_ids
        else {}
    )
    if not outputs:
        raise EmptyPipeline
    archive = tempfile.TemporaryFile()
    try:
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as zipped:
            for index, item in enumerate(items, 1):
                for raw in item.result.get("asset_ids", []):
                    asset = outputs.get(uuid.UUID(raw))
                    if asset is not None:
                        data = await storage.get(asset.storage_key)
                        ext = EXTENSIONS.get(asset.image_format.upper(), "png")
                        zipped.writestr(f"images/{index:04d}-{asset.id}.{ext}", data)
        archive.seek(0)
        return archive
    except BaseException:
        archive.close()
        raise
