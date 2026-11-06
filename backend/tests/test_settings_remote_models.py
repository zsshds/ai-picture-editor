"""远端模型列表拉取：路径候选、格式兼容与鉴权错误。

用独立的测试组织，不读写默认组织，避免污染开发数据。
"""

import uuid

import httpx
import pytest
from httpx import ASGITransport

from app.db import SessionFactory
from app.main import app
from app.models import OrgSetting, Organization, User
from app.models.user import ROLE_ADMIN, ROLE_MEMBER
from app.security import hash_password


def _openai_body(models: list[str]) -> dict:
    return {"data": [{"id": name} for name in models]}


@pytest.fixture
async def isolated_org():
    """独立组织：管理员、成员和组织模型设置各一，测试后清理。"""
    suffix = uuid.uuid4().hex[:8]
    async with SessionFactory() as session:
        org = Organization(name=f"远端模型测试-{suffix}")
        session.add(org)
        await session.flush()
        admin = User(
            username=f"test_ra{suffix}",
            password_hash=hash_password("secret123"),
            org_id=org.id,
            role=ROLE_ADMIN,
        )
        member = User(
            username=f"test_rm{suffix}",
            password_hash=hash_password("secret123"),
            org_id=org.id,
            role=ROLE_MEMBER,
        )
        session.add_all([admin, member])
        await session.flush()
        session.add(
            OrgSetting(
                org_id=org.id,
                image_api_base_url="http://fake",
                image_api_key="sk-test",
            )
        )
        await session.commit()
        org_id = org.id

    async def login_as(username: str) -> httpx.AsyncClient:
        client = httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        response = await client.post(
            "/api/auth/login", json={"username": username, "password": "secret123"}
        )
        assert response.status_code == 200
        return client

    yield {"org_id": org_id, "admin": f"test_ra{suffix}", "member": f"test_rm{suffix}", "login": login_as}

    from sqlalchemy import delete


    async with SessionFactory() as session:
        await session.execute(delete(User).where(User.username.in_([admin.username, member.username])))
        await session.execute(delete(OrgSetting).where(OrgSetting.org_id == org_id))
        await session.execute(delete(Organization).where(Organization.id == org_id))
        await session.commit()


async def test_remote_models_openai_format(isolated_org, monkeypatch):
    """OpenAI 兼容的 /v1/models 返回 {data:[{id}]}，应解析为模型 ID 列表。"""
    seen: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers["Authorization"]))
        return httpx.Response(200, json=_openai_body(["m-b", "m-a", "m-b"]))

    def factory(base_url: str, api_key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr("app.routers.settings._make_client", factory)
    monkeypatch.setattr("app.routers.settings._CANDIDATE_PATHS", ("/v1/models",))
    client = await isolated_org["login"](isolated_org["admin"])

    response = await client.post("/api/settings/remote-models", json={})
    assert response.status_code == 200
    assert response.json()["models"] == ["m-a", "m-b"]  # 去重 + 排序
    assert seen == [("/v1/models", "Bearer sk-test")]


async def test_remote_models_dashscope_compatible_mode(isolated_org, monkeypatch):
    """第一个候选路径 404 时回退到下一个（OpenAI 风格 /v1/models）。"""
    paths: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_openai_body(["qwen-image-3.0-pro"]))
        return httpx.Response(404, json={"message": "not found"})

    def factory(base_url: str, api_key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr("app.routers.settings._make_client", factory)
    client = await isolated_org["login"](isolated_org["admin"])

    response = await client.post("/api/settings/remote-models", json={})
    assert response.status_code == 200
    assert response.json()["models"] == ["qwen-image-3.0-pro"]
    # 成功即止，不会请求后续候选路径
    assert paths == ["/compatible-mode/v1/models", "/v1/models"]


async def test_remote_models_plain_list_and_overrides(isolated_org, monkeypatch):
    """直接返回字符串数组的服务也能解析；请求体里的临时配置优先于已保存设置。"""

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer sk-temp"
        return httpx.Response(200, json=["solo-model"])

    def factory(base_url: str, api_key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr("app.routers.settings._make_client", factory)
    client = await isolated_org["login"](isolated_org["admin"])

    response = await client.post(
        "/api/settings/remote-models", json={"base_url": "http://other", "api_key": "sk-temp"}
    )
    assert response.status_code == 200
    assert response.json()["models"] == ["solo-model"]


async def test_remote_models_bad_key(isolated_org, monkeypatch):
    """401 时给出明确的鉴权提示。"""

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"message": "Invalid API-key"})

    def factory(base_url: str, api_key: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            transport=httpx.MockTransport(handler),
        )

    monkeypatch.setattr("app.routers.settings._make_client", factory)
    client = await isolated_org["login"](isolated_org["admin"])

    response = await client.post("/api/settings/remote-models", json={})
    assert response.status_code == 400
    assert "API Key" in response.json()["detail"]


async def test_remote_models_requires_admin(isolated_org):
    """成员无权拉取模型列表。"""
    client = await isolated_org["login"](isolated_org["member"])
    assert (await client.post("/api/settings/remote-models", json={})).status_code == 403


async def test_create_org_promotes_replacement_admin():
    """管理员另立组织后，原组织最早成员自动补位管理员（回归 bug 修复）。"""
    from sqlalchemy import select

    from app.services import orgs

    suffix = uuid.uuid4().hex[:8]
    async with SessionFactory() as session:
        old_org = Organization(name=f"旧组织-{suffix}")
        session.add(old_org)
        await session.flush()
        owner = User(
            username=f"test_co{suffix}",
            password_hash="x",
            org_id=old_org.id,
            role=ROLE_ADMIN,
        )
        earliest = User(
            username=f"test_ce{suffix}",
            password_hash="x",
            org_id=old_org.id,
            role=ROLE_MEMBER,
        )
        session.add_all([owner, earliest])
        await session.commit()
        old_org_id = old_org.id

    try:
        async with SessionFactory() as session:
            owner = await session.scalar(
                select(User).where(User.username == f"test_co{suffix}")
            )
            new_org = await orgs.create(session, f"新组织-{suffix}", owner)
            assert owner.org_id == new_org.id
            # 原组织补位：最早的成员被提升
            assert await orgs.has_admin(session, old_org_id)
            promoted = await session.scalar(
                select(User).where(User.username == f"test_ce{suffix}")
            )
            assert promoted.role == ROLE_ADMIN
    finally:
        from sqlalchemy import delete


        async with SessionFactory() as session:
            await session.execute(
                delete(User).where(User.username.in_([f"test_co{suffix}", f"test_ce{suffix}"]))
            )
            await session.execute(
                delete(Organization).where(
                    Organization.name.in_([f"旧组织-{suffix}", f"新组织-{suffix}"])
                )
            )
            await session.commit()
