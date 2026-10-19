from contextvars import ContextVar
from functools import lru_cache

from langchain_core.utils.function_calling import convert_to_openai_function
from langchain_openai import ChatOpenAI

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
def _bound(model_name: str, api_key: str, base_url: str):
    """已绑定工具的规划模型。以 (model, api_key, base_url) 为缓存键，多组织互不串扰。"""
    if not api_key:
        raise PlannerUnavailable("未配置 DASHSCOPE_API_KEY，对话指令不可用")

    model = ChatOpenAI(
        model=model_name,
        api_key=api_key,
        base_url=f"{base_url}{_COMPATIBLE_PATH}",
        temperature=0,
    )
    return model.bind_tools([_schema_of(spec) for spec in SPECS])


def planner():
    """绑定全部已注册工具的规划模型。工具增减无需改动此处。"""
    return _bound(*_effective())


def reset_planner_cache() -> None:
    """配置变更后丢弃缓存的模型实例（测试与运行时共用）。"""
    _bound.cache_clear()
