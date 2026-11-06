import contextvars
from functools import lru_cache

from app.config import get_settings
from app.providers.base import (
    EditRequest,
    GenerateRequest,
    ImageProvider,
    ProviderConfig,
    ProviderError,
)
from app.providers.mock import MockImageProvider

# 执行工具期间由调用方（services.tools.execute）按组织的设置临时绑定。
# 用 ContextVar 而非全局变量，并发生成的多个任务互不串扰。
_current_config: contextvars.ContextVar[ProviderConfig | None] = contextvars.ContextVar(
    "provider_config", default=None
)


def bind_org_config(config: ProviderConfig) -> contextvars.Token:
    return _current_config.set(config)


def reset_org_config(token: contextvars.Token) -> None:
    _current_config.reset(token)


def current_config() -> ProviderConfig:
    bound = _current_config.get()
    if bound is not None:
        return bound

    settings = get_settings()
    return ProviderConfig(
        name=settings.image_provider,
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
        generate_model=settings.text_to_image_model,
        edit_model=settings.image_edit_model,
    )


def get_image_provider() -> ImageProvider:
    """按当前生效的组织配置选择实现。新增平台只需在此登记，调用方无需改动。"""
    config = current_config()

    if config.name == "mock":
        return MockImageProvider()
    if config.name == "dashscope":
        from app.providers.dashscope import DashScopeImageProvider

        return DashScopeImageProvider(config)
    if config.name == "openai":
        from app.providers.openai import OpenAIImageProvider

        return OpenAIImageProvider(config)

    raise ProviderError(f"未知的 IMAGE_PROVIDER：{config.name}")


__all__ = [
    "EditRequest",
    "GenerateRequest",
    "ImageProvider",
    "ProviderConfig",
    "ProviderError",
    "bind_org_config",
    "current_config",
    "get_image_provider",
    "reset_org_config",
]
