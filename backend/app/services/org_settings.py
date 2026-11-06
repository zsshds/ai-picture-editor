import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models import OrgSetting, Organization, User
from app.providers.base import ProviderConfig


class SettingsNotFound(Exception):
    pass


async def get_or_create(session: AsyncSession, org: Organization) -> OrgSetting:
    row = await session.scalar(select(OrgSetting).where(OrgSetting.org_id == org.id))
    if row is None:
        row = OrgSetting(org_id=org.id)
        session.add(row)
        await session.commit()
    return row


def image_models_of(row: OrgSetting) -> list[str]:
    return [str(item) for item in (row.image_models or [])]


def resolve_model(row: OrgSetting, requested: str | None) -> str:
    """成员可从管理员配置的列表中选模型；不选或选了不存在的值时回默认。"""
    models = image_models_of(row)
    if requested and requested in models:
        return requested
    if row.default_image_model:
        return row.default_image_model
    if models:
        return models[0]
    return get_settings().text_to_image_model


def provider_config(row: OrgSetting, model: str | None = None) -> ProviderConfig:
    """组织设置优先，留空的字段回退到全局 .env 配置。"""
    settings = get_settings()
    name = row.image_provider or settings.image_provider
    resolved = resolve_model(row, model)
    return ProviderConfig(
        name=name,
        api_key=row.image_api_key or settings.dashscope_api_key,
        base_url=row.image_api_base_url or settings.dashscope_base_url,
        generate_model=resolved,
        # OpenAI 兼容网关的编辑与生成共用同一个模型；DashScope 编辑有专用模型
        edit_model=resolved if name == "openai" else settings.image_edit_model,
    )


def planner_config(row: OrgSetting) -> tuple[str, str, str]:
    """编排模型组织内统一：返回 (model, api_key, base_url)，空值回退全局。"""
    settings = get_settings()
    base_url = (row.image_api_base_url or settings.dashscope_base_url).rstrip("/")
    if (row.image_provider or settings.image_provider) == "openai":
        # OpenAI 兼容网关：规划模型直接走 /v1，不再拼 DashScope 兼容路径
        base_url = f"{base_url}/v1"
    return (
        row.planner_model or settings.planner_model,
        row.image_api_key or settings.dashscope_api_key,
        base_url,
    )


async def for_user(session: AsyncSession, user: User) -> OrgSetting:
    if user.org_id is None:
        raise SettingsNotFound("用户尚未加入任何组织")
    org = await session.get(Organization, user.org_id)
    if org is None:
        raise SettingsNotFound("组织不存在")
    return await get_or_create(session, org)
