import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Organization, User
from app.models.user import ROLE_ADMIN, ROLE_MEMBER
from app.security import hash_password, verify_password
from app.services import orgs


class UsernameTaken(Exception):
    pass


class InvalidCredentials(Exception):
    pass


async def register(session: AsyncSession, username: str, password: str) -> User:
    """注册进默认组织；默认组织还没有管理员时，首位成员自动成为管理员。"""
    fallback = await orgs.default_org(session)
    is_first_admin = not await orgs.has_admin(session, fallback.id)
    user = User(
        username=username,
        password_hash=hash_password(password),
        org_id=fallback.id,
        role=ROLE_ADMIN if is_first_admin else ROLE_MEMBER,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise UsernameTaken from exc
    return user


async def authenticate(session: AsyncSession, username: str, password: str) -> User:
    user = await session.scalar(select(User).where(User.username == username))
    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentials
    return user


async def get_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def org_name_of(session: AsyncSession, user: User) -> str | None:
    if user.org_id is None:
        return None
    org = await session.get(Organization, user.org_id)
    return org.name if org else None
