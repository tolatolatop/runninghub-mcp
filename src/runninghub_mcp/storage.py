"""任务持久化管理.

基于 JSON 文件的任务记录存储，支持 CRUD 操作和文件锁。
"""

from __future__ import annotations

import fcntl
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import TaskRecord, TaskStatus

DEFAULT_STORE_PATH = os.path.join(os.path.expanduser("~"), ".runninghub", "tasks.json")


class TaskStore:
    """JSON 文件任务持久化管理器."""

    def __init__(self, store_path: str | None = None) -> None:
        self._path = Path(
            store_path
            or os.environ.get("RUNNINGHUB_TASK_STORE_PATH", DEFAULT_STORE_PATH)
        )
        self._ensure_file()

    def _ensure_file(self) -> None:
        """确保存储文件和父目录存在."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if not self._path.exists():
            self._path.write_text("[]", encoding="utf-8")

    def _read_all(self) -> list[dict[str, Any]]:
        """读取所有任务记录（原始字典列表）."""
        text = self._path.read_text(encoding="utf-8").strip()
        if not text:
            return []
        data: list[dict[str, Any]] = json.loads(text)
        return data

    def _write_all(self, records: list[dict[str, Any]]) -> None:
        """写入所有任务记录."""
        self._path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def save_task(self, record: TaskRecord) -> None:
        """写入或更新一条任务记录.

        如果 task_id 已存在则更新，否则新增。
        """
        with open(self._path, "r+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                text = f.read().strip()
                records: list[dict[str, Any]] = json.loads(text) if text else []

                # 查找是否已存在
                found = False
                for i, r in enumerate(records):
                    if r.get("task_id") == record.task_id:
                        records[i] = record.model_dump()
                        found = True
                        break
                if not found:
                    records.append(record.model_dump())

                f.seek(0)
                f.truncate()
                f.write(json.dumps(records, ensure_ascii=False, indent=2))
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

    def get_task(self, task_id: str) -> TaskRecord | None:
        """查询单个任务记录."""
        records = self._read_all()
        for r in records:
            if r.get("task_id") == task_id:
                return TaskRecord(**r)
        return None

    def list_tasks(
        self,
        status: str | None = None,
        limit: int = 50,
    ) -> list[TaskRecord]:
        """列表查询任务记录.

        Args:
            status: 按状态筛选（可选）
            limit: 返回最大条数，默认 50
        """
        records = self._read_all()

        if status:
            records = [r for r in records if r.get("status") == status]

        # 按 updated_at 倒序排列，最新的在前
        records.sort(key=lambda r: r.get("updated_at", ""), reverse=True)

        return [TaskRecord(**r) for r in records[:limit]]

    def update_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        result: list[dict[str, Any]] | None = None,
        error: str | None = None,
    ) -> TaskRecord | None:
        """更新任务状态.

        Args:
            task_id: 任务 ID
            status: 新状态
            result: 任务结果（可选）
            error: 错误信息（可选）

        Returns:
            更新后的 TaskRecord，如果任务不存在则返回 None
        """
        with open(self._path, "r+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                text = f.read().strip()
                records: list[dict[str, Any]] = json.loads(text) if text else []

                target: dict[str, Any] | None = None
                for r in records:
                    if r.get("task_id") == task_id:
                        r["status"] = status.value
                        r["updated_at"] = datetime.now(timezone.utc).isoformat()
                        if result is not None:
                            r["result"] = result
                        if error is not None:
                            r["error"] = error
                        target = r
                        break

                if target is None:
                    return None

                f.seek(0)
                f.truncate()
                f.write(json.dumps(records, ensure_ascii=False, indent=2))

                return TaskRecord(**target)
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
