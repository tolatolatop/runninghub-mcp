"""RunningHub HTTP API 客户端封装.

将原始 HTTP 调用封装为独立的 async 函数，使用 httpx 实现异步请求。
"""

from __future__ import annotations

import os
from typing import Any

import httpx

DEFAULT_API_HOST = "www.runninghub.cn"

# 请求超时配置（秒）
DEFAULT_TIMEOUT = 60.0
UPLOAD_TIMEOUT = 120.0


def _get_base_url(api_host: str | None = None) -> str:
    """构建 API 基础 URL."""
    host = api_host or os.environ.get("RUNNINGHUB_API_HOST", DEFAULT_API_HOST)
    return f"https://{host}"


def _get_api_key(api_key: str | None = None) -> str:
    """获取 API Key，优先使用传入值，其次读取环境变量."""
    key = api_key or os.environ.get("RUNNINGHUB_API_KEY", "")
    if not key:
        raise ValueError(
            "未提供 API Key。请设置环境变量 RUNNINGHUB_API_KEY 或在参数中传入。"
        )
    return key


async def get_node_info(
    webapp_id: str,
    api_key: str | None = None,
    api_host: str | None = None,
) -> list[dict[str, Any]]:
    """获取 AI 应用的可配置节点列表.

    对应 GET /api/webapp/apiCallDemo

    Args:
        webapp_id: AI 应用的 webapp ID
        api_key: 用户 API 密钥（可选，默认读取环境变量）
        api_host: API 主机地址（可选，默认读取环境变量）

    Returns:
        节点信息列表 nodeInfoList
    """
    key = _get_api_key(api_key)
    base_url = _get_base_url(api_host)

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        resp = await client.get(
            f"{base_url}/api/webapp/apiCallDemo",
            params={"apiKey": key, "webappId": webapp_id},
        )
        resp.raise_for_status()
        data = resp.json()

    if data.get("code") != 0:
        raise RuntimeError(f"获取节点信息失败: {data.get('msg', '未知错误')}")

    node_info_list: list[dict[str, Any]] = data.get("data", {}).get("nodeInfoList", [])
    return node_info_list


async def upload_file(
    file_path: str,
    api_key: str | None = None,
    api_host: str | None = None,
) -> dict[str, Any]:
    """上传文件到 RunningHub 平台.

    对应 POST /task/openapi/upload (multipart form)

    Args:
        file_path: 本地文件路径
        api_key: 用户 API 密钥（可选）
        api_host: API 主机地址（可选）

    Returns:
        上传结果字典，成功时 data.fileName 为上传后的文件名
    """
    key = _get_api_key(api_key)
    base_url = _get_base_url(api_host)

    async with httpx.AsyncClient(timeout=UPLOAD_TIMEOUT) as client:
        with open(file_path, "rb") as f:
            resp = await client.post(
                f"{base_url}/task/openapi/upload",
                data={"apiKey": key, "fileType": "input"},
                files={"file": f},
            )
        resp.raise_for_status()
        result: dict[str, Any] = resp.json()

    if result.get("msg") != "success":
        raise RuntimeError(f"文件上传失败: {result}")

    return result


async def submit_task(
    webapp_id: str,
    node_info_list: list[dict[str, Any]],
    api_key: str | None = None,
    api_host: str | None = None,
) -> dict[str, Any]:
    """提交 AI 应用任务.

    对应 POST /task/openapi/ai-app/run

    Args:
        webapp_id: AI 应用的 webapp ID
        node_info_list: 节点参数列表
        api_key: 用户 API 密钥（可选）
        api_host: API 主机地址（可选）

    Returns:
        提交结果字典，成功时包含 data.taskId
    """
    key = _get_api_key(api_key)
    base_url = _get_base_url(api_host)

    payload = {
        "webappId": webapp_id,
        "apiKey": key,
        "nodeInfoList": node_info_list,
    }

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        resp = await client.post(
            f"{base_url}/task/openapi/ai-app/run",
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        resp.raise_for_status()
        result: dict[str, Any] = resp.json()

    if result.get("code") != 0:
        raise RuntimeError(f"提交任务失败: {result.get('msg', '未知错误')}")

    return result


async def query_task_outputs(
    task_id: str,
    api_key: str | None = None,
    api_host: str | None = None,
) -> dict[str, Any]:
    """查询任务执行状态和输出结果.

    对应 POST /task/openapi/outputs

    状态码说明:
        - code=0, data 存在: 任务完成
        - code=804: 运行中
        - code=813: 排队中
        - code=805: 任务失败

    Args:
        task_id: 任务 ID
        api_key: 用户 API 密钥（可选）
        api_host: API 主机地址（可选）

    Returns:
        查询结果字典，包含 code, msg, data 字段
    """
    key = _get_api_key(api_key)
    base_url = _get_base_url(api_host)

    payload = {
        "apiKey": key,
        "taskId": task_id,
    }

    async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT) as client:
        resp = await client.post(
            f"{base_url}/task/openapi/outputs",
            json=payload,
            headers={"Content-Type": "application/json"},
        )
        resp.raise_for_status()
        result: dict[str, Any] = resp.json()

    return result
