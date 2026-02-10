"""RunningHub MCP Server.

FastMCP-based MCP server for RunningHub AI application platform.
"""

from __future__ import annotations

import asyncio
import json
from typing import Annotated, Any

from fastmcp import FastMCP
from pydantic import Field

from . import api
from .models import TaskRecord, TaskStatus
from .storage import TaskStore

mcp = FastMCP(
    name="RunningHub MCP Server",
    instructions=(
        "RunningHub AI application platform MCP service. "
        "Provides tools for node info retrieval, file upload, "
        "task submission, result querying, and local task persistence."
    ),
)

_task_store: TaskStore | None = None


def _get_store() -> TaskStore:
    global _task_store
    if _task_store is None:
        _task_store = TaskStore()
    return _task_store


# ---- Atomic tools ----


@mcp.tool(
    description=(
        "Get the configurable node list of an AI application. "
        "Returns all modifiable node info (nodeId, fieldName, fieldType, fieldValue)."
    ),
    tags={"api", "node"},
)
async def get_node_info(
    webapp_id: Annotated[str, "The webapp ID of the AI application"],
) -> list[dict[str, Any]]:
    return await api.get_node_info(webapp_id=webapp_id)


@mcp.tool(
    description=(
        "Upload a local file to RunningHub platform. "
        "Supports IMAGE, AUDIO, VIDEO types. "
        "Returns the uploaded fileName for use in node fieldValue."
    ),
    tags={"api", "file"},
)
async def upload_file(
    file_path: Annotated[str, "Absolute path of the local file"],
) -> dict[str, Any]:
    result = await api.upload_file(file_path=file_path)
    return {
        "fileName": result.get("data", {}).get("fileName", ""),
        "raw": result,
    }


@mcp.tool(
    description=(
        "Submit an AI application task. "
        "Requires webapp_id and node_info_list. "
        "Returns taskId for subsequent status queries. "
        "The task is automatically saved to local persistent storage."
    ),
    tags={"api", "task"},
)
async def submit_task(
    webapp_id: Annotated[str, "The webapp ID of the AI application"],
    node_info_list: Annotated[
        list[dict[str, Any]],
        "Node parameter list, each containing nodeId, fieldName, fieldType, fieldValue",
    ],
) -> dict[str, Any]:
    result = await api.submit_task(
        webapp_id=webapp_id,
        node_info_list=node_info_list,
    )

    task_id = result.get("data", {}).get("taskId", "")

    prompt_tips_str = result.get("data", {}).get("promptTips")
    node_errors: dict[str, str] = {}
    if prompt_tips_str:
        try:
            prompt_tips = json.loads(prompt_tips_str)
            node_errors = prompt_tips.get("node_errors", {})
        except (json.JSONDecodeError, TypeError):
            pass

    if task_id:
        store = _get_store()
        record = TaskRecord(
            task_id=task_id,
            webapp_id=webapp_id,
            status=TaskStatus.PENDING,
            node_info_list=node_info_list,
        )
        store.save_task(record)

    return {
        "taskId": task_id,
        "nodeErrors": node_errors,
        "raw": result,
    }


@mcp.tool(
    description=(
        "Query the execution status and output of a task. "
        "Status codes: 0=completed, 804=running, 813=queued, 805=failed. "
        "Returns output file URLs when completed."
    ),
    tags={"api", "task"},
)
async def query_task_outputs(
    task_id: Annotated[str, "Task ID returned by submit_task"],
) -> dict[str, Any]:
    result = await api.query_task_outputs(task_id=task_id)

    code = result.get("code")
    data = result.get("data")

    store = _get_store()
    if code == 0 and data:
        store.update_task_status(task_id, TaskStatus.COMPLETED, result=data)
    elif code == 805:
        error_msg = _extract_error(data)
        store.update_task_status(
            task_id, TaskStatus.FAILED, error=error_msg or "Task failed"
        )
    elif code == 804:
        store.update_task_status(task_id, TaskStatus.RUNNING)
    elif code == 813:
        store.update_task_status(task_id, TaskStatus.QUEUED)

    status_map = {0: "completed", 804: "running", 813: "queued", 805: "failed"}
    return {
        "status": status_map.get(code, "unknown"),
        "code": code,
        "data": data,
        "msg": result.get("msg", ""),
    }


# ---- Workflow tool ----

_POLL_INTERVAL = 5
_POLL_TIMEOUT = 600


