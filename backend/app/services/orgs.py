import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Organization, User
from app.models.user import ROLE_ADMIN, ROLE_MEMBER

DEFAULT_ORG_NAME = "默认组织"


class OrgNotFound(Exception):
    pass


class NotAllowed(Exception):
    pass


async def get(session: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await session.get(Organization, org_id)
    if org is None:
        raise OrgNotFound
    return org


async def default_org(session: AsyncSession) -> Organization:
    """全站默认组织：新注册成员的落点，没有则创建。"""
    org = await session.scalar(select(Organization).where(Organization.name == DEFAULT_ORG_NAME))
    if org is not None:
        return org
    org = Organization(name=DEFAULT_ORG_NAME)
    session.add(org)
    try:
        await session.commit()
    except IntegrityError:
        # 并发注册时另一个请求已创建，读回来即可
        await session.rollback()
        org = await session.scalar(
            select(Organization).where(Organization.name == DEFAULT_ORG_NAME)
        )
    return org


async def create(session: AsyncSession, name: str, owner: User) -> Organization:
    """管理员另立组织：自己成为新组织的管理员并迁入，原组织自动补位管理员。"""
    if not owner.is_admin:
        raise NotAllowed("只有管理员可以创建组织")
    old_org_id = owner.org_id
    org = Organization(name=name)
    session.add(org)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise NotAllowed("组织名已存在") from exc

    owner.org_id = org.id
    owner.role = ROLE_ADMIN
    await session.commit()
    if old_org_id is not None:
        # 与 remove_member/add_member 一致：离开的组织不能没人管
        await ensure_admin(session, old_org_id)
    return org


async def members_of(session: AsyncSession, org_id: uuid.UUID) -> list[User]:
    result = await session.scalars(
        select(User).where(User.org_id == org_id).order_by(User.created_at, User.id)
    )
    return list(result)


async def member_count(session: AsyncSession, org_id: uuid.UUID) -> int:
    return await session.scalar(
        select(func.count()).select_from(User).where(User.org_id == org_id)
    )


async def has_admin(session: AsyncSession, org_id: uuid.UUID) -> bool:
    count = await session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.org_id == org_id, User.role == ROLE_ADMIN)
    )
    return bool(count)


async def ensure_admin(session: AsyncSession, org_id: uuid.UUID) -> None:
    """组织必须有管理员：最后一个管理员离开时，把最早的成员提升为管理员。"""
    if await has_admin(session, org_id):
        return
    member = await session.scalar(
        select(User)
        .where(User.org_id == org_id)
        .order_by(User.created_at, User.id)
        .limit(1)
    )
    if member is not None:
        member.role = ROLE_ADMIN
        await session.commit()


async def add_member(session: AsyncSession, org: Organization, username: str) -> User:
    """把已有用户拉进组织（从原组织迁出，重置为成员）。"""
    user = await session.scalar(select(User).where(User.username == username))
    if user is None:
        raise NotAllowed("用户不存在")
    if user.org_id == org.id:
        raise NotAllowed("该用户已在本组织")

    old_org_id = user.org_id
    user.org_id = org.id
    user.role = ROLE_MEMBER
    await session.commit()
    if old_org_id is not None:
        await ensure_admin(session, old_org_id)
    return user


async def set_role(session: AsyncSession, org: Organization, user: User, role: str) -> User:
    if user.org_id != org.id:
        raise NotAllowed("成员不在本组织")
    if role not in (ROLE_ADMIN, ROLE_MEMBER):
        raise NotAllowed("未知的身份")
    user.role = role
    await session.commit()
    await ensure_admin(session, org.id)
    return user


async def remove_member(session: AsyncSession, org: Organization, user: User) -> User:
    if user.org_id != org.id:
        raise NotAllowed("成员不在本组织")
    if org.name == DEFAULT_ORG_NAME:
        raise NotAllowed("默认组织是成员的兜底去处，不能移除其成员")

    fallback = await default_org(session)
    user.org_id = fallback.id
    user.role = ROLE_MEMBER
    await session.commit()
    await ensure_admin(session, org.id)
    return user
