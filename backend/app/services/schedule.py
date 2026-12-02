"""巡检排期领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class ScheduleService(BaseModuleService):
    MODULE = "schedule"
    ENTITY = "巡检排期"
    OPERATION_TERM = "确认排期"
    ACTION_HOLD = None
    LIST_FIELDS = ["计划日期", "巡检路线", "船员班组", "预计耗时", "适用开始", "适用结束", "原班船员", "归属船员", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["计划日期", "巡检路线", "船员班组"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认排期": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return None, missing
        # 登记编号是替班/器材/审计各环节的排期主键，缺省时自动生成。
        if not entry.get("登记编号"):
            entry["登记编号"] = f"SCHE-{entry['id']:04d}"
        if not entry.get("归属船员"):
            entry["归属船员"] = entry.get("原班船员")
        return entry, []