@mcp.tool(
    description=(
        "Submit an AI application task and wait for completion (auto-polling). "
        "Combines submit_task + query_task_outputs into a full workflow. "
        "Default max wait is 10 minutes with 5-second polling interval. "
        "Task status is automatically synced to persistent storage."
    ),
    tags={"workflow", "task"},
)
async def run_task_and_wait(
    webapp_id: Annotated[str, "The webapp ID of the AI application"],
    node_info_list: Annotated[
        list[dict[str, Any]],
        "Node parameter list, each containing nodeId, fieldName, fieldType, fieldValue",
    ],
    timeout: Annotated[
        int, Field(description="Max wait time in seconds", ge=10, le=1800)
    ] = _POLL_TIMEOUT,
    poll_interval: Annotated[
        int, Field(description="Polling interval in seconds", ge=2, le=60)
    ] = _POLL_INTERVAL,
) -> dict[str, Any]:
    submit_result = await api.submit_task(
        webapp_id=webapp_id,
        node_info_list=node_info_list,
    )

    task_id = submit_result.get("data", {}).get("taskId", "")
    if not task_id:
        return {
            "status": "error",
            "message": "Failed to submit task, no taskId returned",
            "raw": submit_result,
        }

    store = _get_store()
    record = TaskRecord(
        task_id=task_id,
        webapp_id=webapp_id,
        status=TaskStatus.RUNNING,
        node_info_list=node_info_list,
    )
    store.save_task(record)

    elapsed = 0.0
    while elapsed < timeout:
        await asyncio.sleep(poll_interval)
        elapsed += poll_interval

        outputs = await api.query_task_outputs(task_id=task_id)
        code = outputs.get("code")
        data = outputs.get("data")

        if code == 0 and data:
            store.update_task_status(task_id, TaskStatus.COMPLETED, result=data)
            return {"status": "completed", "taskId": task_id, "data": data}

        if code == 805:
            error_msg = _extract_error(data)
            store.update_task_status(
                task_id, TaskStatus.FAILED, error=error_msg or "Task failed"
            )
            return {
                "status": "failed",
                "taskId": task_id,
                "error": error_msg or "Task failed",
                "raw": outputs,
            }

        if code == 804:
            store.update_task_status(task_id, TaskStatus.RUNNING)
        elif code == 813:
            store.update_task_status(task_id, TaskStatus.QUEUED)

    store.update_task_status(
        task_id,
        TaskStatus.RUNNING,
        error="Polling timeout ({}s)".format(timeout),
    )
    return {
        "status": "timeout",
        "taskId": task_id,
        "message": (
            "Timed out after {} seconds. "
            "Task may still be running. "
            "Use query_task_outputs to check."
        ).format(timeout),
    }


# ---- Persistence management tools ----


@mcp.tool(
    description=(
        "List tasks from local persistent storage. "
        "Supports filtering by status (pending/queued/running/completed/failed). "
        "Results are sorted by last update time in descending order."
    ),
    tags={"storage", "task"},
)
async def list_tasks(
    status: Annotated[
        str | None,
        "Filter by status: pending, queued, running, completed, failed (optional)",
    ] = None,
    limit: Annotated[
        int, Field(description="Max number of results", ge=1, le=200)
    ] = 50,
) -> list[dict[str, Any]]:
    store = _get_store()
    records = store.list_tasks(status=status, limit=limit)
    return [r.model_dump() for r in records]


@mcp.tool(
    description="Get detailed information of a specific task from local persistent storage.",
    tags={"storage", "task"},
)
async def get_task_detail(
    task_id: Annotated[str, "Task ID"],
) -> dict[str, Any]:
    store = _get_store()
    record = store.get_task(task_id)
    if record is None:
        return {"error": "Task {} not found".format(task_id)}
    return record.model_dump()


@mcp.tool(
    description=(
        "Sync task status from RunningHub API to local persistent storage. "
        "Useful for refreshing status of previously timed-out tasks."
    ),
    tags={"storage", "task", "api"},
)
async def sync_task_status(
    task_id: Annotated[str, "Task ID to sync"],
) -> dict[str, Any]:
    store = _get_store()
    existing = store.get_task(task_id)
    if existing is None:
        return {"error": "Task {} not found in local storage".format(task_id)}

    outputs = await api.query_task_outputs(task_id=task_id)
    code = outputs.get("code")
    data = outputs.get("data")

    updated: TaskRecord | None = None

    if code == 0 and data:
        updated = store.update_task_status(task_id, TaskStatus.COMPLETED, result=data)
    elif code == 805:
        error_msg = _extract_error(data)
        updated = store.update_task_status(task_id, TaskStatus.FAILED, error=error_msg)
    elif code == 804:
        updated = store.update_task_status(task_id, TaskStatus.RUNNING)
    elif code == 813:
        updated = store.update_task_status(task_id, TaskStatus.QUEUED)
    else:
        return {
            "message": "Unknown status code, local record not updated",
            "code": code,
            "raw": outputs,
        }

    return {
        "message": "Sync successful",
        "task": updated.model_dump() if updated else None,
    }


# ---- Helpers ----


def _extract_error(data: Any) -> str:
    """Extract error message from task failure data."""
    if data and isinstance(data, dict):
        failed_reason = data.get("failedReason")
        if failed_reason and isinstance(failed_reason, dict):
            return "Node {} failed: {}".format(
                failed_reason.get("node_name", "?"),
                failed_reason.get("exception_message", "unknown error"),
            )
    return "Task failed"


# ---- Entry point ----


def main() -> None:
    """MCP server entry point."""
    mcp.run()


if __name__ == "__main__":
    main()
