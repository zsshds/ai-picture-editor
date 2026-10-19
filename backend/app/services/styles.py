import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Organization, Style, User
from app.schemas.style import StyleIn


class StyleNotFound(Exception):
    pass


async def list_of(session: AsyncSession, org_id: uuid.UUID) -> list[Style]:
    result = await session.scalars(
        select(Style).where(Style.org_id == org_id).order_by(Style.created_at)
    )
    return list(result)


async def get_for_org(session: AsyncSession, org_id: uuid.UUID, style_id: uuid.UUID) -> Style:
    style = await session.get(Style, style_id)
    if style is None or style.org_id != org_id:
        raise StyleNotFound
    return style


async def create(session: AsyncSession, org: Organization, admin: User, data: StyleIn) -> Style:
    style = Style(org_id=org.id, created_by=admin.id, **data.model_dump())
    session.add(style)
    await session.commit()
    await session.refresh(style)
    return style


async def update(session: AsyncSession, org: Organization, style: Style, data: StyleIn) -> Style:
    if style.org_id != org.id:
        raise StyleNotFound
    for key, value in data.model_dump().items():
        setattr(style, key, value)
    await session.commit()
    await session.refresh(style)
    return style


async def delete(session: AsyncSession, org: Organization, style: Style) -> None:
    if style.org_id != org.id:
        raise StyleNotFound
    await session.delete(style)
    await session.commit()
