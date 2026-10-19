import httpx
import pytest
import uuid
from httpx import ASGITransport

from sqlalchemy import select

from app.db import SessionFactory
from app.main import app
from app.models import Organization, User
from app.models.user import ROLE_ADMIN, ROLE_MEMBER
from app.services import orgs


async def _set_role(username: str, role: str) -> None:
    async with SessionFactory() as session:
        user = await session.scalar(select(User).where(User.username == username))
        assert user is not None
        user.role = role
        await session.commit()


@pytest.fixture
async def admin(client: httpx.AsyncClient, credentials: dict) -> httpx.AsyncClient:
    """管理员身份直接落库，测试不依赖默认组织当前的管理员状态。"""
    await client.post("/api/auth/register", json=credentials)
    await _set_role(credentials["username"], ROLE_ADMIN)
    return client


@pytest.fixture
async def member(other_credentials: dict):
    """独立的会话，避免与 admin 的 client 共用 Cookie 互相顶号。"""
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        await c.post("/api/auth/register", json=other_credentials)
        yield c


async def test_register_joins_default_org(
    admin: httpx.AsyncClient, credentials: dict, member: httpx.AsyncClient, other_credentials: dict
):
    body = (await admin.get("/api/auth/me")).json()
    assert body["role"] == "admin"
    assert body["org_name"] == "默认组织"

    body = (await member.get("/api/auth/me")).json()
    assert body["role"] == "member"
    assert body["org_name"] == "默认组织"


async def test_org_without_admin_promotes_earliest_member():
    """最后一个管理员离开后，组织里最早的成员自动补位。"""
    suffix = uuid.uuid4().hex[:8]
    async with SessionFactory() as session:
        org = Organization(name=f"测试组织-{suffix}")
        session.add(org)
        await session.flush()
        session.add_all(
            [
                User(username=f"test_a{suffix}", password_hash="x", org_id=org.id, role=ROLE_MEMBER),
                User(username=f"test_b{suffix}", password_hash="x", org_id=org.id, role=ROLE_MEMBER),
            ]
        )
        await session.commit()
        org_id = org.id

    try:
        async with SessionFactory() as session:
            assert not await orgs.has_admin(session, org_id)
            await orgs.ensure_admin(session, org_id)
            assert await orgs.has_admin(session, org_id)
            members = await orgs.members_of(session, org_id)
            assert [m.role for m in members].count(ROLE_ADMIN) == 1
            assert [m.role for m in members].count(ROLE_MEMBER) == 1
    finally:
        async with SessionFactory() as session:
            org = await session.get(Organization, org_id)
            if org is not None:
                await session.delete(org)
                await session.commit()


async def test_member_cannot_read_or_write_settings(
    admin: httpx.AsyncClient, member: httpx.AsyncClient
):
    assert (await member.get("/api/settings")).status_code == 403
    assert (await member.put("/api/settings", json={})).status_code == 403
    assert (await member.post("/api/styles", json={"name": "x", "prompt": "y"})).status_code == 403

    # 成员能看到创作页需要的模型列表（不含密钥）
    body = (await member.get("/api/settings/models")).json()
    assert "models" in body
    assert "image_api_key" not in body


async def test_admin_updates_settings_and_key_is_plaintext(admin: httpx.AsyncClient):
    payload = {
        "image_api_base_url": "https://example.com",
        "image_api_key": "sk-plain-123",
        "image_models": ["m-one", "m-two"],
        "default_image_model": "m-one",
        "planner_model": "qwen-plus",
    }
    body = (await admin.put("/api/settings", json=payload)).json()
    assert body["image_api_key"] == "sk-plain-123"
    assert body["image_models"] == ["m-one", "m-two"]

    body = (await admin.get("/api/settings")).json()
    assert body["image_api_key"] == "sk-plain-123"

    models = (await admin.get("/api/settings/models")).json()
    assert models["models"] == ["m-one", "m-two"]
    assert models["default_model"] == "m-one"
    assert models["planner_model"] == "qwen-plus"


async def test_generation_rejects_model_outside_org_list(admin: httpx.AsyncClient):
    await admin.put(
        "/api/settings",
        json={"image_models": ["m-one"], "default_image_model": "m-one"},
    )
    ok = await admin.post(
        "/api/generations", json={"prompt": "一只猫", "model": "m-one"}
    )
    assert ok.status_code == 202

    bad = await admin.post(
        "/api/generations", json={"prompt": "一只猫", "model": "not-in-list"}
    )
    assert bad.status_code == 400


async def test_style_prompt_is_composed_into_generation(admin: httpx.AsyncClient):
    from app.models import ToolRun

    await admin.post("/api/styles", json={"name": "日系", "prompt": "胶片质感，低饱和度"})
    body = (await admin.get("/api/styles")).json()
    style_id = body[0]["id"]

    run = (
        await admin.post(
            "/api/generations",
            json={"prompt": "一只猫", "style_id": style_id},
        )
    ).json()

    async with SessionFactory() as session:
        record = await session.get(ToolRun, run["id"])
        assert record is not None
        assert "一只猫" in record.params["prompt"]
        assert "胶片质感" in record.params["prompt"]


async def test_admin_manages_members(
    admin: httpx.AsyncClient, member: httpx.AsyncClient, other_credentials: dict
):
    username = other_credentials["username"]

    body = (await admin.get("/api/org")).json()
    member_id = next(m["id"] for m in body["members"] if m["username"] == username)

    promoted = await admin.patch(f"/api/org/members/{member_id}", json={"role": "admin"})
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"

    demoted = await admin.patch(f"/api/org/members/{member_id}", json={"role": "member"})
    assert demoted.json()["role"] == "member"

    # 默认组织是兜底去处，成员不能被移出
    removed = await admin.delete(f"/api/org/members/{member_id}")
    assert removed.status_code == 400


async def test_member_cannot_manage_members(
    admin: httpx.AsyncClient, member: httpx.AsyncClient
):
    assert (await member.get("/api/settings")).status_code == 403
    me = (await member.get("/api/auth/me")).json()
    body = (await admin.get("/api/org")).json()
    other = next(m["id"] for m in body["members"] if m["username"] != me["username"])
    assert (await member.delete(f"/api/org/members/{other}")).status_code == 403
    assert (
        await member.post("/api/org/members", json={"username": "test_nobody123"})
    ).status_code == 403
