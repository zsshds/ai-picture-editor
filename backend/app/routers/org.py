import uuid

from fastapi import APIRouter, HTTPException, status

from app.db import SessionDep
from app.deps import AdminUser, CurrentUser
from app.models import User
from app.schemas.org import (
    MemberAddIn,
    MemberOut,
    MemberRoleIn,
    OrgCreateIn,
    OrgDetailOut,
)
from app.services import orgs

router = APIRouter(prefix="/org", tags=["org"])


def _detail(org, members: list[User]) -> OrgDetailOut:
    return OrgDetailOut(
        id=org.id,
        name=org.name,
        members=[MemberOut.model_validate(member) for member in members],
    )


@router.get("")
async def my_org(user: CurrentUser, session: SessionDep) -> OrgDetailOut:
    """组织与成员名单，组织内全员可见。"""
    if user.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await orgs.get(session, user.org_id)
    return _detail(org, await orgs.members_of(session, org.id))


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_org(payload: OrgCreateIn, admin: AdminUser, session: SessionDep) -> OrgDetailOut:
    """管理员另立组织：自己成为新组织管理员并迁入，原组织自动补位管理员。"""
    try:
        org = await orgs.create(session, payload.name, admin)
    except orgs.NotAllowed as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return _detail(org, await orgs.members_of(session, org.id))


@router.post("/members", status_code=status.HTTP_201_CREATED)
async def add_member(
    payload: MemberAddIn, admin: AdminUser, session: SessionDep
) -> MemberOut:
    if admin.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await orgs.get(session, admin.org_id)
    try:
        member = await orgs.add_member(session, org, payload.username.strip())
    except orgs.NotAllowed as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return MemberOut.model_validate(member)


@router.patch("/members/{member_id}")
async def set_member_role(
    member_id: uuid.UUID,
    payload: MemberRoleIn,
    admin: AdminUser,
    session: SessionDep,
) -> MemberOut:
    if admin.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await orgs.get(session, admin.org_id)
    member = await session.get(User, member_id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "成员不存在")
    try:
        member = await orgs.set_role(session, org, member, payload.role)
    except orgs.NotAllowed as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
    return MemberOut.model_validate(member)


@router.delete("/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    member_id: uuid.UUID, admin: AdminUser, session: SessionDep
) -> None:
    if member_id == admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "不能移除自己")
    if admin.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await orgs.get(session, admin.org_id)
    member = await session.get(User, member_id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "成员不存在")
    try:
        await orgs.remove_member(session, org, member)
    except orgs.NotAllowed as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from None
