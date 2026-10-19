from fastapi import APIRouter, HTTPException

from app.db import SessionDep
from app.deps import AdminUser, CurrentUser
from app.models import Organization
from app.schemas.settings import OrgModelsOut, OrgSettingsIn, OrgSettingsOut
from app.services import org_settings

router = APIRouter(prefix="/settings", tags=["settings"])


async def _org_of(session, admin) -> Organization:
    if admin.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await session.get(Organization, admin.org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "组织不存在")
    return org


@router.get("")
async def get_settings(admin: AdminUser, session: SessionDep) -> OrgSettingsOut:
    """组织模型设置，含明文 API Key，仅管理员可读。"""
    row = await org_settings.get_or_create(session, await _org_of(session, admin))
    return _out(row)


@router.put("")
async def update_settings(
    payload: OrgSettingsIn, admin: AdminUser, session: SessionDep
) -> OrgSettingsOut:
    row = await org_settings.get_or_create(session, await _org_of(session, admin))
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    await session.commit()
    await session.refresh(row)
    return _out(row)


def _out(row) -> OrgSettingsOut:
    return OrgSettingsOut(
        org_id=str(row.org_id),
        image_api_base_url=row.image_api_base_url,
        image_api_key=row.image_api_key,
        image_models=org_settings.image_models_of(row),
        default_image_model=row.default_image_model,
        planner_model=row.planner_model,
    )


@router.get("/models")
async def get_models(user: CurrentUser, session: SessionDep) -> OrgModelsOut:
    """创作页可选的生图模型，成员可见，不含密钥。"""
    if user.org_id is None:
        return OrgModelsOut()
    org = await session.get(Organization, user.org_id)
    if org is None:
        return OrgModelsOut()
    row = await org_settings.get_or_create(session, org)
    return OrgModelsOut(
        models=org_settings.image_models_of(row),
        default_model=row.default_image_model,
        planner_model=row.planner_model,
    )
