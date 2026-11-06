"""规划模型的真实 SDK 协议适配测试，HTTP 层隔离外部服务。"""

import json

import httpx
import pytest
from langchain_core.messages import HumanMessage
from openai import BadRequestError

from app.agent import llm


@pytest.fixture
async def planner_transport(monkeypatch):
    clients = []
    constructor = llm.ChatOpenAI

    def install(handler, model="gpt-6.1-sol", base_url="https://gateway.example/v1"):
        def build(**kwargs):
            client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            clients.append(client)
            return constructor(**kwargs, http_async_client=client, max_retries=0)

        monkeypatch.setattr(llm, "ChatOpenAI", build)
        llm.reset_planner_cache()
        return llm.bind_planner_config((model, "sk-planner-test", base_url))

    yield install
    llm.reset_planner_cache()
    for client in clients:
        await client.aclose()


@pytest.fixture(autouse=True)
async def restore_planner_config():
    token = llm.bind_planner_config(("", "", ""))
    yield
    llm.reset_planner_config(token)


def _chat_response():
    return {
        "id": "chatcmpl-test", "object": "chat.completion", "created": 1,
        "model": "qwen-plus",
        "choices": [{
            "index": 0, "finish_reason": "tool_calls",
            "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{
                    "id": "call-upscale", "type": "function",
                    "function": {"name": "upscale_image", "arguments": '{"scale": 2}'},
                }],
            },
        }],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
    }


def _responses_response():
    return {
        "id": "resp-test", "object": "response", "created_at": 1,
        "status": "completed", "model": "gpt-6.1-sol", "error": None,
        "output": [{
            "id": "fc-test", "type": "function_call", "call_id": "call-upscale",
            "name": "upscale_image", "arguments": '{"scale": 2}', "status": "completed",
        }],
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    }


async def test_planner_retries_responses_only_when_gateway_requires_it(planner_transport):
    paths = []

    async def handler(request):
        paths.append(request.url.path)
        body = json.loads(request.content)
        assert body["model"] == "gpt-6.1-sol"
        assert request.headers["Authorization"] == "Bearer sk-planner-test"
        if request.url.path == "/v1/chat/completions":
            return httpx.Response(400, json={"error": {
                "message": "Function tools with reasoning_effort are not supported. "
                "To use function tools, use /v1/responses.",
                "type": "invalid_request_error", "param": "reasoning_effort",
                "code": "validation_error",
            }})
        assert request.url.path == "/v1/responses"
        assert "messages" not in body
        assert "temperature" not in body
        assert body["store"] is False
        assert any(item.get("role") == "user" for item in body["input"])
        tool = next(tool for tool in body["tools"] if tool.get("name") == "upscale_image")
        assert "scale" in tool["parameters"]["properties"]
        return httpx.Response(200, json=_responses_response())

    planner_transport(handler)
    message = await llm.planner().ainvoke([HumanMessage("提高清晰度")])

    assert paths == ["/v1/chat/completions", "/v1/responses"]
    assert message.tool_calls[0]["name"] == "upscale_image"
    assert message.tool_calls[0]["args"] == {"scale": 2}


async def test_dashscope_planner_keeps_chat_completions(planner_transport):
    paths = []

    async def handler(request):
        paths.append(request.url.path)
        body = json.loads(request.content)
        assert body["model"] == "qwen-plus"
        assert body["tools"]
        return httpx.Response(200, json=_chat_response())

    planner_transport(handler, model="qwen-plus", base_url="https://dashscope.example")
    message = await llm.planner().ainvoke([HumanMessage("提高清晰度")])

    assert paths == ["/compatible-mode/v1/chat/completions"]
    assert message.tool_calls[0]["name"] == "upscale_image"


async def test_unrelated_bad_request_is_not_retried(planner_transport):
    paths = []

    async def handler(request):
        paths.append(request.url.path)
        return httpx.Response(400, json={"error": {
            "message": "Invalid model", "type": "invalid_request_error",
        }})

    planner_transport(handler)
    with pytest.raises(BadRequestError):
        await llm.planner().ainvoke([HumanMessage("提高清晰度")])
    assert paths == ["/v1/chat/completions"]
