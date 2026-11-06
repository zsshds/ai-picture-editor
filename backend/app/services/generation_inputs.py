from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.schemas.run import GenerateIn
from app.services import assets, org_settings, orgs, styles


class UnknownReference(Exception):
    pass


class ModelNotAllowed(Exception):
    pass


async def prepare(session: AsyncSession, user: User, payload: GenerateIn) -> dict:
    """统一校验创作和流水线的参考图权限、组织风格及模型选择。"""
    for asset_id in payload.reference_asset_ids:
        if await assets.get_for_user(session, user.id, asset_id) is None:
            raise UnknownReference

    params = payload.model_dump(mode="json")
    if user.org_id is None:
        return params
    if payload.style_id is not None:
        style = await styles.get_for_org(session, user.org_id, payload.style_id)
        params["prompt"] = f"{payload.prompt}，{style.prompt}"
    if payload.model is not None:
        org = await orgs.get(session, user.org_id)
        row = await org_settings.get_or_create(session, org)
        models = org_settings.image_models_of(row)
        if models and payload.model not in models:
            raise ModelNotAllowed
    return params
