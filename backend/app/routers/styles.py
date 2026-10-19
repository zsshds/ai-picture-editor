import uuid

from fastapi import APIRouter, HTTPException, status

from app.db import SessionDep
from app.deps import AdminUser, CurrentUser
from app.models import Organization, Style
from app.schemas.style import StyleIn, StyleOut
from app.services import styles

router = APIRouter(prefix="/styles", tags=["styles"])


async def _org_of(session, user) -> Organization:
    if user.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await session.get(Organization, user.org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "组织不存在")
    return org


@router.get("")
async def list_styles(user: CurrentUser, session: SessionDep) -> list[StyleOut]:
    """组织的风格预设，全员共享可见。"""
    org = await _org_of(session, user)
    return [StyleOut.model_validate(style) for style in await styles.list_of(session, org.id)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_style(payload: StyleIn, admin: AdminUser, session: SessionDep) -> StyleOut:
    org = await _org_of(session, admin)
    style = await styles.create(session, org, admin, payload)
    return StyleOut.model_validate(style)


@router.put("/{style_id}")
async def update_style(
    style_id: uuid.UUID, payload: StyleIn, admin: AdminUser, session: SessionDep
) -> StyleOut:
    org = await _org_of(session, admin)
    style = await session.get(Style, style_id)
    if style is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在")
    try:
        style = await styles.update(session, org, style, payload)
    except styles.StyleNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在") from None
    return StyleOut.model_validate(style)


@router.delete("/{style_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_style(style_id: uuid.UUID, admin: AdminUser, session: SessionDep) -> None:
    org = await _org_of(session, admin)
    style = await session.get(Style, style_id)
    if style is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在")
    try:
        await styles.delete(session, org, style)
    except styles.StyleNotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "风格不存在") from None
