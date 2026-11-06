import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

from app.db import SessionDep
from app.deps import CurrentUser
from app.schemas.pipeline import PipelineIn, PipelineOut, PipelineSummary
from app.services import generation_inputs, pipeline_exports, pipelines, runs, styles

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


async def _get(session, pipeline_id, user_id):
    try:
        return await pipelines.get(session, pipeline_id, user_id)
    except runs.RunNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "流水线任务不存在") from exc


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def create_pipeline(
    payload: PipelineIn,
    user: CurrentUser,
    session: SessionDep,
) -> PipelineSummary:
    try:
        params = await generation_inputs.prepare(session, user, payload)
    except generation_inputs.UnknownReference as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "参考图不存在") from exc
    except styles.StyleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在或不可用") from exc
    except generation_inputs.ModelNotAllowed as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "该模型不在组织可用列表中") from exc
    parent = await pipelines.create(
        session,
        user.id,
        params,
        input_params=payload.model_dump(mode="json"),
    )
    return pipelines.summary(parent)


@router.get("")
async def list_pipelines(
    user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[PipelineSummary]:
    return [
        pipelines.summary(row) for row in await pipelines.list_for_user(session, user.id, limit)
    ]


@router.get("/{pipeline_id}")
async def get_pipeline(
    pipeline_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 48,
) -> PipelineOut:
    parent = await _get(session, pipeline_id, user.id)
    return await pipelines.detail(session, parent, offset, limit)


@router.post("/{pipeline_id}/cancel")
async def cancel_pipeline(
    pipeline_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
) -> PipelineSummary:
    parent = await _get(session, pipeline_id, user.id)
    return pipelines.summary(await pipelines.cancel(session, parent))


@router.get("/{pipeline_id}/export")
async def export_pipeline(
    pipeline_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
) -> StreamingResponse:
    parent = await _get(session, pipeline_id, user.id)
    try:
        archive = await pipeline_exports.pack(session, parent)
    except pipeline_exports.EmptyPipeline as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "还没有可下载的图片") from exc

    def chunks():
        try:
            while data := archive.read(64 * 1024):
                yield data
        finally:
            archive.close()

    filename = f"流水线-{parent.created_at:%Y%m%d}-{str(parent.id)[:8]}.zip"
    return StreamingResponse(
        chunks(),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
        background=BackgroundTask(archive.close),
    )
