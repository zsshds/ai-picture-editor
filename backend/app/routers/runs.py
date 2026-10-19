import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionDep
from app.deps import CurrentUser
from app.models.tool_run import ToolRun
from app.schemas.asset import AssetOut
from app.schemas.run import GenerateIn, RunOut
from app.services import assets as asset_service
from app.services import org_settings, orgs, runs, styles, tools
from app.services.runs import RunNotFound
from app.tools import GENERATE_IMAGE

router = APIRouter(tags=["runs"])


async def _candidates(session: AsyncSession, run: ToolRun) -> list[AssetOut]:
    """候选图的签名 URL 有有效期，每次读取时重新签发。"""
    result = []
    for raw in run.result.get("asset_ids", []):
        asset = await asset_service.get_for_user(session, run.user_id, uuid.UUID(raw))
        if asset is not None:
            result.append(AssetOut.of(asset))
    return result


@router.post("/generations", status_code=status.HTTP_202_ACCEPTED)
async def create_generation(payload: GenerateIn, user: CurrentUser, session: SessionDep) -> RunOut:
    for asset_id in payload.reference_asset_ids:
        if await asset_service.get_for_user(session, user.id, asset_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "参考图不存在")

    params = payload.model_dump(mode="json")
    if user.org_id is not None:
        await _apply_org_choices(session, user, payload, params)

    run = await tools.submit(session, user.id, GENERATE_IMAGE.name, params)
    return RunOut.of(run)


async def _apply_org_choices(
    session: AsyncSession, user, payload: GenerateIn, params: dict
) -> None:
    """风格拼接与模型校验都以组织为边界，这里统一处理。"""
    if payload.style_id is not None:
        try:
            style = await styles.get_for_org(session, user.org_id, payload.style_id)
        except styles.StyleNotFound:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在或不可用") from None
        params["prompt"] = f"{payload.prompt}，{style.prompt}"

    if payload.model is not None:
        org = await orgs.get(session, user.org_id)
        row = await org_settings.get_or_create(session, org)
        models = org_settings.image_models_of(row)
        if models and payload.model not in models:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "该模型不在组织可用列表中")


@router.get("/runs/{run_id}")
async def get_run(run_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> RunOut:
    try:
        run = await runs.get(session, run_id, user.id)
    except RunNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "任务不存在") from exc
    return RunOut.of(run, await _candidates(session, run))
