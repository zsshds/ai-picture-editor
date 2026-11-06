import httpx
from fastapi import APIRouter, HTTPException, status

from app.config import get_settings as get_app_settings
from app.db import SessionDep
from app.deps import AdminUser, CurrentUser
from app.models import Organization
from app.schemas.settings import (
    OrgModelsOut,
    OrgSettingsIn,
    OrgSettingsOut,
    RemoteModelsIn,
    RemoteModelsOut,
)
from app.services import org_settings

router = APIRouter(prefix="/settings", tags=["settings"])


async def _org_of(session, admin) -> Organization:
    if admin.org_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "尚未加入任何组织")
    org = await session.get(Organization, admin.org_id)
    if org is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "组织不存在")
    return org


@router.get("")
async def get_settings(admin: AdminUser, session: SessionDep) -> OrgSettingsOut:
    """组织模型设置，含明文 API Key，仅管理员可读。"""
    row = await org_settings.get_or_create(session, await _org_of(session, admin))
    return _out(row)


@router.put("")
async def update_settings(
    payload: OrgSettingsIn, admin: AdminUser, session: SessionDep
) -> OrgSettingsOut:
    row = await org_settings.get_or_create(session, await _org_of(session, admin))
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    await session.commit()
    await session.refresh(row)
    return _out(row)


def _out(row) -> OrgSettingsOut:
    return OrgSettingsOut(
        org_id=str(row.org_id),
        image_provider=row.image_provider,
        image_api_base_url=row.image_api_base_url,
        image_api_key=row.image_api_key,
        image_models=org_settings.image_models_of(row),
        default_image_model=row.default_image_model,
        planner_model=row.planner_model,
    )


# 不同服务的模型列表路径：DashScope 兼容模式 / OpenAI 风格 / base_url 已含 /v1 的场景
_CANDIDATE_PATHS = ("/compatible-mode/v1/models", "/v1/models", "/models")
_TIMEOUT = httpx.Timeout(10.0)


def _parse_models(body: object) -> list[str]:
    """兼容 OpenAI 格式 {"data": [{"id"}]}，以及直接返回字符串数组的服务。"""
    if isinstance(body, dict):
        items = body.get("data", body.get("models", []))
    elif isinstance(body, list):
        items = body
    else:
        return []
    ids: list[str] = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, str):
            name = item
        elif isinstance(item, dict):
            name = str(item.get("id") or item.get("name") or item.get("model") or "")
        else:
            continue
        if name and name not in ids:
            ids.append(name)
    return ids


def _make_client(base_url: str, api_key: str) -> httpx.AsyncClient:
    """独立成工厂便于测试注入假传输层。"""
    return httpx.AsyncClient(
        base_url=base_url,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=_TIMEOUT,
    )


async def _fetch_remote_models(base_url: str, api_key: str) -> tuple[list[str] | None, str]:
    """依次尝试候选路径，成功返回 (模型列表, "")，全部失败返回 (None, 错误信息)。"""
    last_error = "模型服务无响应"
    async with _make_client(base_url, api_key) as client:
        for path in _CANDIDATE_PATHS:
            try:
                response = await client.get(path)
            except httpx.HTTPError:
                last_error = f"无法连接模型服务（{base_url}）"
                continue
            if response.status_code == httpx.codes.OK:
                try:
                    models = _parse_models(response.json())
                except ValueError:
                    last_error = "模型服务返回非 JSON 响应"
                    continue
                if models:
                    return sorted(models), ""
                last_error = "模型服务未返回任何模型"
                continue
            if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
                return None, "鉴权失败，请检查 API Key"
            last_error = f"模型服务返回 HTTP {response.status_code}"
    return None, last_error


@router.post("/remote-models")
async def remote_models(
    payload: RemoteModelsIn, admin: AdminUser, session: SessionDep
) -> RemoteModelsOut:
    """用组织的 Base URL + API Key 拉取远端可用模型列表，供管理员勾选。"""
    org = await _org_of(session, admin)
    row = await org_settings.get_or_create(session, org)
    settings = get_app_settings()
    base_url = (
        payload.base_url or row.image_api_base_url or settings.dashscope_base_url
    ).rstrip("/")
    api_key = payload.api_key or row.image_api_key or settings.dashscope_api_key
    if not api_key:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "请先填写 API Key")

    models, error = await _fetch_remote_models(base_url, api_key)
    if models is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, error)
    return RemoteModelsOut(models=models)


@router.get("/models")
async def get_models(user: CurrentUser, session: SessionDep) -> OrgModelsOut:
    """创作页可选的生图模型，成员可见，不含密钥。"""
    if user.org_id is None:
        return OrgModelsOut()
    org = await session.get(Organization, user.org_id)
    if org is None:
        return OrgModelsOut()
    row = await org_settings.get_or_create(session, org)
    return OrgModelsOut(
        models=org_settings.image_models_of(row),
        default_model=row.default_image_model,
        planner_model=row.planner_model,
    )
