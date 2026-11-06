"""OpenAI 兼容 Provider 与组织协议选择的单元测试。"""

import json

import httpx
import pytest

from app.config import get_settings
from app.db import SessionFactory
from app.models import OrgSetting, Organization
from app.providers import GenerateRequest, EditRequest, ProviderError, ProviderConfig, get_image_provider
from app.providers.openai import _size_of
from app.services import org_settings


def _build(handler, base_url: str = "https://gw.example"):
    from app.providers.openai import OpenAIImageProvider

    provider = OpenAIImageProvider(
        ProviderConfig(
            name="openai",
            api_key="sk-test",
            base_url=base_url,
            generate_model="gpt-image-2",
            edit_model="gpt-image-2",
        )
    )
    provider._client = httpx.AsyncClient(
        base_url=base_url,
        headers={"Authorization": "Bearer sk-test"},
        transport=httpx.MockTransport(handler),
    )
    return provider


def _b64_body(count: int = 1) -> dict:
    import base64

    png = base64.b64encode(b"png-bytes").decode()
    return {"data": [{"b64_json": png} for _ in range(count)]}


async def test_generate_uses_b64_response():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/generations"
        body = json.loads(request.content)
        assert body["model"] == "gpt-image-2"
        assert body["n"] == 2
        assert body["size"] == "1536x1024"
        return httpx.Response(200, json=_b64_body(2))

    provider = _build(handler)
    images = await provider.generate(
        GenerateRequest(
            prompt="一只猫", width=1600, height=900, count=2
        )
    )
    assert images == [b"png-bytes", b"png-bytes"]


@pytest.mark.parametrize("formats", [("PNG",), ("PNG", "JPEG", "WEBP")])
async def test_generate_with_references_posts_images_to_edits(formats):
    from email import policy
    from email.parser import BytesParser

    from tests.test_assets import make_image

    references = [make_image(fmt=fmt) for fmt in formats]

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/edits"
        assert "multipart/form-data" in request.headers["Content-Type"]
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {request.headers['Content-Type']}\r\n\r\n".encode()
            + await request.aread()
        )
        parts = list(message.iter_parts())
        fields = {
            part.get_param("name", header="content-disposition"):
            part.get_payload(decode=True).decode("utf-8").strip()
            for part in parts if part.get_filename() is None
        }
        assert fields["model"] == "selected-image-model"
        assert fields["n"] == "2"
        assert fields["size"] == "1024x1536"
        assert "细化原图" in fields["prompt"]
        assert "文字、水印" in fields["prompt"]
        images = [part for part in parts if part.get_filename() is not None]
        assert [part.get_payload(decode=True) for part in images] == references
        assert [part.get_content_type() for part in images] == [
            f"image/{fmt.lower()}" for fmt in formats
        ]
        expected_field = "image" if len(formats) == 1 else "image[]"
        assert all(
            part.get_param("name", header="content-disposition") == expected_field
            for part in images
        )
        return httpx.Response(200, json=_b64_body(2))

    provider = _build(handler)
    images = await provider.generate(
        GenerateRequest(
            prompt="细化原图", width=900, height=1600, count=2,
            negative_prompt="文字、水印", references=references, model="selected-image-model",
        )
    )
    assert images == [b"png-bytes", b"png-bytes"]


async def test_generate_downloads_url_results():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/images/generations":
            return httpx.Response(200, json={"data": [{"url": "https://cdn.example/a.png"}]})
        return httpx.Response(200, content=b"downloaded")

    provider = _build(handler)
    images = await provider.generate(
        GenerateRequest(
            prompt="一只猫", width=1024, height=1024
        )
    )
    assert images == [b"downloaded"]


async def test_error_message_from_gateway():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "余额不足"}})

    provider = _build(handler)
    with pytest.raises(ProviderError) as exc_info:
        await provider.generate(
            GenerateRequest(
                prompt="x", width=1024, height=1024
            )
        )
    assert "余额不足" in str(exc_info.value)


async def test_edit_posts_multipart():
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/edits"
        assert "multipart/form-data" in request.headers["Content-Type"]
        content = (await request.aread()).decode(errors="ignore")
        assert "gpt-image-2" in content
        return httpx.Response(200, json=_b64_body())

    provider = _build(handler)
    images = await provider.edit(
        EditRequest(
            prompt="换背景", image=b"raw-image", count=1
        )
    )
    assert images == [b"png-bytes"]


def test_size_mapping():
    assert _size_of(1600, 900) == "1536x1024"
    assert _size_of(900, 1600) == "1024x1536"
    assert _size_of(1024, 1024) == "1024x1024"
    assert _size_of(None, None) == "auto"


async def test_org_provider_switches_config():
    """组织选择 openai 协议时，provider 名称与编辑模型随之切换，planner 指向 /v1。"""
    from sqlalchemy import select

    suffix = "provtest"
    async with SessionFactory() as session:
        org = Organization(name=f"协议测试-{suffix}")
        session.add(org)
        await session.flush()
        row = OrgSetting(
            org_id=org.id,
            image_provider="openai",
            image_api_base_url="https://www.dmxapi.cn",
            image_api_key="sk-x",
            image_models=["gpt-image-2"],
        )
        session.add(row)
        await session.commit()
        org_id = org.id
    try:
        async with SessionFactory() as session:
            org = await session.get(Organization, org_id)
            row = await org_settings.get_or_create(session, org)
            config = org_settings.provider_config(row)
            assert config.name == "openai"
            assert config.generate_model == "gpt-image-2"
            assert config.edit_model == "gpt-image-2"
            model, key, base = org_settings.planner_config(row)
            assert base == "https://www.dmxapi.cn/v1"
            assert key == "sk-x"

            # 未选协议的组织保持全局默认
            row.image_provider = ""
            config = org_settings.provider_config(row)
            assert config.name == get_settings().image_provider
            _, _, base = org_settings.planner_config(row)
            assert base == "https://www.dmxapi.cn"
    finally:
        from sqlalchemy import delete

        async with SessionFactory() as session:
            await session.execute(delete(OrgSetting).where(OrgSetting.org_id == org_id))
            await session.execute(delete(Organization).where(Organization.id == org_id))
            await session.commit()
