"""RunningHub MCP 数据模型定义."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    """任务状态枚举."""

    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class NodeInfo(BaseModel):
    """RunningHub 工作流节点信息."""

    nodeId: str = Field(description="节点 ID")
    fieldName: str = Field(description="字段名称")
    fieldType: str = Field(description="字段类型，如 TEXT, IMAGE, AUDIO, VIDEO 等")
    fieldValue: str = Field(default="", description="字段值")


class TaskRecord(BaseModel):
    """持久化任务记录."""

    task_id: str = Field(description="RunningHub 返回的任务 ID")
    webapp_id: str = Field(description="AI 应用 webapp ID")
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="任务状态")
    node_info_list: list[dict[str, Any]] = Field(
        default_factory=list, description="提交时的节点参数快照"
    )
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="创建时间 (ISO 格式)",
    )
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(),
        description="最后更新时间 (ISO 格式)",
    )
    result: list[dict[str, Any]] | None = Field(
        default=None, description="任务完成时的输出数据"
    )
    error: str | None = Field(default=None, description="任务失败时的错误信息")
