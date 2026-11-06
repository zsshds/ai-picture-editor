from contextvars import ContextVar
from functools import lru_cache

from langchain_core.runnables import RunnableLambda
from langchain_core.utils.function_calling import convert_to_openai_function
from langchain_openai import ChatOpenAI
from openai import BadRequestError

from app.config import get_settings
from app.tools import SPECS, ToolSpec

# 图像模型必须走 DashScope 原生接口，纯文本的规划模型可用 OpenAI 兼容模式
_COMPATIBLE_PATH = "/compatible-mode/v1"


class PlannerUnavailable(Exception):
    """规划模型未配置或不可用。"""


# 编排模型组织内统一：调用方（services.agent）在规划前绑定组织设置，
# 用 ContextVar 传递以保持 planner() 无参签名（测试会替换它）。
_planner_config: ContextVar[tuple[str, str, str]] = ContextVar(
    "planner_config", default=("", "", "")
)


def bind_planner_config(config: tuple[str, str, str]):
    return _planner_config.set(config)


def reset_planner_config(token) -> None:
    _planner_config.reset(token)


def _schema_of(spec: ToolSpec) -> dict:
    function = convert_to_openai_function(spec.params)
    function["name"] = spec.name
    function["description"] = spec.description

    parameters = function.get("parameters", {})
    for hidden in spec.agent_hidden:
        parameters.get("properties", {}).pop(hidden, None)
    parameters["required"] = [
        name for name in parameters.get("required", []) if name not in spec.agent_hidden
    ]
    return {"type": "function", "function": function}


def _effective() -> tuple[str, str, str]:
    model, api_key, base_url = _planner_config.get()
    settings = get_settings()
    return (
        model or settings.planner_model,
        api_key or settings.dashscope_api_key,
        base_url or settings.dashscope_base_url,
    )


@lru_cache(maxsize=32)
def _bound(
    model_name: str, api_key: str, base_url: str, use_responses_api: bool | None = None
):
    """按模型、凭据、接入点与协议缓存绑定，多组织互不串扰。"""
    if not api_key:
        raise PlannerUnavailable("未配置 API Key，对话指令不可用")

    # OpenAI 兼容网关的 base_url 已带 /v1；DashScope 原生域名补兼容模式路径
    suffix = "" if base_url.rstrip("/").endswith("/v1") else _COMPATIBLE_PATH
    model = ChatOpenAI(
        model=model_name,
        api_key=api_key,
        base_url=f"{base_url}{suffix}",
        temperature=None if use_responses_api else 0,
        use_responses_api=use_responses_api,
        store=False if use_responses_api else None,
    )
    return model.bind_tools([_schema_of(spec) for spec in SPECS])


def planner():
    """兼容原有 Chat Completions；仅在网关明确要求时切换 Responses 重试一次。"""
    config = _effective()
    model = _bound(*config)

    async def invoke(messages):
        try:
            return await model.ainvoke(messages)
        except BadRequestError as exc:
            message = str(exc).lower()
            if "/v1/responses" not in message or "tools" not in message:
                raise
            return await _bound(*config, use_responses_api=True).ainvoke(messages)

    return RunnableLambda(invoke)


def reset_planner_cache() -> None:
    """配置变更后丢弃缓存的模型实例（测试与运行时共用）。"""
    _bound.cache_clear()
