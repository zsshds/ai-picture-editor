import asyncio
import base64
import io

import httpx
from PIL import Image

from app.config import get_settings
from app.providers.base import (
    EditRequest,
    GenerateRequest,
    ImageProvider,
    ProgressCallback,
    ProviderConfig,
    ProviderError,
)

_GENERATIONS_PATH = "/v1/images/generations"
_EDITS_PATH = "/v1/images/edits"
_GENERATE_TIMEOUT = 300.0
_EDIT_TIMEOUT = 180.0

# gpt-image 系模型支持的画幅，按请求宽高比就近映射
_LANDSCAPE = "1536x1024"
_PORTRAIT = "1024x1536"
_SQUARE = "1024x1024"
_AUTO = "auto"


class OpenAIImageProvider(ImageProvider):
    """OpenAI 兼容网关的图像实现（DMXAPI、one-api/new-api 等聚合服务）。

    文生图 POST /v1/images/generations，编辑/扩图 POST /v1/images/edits。
    响应的图片可能是 b64_json 也可能是 url，两种都要兜住。
    """

    name = "openai"

    def __init__(self, config: ProviderConfig | None = None) -> None:
        settings = get_settings()
        config = config or ProviderConfig(
            name="openai",
            api_key=settings.dashscope_api_key,
            base_url=settings.dashscope_base_url,
            generate_model=settings.text_to_image_model,
            edit_model=settings.image_edit_model,
        )
        if not config.api_key:
            raise ProviderError("未配置图像服务 API Key")
        self._generate_model = config.generate_model
        self._edit_model = config.edit_model
        base_url = config.base_url.rstrip("/")
        if base_url.endswith("/v1"):
            # 容错：管理员把含 /v1 的网关地址直接填进来
            base_url = base_url[: -len("/v1")]
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {config.api_key}"},
            timeout=60.0,
        )

    async def generate(
        self, request: GenerateRequest, on_progress: ProgressCallback | None = None
    ) -> list[bytes]:
        if on_progress:
            await on_progress(15, "提交生成")
        payload = {
            "model": request.model or self._generate_model,
            "prompt": self._prompt(request.prompt, request.negative_prompt),
            "n": request.count,
            "size": _size_of(request.width, request.height),
        }
        if request.references:
            field = "image" if len(request.references) == 1 else "image[]"
            files = [
                (field, _reference_file(image, index))
                for index, image in enumerate(request.references)
            ]
            response = await self._client.post(
                _EDITS_PATH, data=payload, files=files, timeout=_GENERATE_TIMEOUT
            )
        else:
            response = await self._client.post(
                _GENERATIONS_PATH, json=payload, timeout=_GENERATE_TIMEOUT
            )
        items = self._parse(response)
        if on_progress:
            await on_progress(70, "取回结果")
        return list(await asyncio.gather(*(self._materialize(item) for item in items)))

    async def edit(
        self, request: EditRequest, on_progress: ProgressCallback | None = None
    ) -> list[bytes]:
        if on_progress:
            await on_progress(15, "提交编辑")
        data = {
            "model": self._edit_model,
            "prompt": self._prompt(request.prompt, request.negative_prompt),
            "n": str(request.count),
            "size": _size_of(request.width, request.height),
        }
        files = {"image": ("image.png", request.image, "image/png")}
        response = await self._client.post(_EDITS_PATH, data=data, files=files, timeout=_EDIT_TIMEOUT)
        items = self._parse(response)
        if on_progress:
            await on_progress(70, "取回结果")
        return list(await asyncio.gather(*(self._materialize(item) for item in items)))

    async def upscale(
        self, image: bytes, scale: int, on_progress: ProgressCallback | None = None
    ) -> bytes:
        """兼容网关没有独立超分接口，用提示词编辑重绘放大。"""
        source = Image.open(io.BytesIO(image))
        width, height = source.width * scale, source.height * scale
        results = await self.edit(
            EditRequest(
                prompt="提高清晰度，保持主体、构图和颜色不变，不要添加新元素。",
                image=image,
                width=width,
                height=height,
            ),
            on_progress,
        )
        return results[0]

    def _prompt(self, prompt: str, negative_prompt: str | None) -> str:
        """OpenAI 图像接口没有独立的负向提示词字段，拼接进正文。"""
        if negative_prompt:
            return f"{prompt}\n\n避免出现：{negative_prompt}"
        return prompt

    def _parse(self, response: httpx.Response) -> list[str]:
        """返回 b64_json 或 url 的混合列表，交给 _materialize 统一取回。"""
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderError(f"模型服务返回非 JSON 响应（HTTP {response.status_code}）") from exc

        if response.status_code != httpx.codes.OK or "error" in body:
            message = (body.get("error") or {}).get("message") if isinstance(body, dict) else None
            raise ProviderError(message or f"模型服务错误 HTTP {response.status_code}")

        items: list[str] = []
        for item in body.get("data") or []:
            value = item.get("b64_json") or item.get("url")
            if value:
                items.append(value)
        if not items:
            raise ProviderError("模型服务未返回图片")
        return items

    async def _materialize(self, value: str) -> bytes:
        if value.startswith(("http://", "https://")):
            response = await self._client.get(value)
            if response.status_code != httpx.codes.OK:
                raise ProviderError("生成结果下载失败")
            return response.content
        return base64.b64decode(value)


def _reference_file(image: bytes, index: int) -> tuple[str, bytes, str]:
    """参考图已在上传时校验，按实际格式设置文件名与 MIME，保留原始字节。"""
    with Image.open(io.BytesIO(image)) as source:
        image_format = (source.format or "PNG").lower()
    extension = "jpg" if image_format == "jpeg" else image_format
    return f"reference-{index}.{extension}", image, f"image/{image_format}"


def _size_of(width: int | None, height: int | None) -> str:
    """按宽高比映射到接口支持的画幅；未指定时交给服务端 auto。"""
    if not width or not height:
        return _AUTO
    ratio = width / height
    if ratio > 1.2:
        return _LANDSCAPE
    if ratio < 0.83:
        return _PORTRAIT
    return _SQUARE
