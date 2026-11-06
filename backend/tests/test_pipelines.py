import asyncio
import io
import uuid
import zipfile
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.db import SessionFactory
from app.models import ToolRun
from app.models.tool_run import RunStatus
from app.providers import ProviderError
from app.services import generation
from tests.test_sessions import upload


@pytest.fixture
async def signed_in(client: httpx.AsyncClient, credentials):
    response = await client.post("/api/auth/register", json=credentials)
    assert response.status_code == 201
    return client


async def create(client, **overrides):
    response = await client.post(
        "/api/pipelines",
        json={
            "name": "产品图流水线",
            "prompt": "浅木色桌面上的白色马克杯",
            "count": 3,
            **overrides,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


async def detail(client, pipeline_id, **params):
    response = await client.get(f"/api/pipelines/{pipeline_id}", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def execute_item(item):
    from app.tasks.pipelines import run_pipeline_item

    await run_pipeline_item({}, uuid.UUID(item["run_id"]))


async def execute_all(client, pipeline_id):
    body = await detail(client, pipeline_id)
    for item in body["items"]:
        await execute_item(item)
    return await detail(client, pipeline_id)


async def test_create_persists_queued_independent_items(signed_in):
    body = await create(signed_in, count=7, ratio="4:5")
    assert body["run"]["status"] == "queued"
    assert body["total"] == body["queued"] == 7
    assert body["succeeded"] == body["failed"] == 0
    saved = await detail(signed_in, body["run"]["id"])
    assert len(saved["items"]) == 7
    assert saved["input"]["ratio"] == "4:5"
    assert [item["index"] for item in saved["items"]] == list(range(1, 8))
    history = (await signed_in.get("/api/pipelines")).json()
    assert history[0]["run"]["id"] == body["run"]["id"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"count": 0},
        {"count": 1001},
        {"count": 1.5},
        {"prompt": " "},
        {"ratio": "7:3"},
        {"name": " "},
        {"reference_asset_ids": [str(uuid.uuid4()) for _ in range(4)]},
    ],
)
async def test_invalid_inputs_are_rejected(signed_in, overrides):
    response = await signed_in.post(
        "/api/pipelines",
        json={
            "name": "测试",
            "prompt": "马克杯",
            "count": 3,
            **overrides,
        },
    )
    assert response.status_code == 422


async def test_generates_one_image_per_slot_and_preserves_output(signed_in):
    body = await create(signed_in, count=3)
    result = await execute_all(signed_in, body["run"]["id"])
    assert result["run"]["status"] == "succeeded"
    assert result["run"]["progress"] == 100
    assert result["succeeded"] == 3
    assert result["queued"] == result["failed"] == 0
    assert all(item["output"]["source"] == "generate" for item in result["items"])
    assert len({item["output"]["id"] for item in result["items"]}) == 3
    async with SessionFactory() as session:
        children = [
            await session.get(ToolRun, uuid.UUID(item["run_id"])) for item in result["items"]
        ]
        assert all(child.params["count"] == 1 for child in children)
        assert len({child.params["seed"] for child in children}) == 3


async def test_duplicate_and_out_of_order_deliveries_do_not_generate_again(signed_in):
    body = await create(signed_in, count=2)
    pipeline_id = body["run"]["id"]
    items = (await detail(signed_in, pipeline_id))["items"]
    await execute_item(items[1])
    assert (await detail(signed_in, pipeline_id))["succeeded"] == 0
    await execute_item(items[0])
    first = (await detail(signed_in, pipeline_id))["items"][0]["output"]["id"]
    await execute_item(items[0])
    await execute_item(items[1])
    result = await detail(signed_in, pipeline_id)
    assert result["succeeded"] == 2
    assert result["items"][0]["output"]["id"] == first


async def test_partial_failure_keeps_results_and_continues(signed_in, monkeypatch):
    original = generation.get_image_provider()
    calls = 0

    class FlakyProvider:
        async def generate(self, request, on_progress=None):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise ProviderError("模型暂时不可用")
            return await original.generate(request, on_progress)

    monkeypatch.setattr(generation, "get_image_provider", FlakyProvider)
    body = await create(signed_in)
    result = await execute_all(signed_in, body["run"]["id"])
    assert result["run"]["status"] == "succeeded"
    assert (result["succeeded"], result["failed"]) == (2, 1)
    assert result["items"][1]["error"] == "模型暂时不可用"
    assert result["items"][2]["output"] is not None
    assert calls == 3


async def test_all_failed_pipeline_finishes_failed(signed_in, monkeypatch):
    class UnavailableProvider:
        async def generate(self, request, on_progress=None):
            raise ProviderError("模型不可用")

    monkeypatch.setattr(generation, "get_image_provider", UnavailableProvider)
    body = await create(signed_in, count=2)
    result = await execute_all(signed_in, body["run"]["id"])
    assert result["run"]["status"] == "failed"
    assert result["failed"] == 2
    assert all(item["error"] == "模型不可用" for item in result["items"])


async def test_cancel_preserves_finished_images_and_stops_queued_items(signed_in):
    body = await create(signed_in)
    pipeline_id = body["run"]["id"]
    items = (await detail(signed_in, pipeline_id))["items"]
    await execute_item(items[0])
    response = await signed_in.post(f"/api/pipelines/{pipeline_id}/cancel")
    assert response.status_code == 200
    for item in items:
        await execute_item(item)
    result = await detail(signed_in, pipeline_id)
    assert result["run"]["status"] == "canceled"
    assert (result["succeeded"], result["canceled"]) == (1, 2)
    assert result["items"][0]["output"] is not None


async def test_cancel_during_request_saves_inflight_output(signed_in, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()
    original = generation.get_image_provider()

    class SlowProvider:
        async def generate(self, request, on_progress=None):
            started.set()
            await release.wait()
            return await original.generate(request, on_progress)

    monkeypatch.setattr(generation, "get_image_provider", SlowProvider)
    body = await create(signed_in, count=2)
    pipeline_id = body["run"]["id"]
    item = (await detail(signed_in, pipeline_id))["items"][0]
    task = asyncio.create_task(execute_item(item))
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
        # Duplicate delivery while a paid request is in flight must not repeat it.
        await execute_item(item)
        response = await signed_in.post(f"/api/pipelines/{pipeline_id}/cancel")
        assert response.json()["running"] == 1
    finally:
        release.set()
        await task
    result = await detail(signed_in, pipeline_id)
    assert result["run"]["status"] == "canceled"
    assert (result["succeeded"], result["canceled"], result["running"]) == (1, 1, 0)
    assert result["items"][0]["output"] is not None


async def test_reference_only_input_uses_owned_image(signed_in):
    asset_id = await upload(signed_in)
    body = await create(signed_in, prompt="", count=1, reference_asset_ids=[asset_id])
    result = await execute_all(signed_in, body["run"]["id"])
    assert result["succeeded"] == 1
    assert result["input"]["prompt"].strip()
    assert result["references"][0]["id"] == asset_id


async def test_unknown_reference_is_rejected(signed_in):
    response = await signed_in.post(
        "/api/pipelines",
        json={
            "prompt": "马克杯",
            "reference_asset_ids": [str(uuid.uuid4())],
        },
    )
    assert response.status_code == 404


async def test_cross_user_pipeline_and_reference_are_hidden(client, credentials, other_credentials):
    await client.post("/api/auth/register", json=credentials)
    asset_id = await upload(client)
    body = await create(client)
    pipeline_id = body["run"]["id"]
    await client.post("/api/auth/logout")
    await client.post("/api/auth/register", json=other_credentials)
    assert (await client.get("/api/pipelines")).json() == []
    assert (await client.get(f"/api/pipelines/{pipeline_id}")).status_code == 404
    assert (await client.post(f"/api/pipelines/{pipeline_id}/cancel")).status_code == 404
    assert (await client.get(f"/api/pipelines/{pipeline_id}/export")).status_code == 404
    response = await client.post(
        "/api/pipelines",
        json={
            "prompt": "马克杯",
            "reference_asset_ids": [asset_id],
        },
    )
    assert response.status_code == 404


async def test_pipeline_requires_authentication(client):
    assert (await client.get("/api/pipelines")).status_code == 401
    assert (await client.post("/api/pipelines", json={"prompt": "马克杯"})).status_code == 401


async def test_pagination_preserves_slot_numbers(signed_in):
    body = await create(signed_in, count=51)
    page = await detail(signed_in, body["run"]["id"], offset=48, limit=48)
    assert page["total"] == 51
    assert [item["index"] for item in page["items"]] == [49, 50, 51]
    assert page["offset"] == 48


async def test_recovery_marks_stale_request_failed_without_retry(signed_in):
    from app.tasks.pipelines import recover_pipelines

    body = await create(signed_in, count=2)
    pipeline_id = body["run"]["id"]
    items = (await detail(signed_in, pipeline_id))["items"]
    async with SessionFactory() as session:
        child = await session.get(ToolRun, uuid.UUID(items[0]["run_id"]))
        child.status = RunStatus.RUNNING
        child.started_at = datetime.now(UTC) - timedelta(seconds=400)
        await session.commit()
    await recover_pipelines({})
    await execute_item(items[0])
    await execute_item(items[1])
    result = await detail(signed_in, pipeline_id)
    assert (result["failed"], result["succeeded"]) == (1, 1)
    assert result["items"][0]["output"] is None


async def test_export_empty_is_conflict_and_canceled_results_are_downloadable(signed_in):
    body = await create(signed_in)
    pipeline_id = body["run"]["id"]
    assert (await signed_in.get(f"/api/pipelines/{pipeline_id}/export")).status_code == 409
    items = (await detail(signed_in, pipeline_id))["items"]
    await execute_item(items[0])
    await execute_item(items[1])
    await signed_in.post(f"/api/pipelines/{pipeline_id}/cancel")
    packed = await signed_in.get(f"/api/pipelines/{pipeline_id}/export")
    assert packed.status_code == 200
    assert packed.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(packed.content)) as archive:
        assert len(archive.namelist()) == 2
        assert all(archive.read(name).startswith(b"\x89PNG") for name in archive.namelist())


@pytest.mark.parametrize("returned_count", [0, 2])
async def test_provider_wrong_count_fails_slot_instead_of_silent_success(
    signed_in,
    monkeypatch,
    returned_count,
):
    from tests.test_assets import make_image

    class WrongCountProvider:
        async def generate(self, request, on_progress=None):
            return [make_image() for _ in range(returned_count)]

    monkeypatch.setattr(generation, "get_image_provider", WrongCountProvider)
    body = await create(signed_in, count=1)
    result = await execute_all(signed_in, body["run"]["id"])
    assert result["run"]["status"] == "failed"
    assert result["failed"] == 1
    assert result["items"][0]["output"] is None


async def test_org_model_style_and_long_prompt_are_preserved(signed_in, credentials, monkeypatch):
    from sqlalchemy import delete, select

    from app.models import Organization, OrgSetting, User
    from app.models.style import Style

    async with SessionFactory() as session:
        org = Organization(name=f"流水线测试-{uuid.uuid4().hex[:8]}")
        session.add(org)
        await session.flush()
        org_id = org.id
        user = await session.scalar(select(User).where(User.username == credentials["username"]))
        user.org_id = org_id
        session.add(
            OrgSetting(
                org_id=org_id,
                image_models=["allowed"],
                default_image_model="allowed",
            )
        )
        style = Style(org_id=org_id, name="水彩", prompt="水彩风格")
        session.add(style)
        await session.commit()
        style_id = str(style.id)
    try:
        bad = await signed_in.post("/api/pipelines", json={"prompt": "杯子", "model": "other"})
        assert bad.status_code == 400
        original = generation.get_image_provider()
        seen = []

        class RecordingProvider:
            async def generate(self, request, on_progress=None):
                seen.append(request)
                return await original.generate(request, on_progress)

        monkeypatch.setattr(generation, "get_image_provider", RecordingProvider)
        prompt = "杯" * 1500
        body = await create(signed_in, count=1, prompt=prompt, model="allowed", style_id=style_id)
        result = await execute_all(signed_in, body["run"]["id"])
        assert result["succeeded"] == 1
        assert result["input"]["prompt"] == prompt
        assert seen[0].prompt == f"{prompt}，水彩风格"
        assert seen[0].model == "allowed"
    finally:
        async with SessionFactory() as session:
            await session.execute(delete(Organization).where(Organization.id == org_id))
            await session.commit()


async def test_real_arq_worker_executes_sequential_pipeline(signed_in, monkeypatch):
    import signal

    from arq.worker import Worker

    from app.queue import close_queue, queue
    from app.tasks import TASKS

    # ARQ 的无信号处理清理路径仍引用 POSIX SIGUSR1；Windows 用 SIGTERM 清理。
    if not hasattr(signal, "SIGUSR1"):
        monkeypatch.setattr(signal, "SIGUSR1", signal.SIGTERM, raising=False)
    body = await create(signed_in, count=2)
    worker = Worker(
        TASKS,
        redis_pool=await queue(),
        burst=True,
        max_jobs=1,
        poll_delay=0.01,
        handle_signals=False,
    )
    try:
        await worker.async_run()
    finally:
        await worker.close()
        await close_queue()
    result = await detail(signed_in, body["run"]["id"])
    assert result["run"]["status"] == "succeeded"
    assert result["succeeded"] == 2


async def test_recovery_requeues_when_previous_delivery_has_retained_arq_failure(signed_in):
    from arq.constants import default_queue_name, job_key_prefix, result_key_prefix

    from app.queue import queue
    from app.tasks.pipelines import recover_pipelines

    body = await create(signed_in, count=1)
    pipeline_id = body["run"]["id"]
    item_id = uuid.UUID((await detail(signed_in, pipeline_id))["items"][0]["run_id"])
    pool = await queue()
    old_job = next(job for job in await pool.queued_jobs() if job.args == (item_id,))
    # 模拟 ARQ 在进入 claim 前耗尽重试：业务项仍 queued，但旧 job 留有失败结果。
    await pool.delete(job_key_prefix + old_job.job_id)
    await pool.zrem(default_queue_name, old_job.job_id)
    await pool.set(result_key_prefix + old_job.job_id, b"retained-failure", ex=3600)
    try:
        await recover_pipelines({})
        ready = [job for job in await pool.queued_jobs() if job.args == (item_id,)]
        assert ready, "恢复投递不应被旧 ARQ 失败结果阻塞"
        assert ready[0].job_id != old_job.job_id
    finally:
        await pool.delete(result_key_prefix + old_job.job_id)
