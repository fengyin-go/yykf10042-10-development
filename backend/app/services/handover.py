"""船员交班待办领域服务：只读列表/筛选，待办由替班许可核发与签到自动回写。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class HandoverService(BaseModuleService):
    MODULE = "handover"
    ENTITY = "交班待办"
    LIST_FIELDS = [
        "待办编号", "排期编号", "巡检路线", "原班船员", "接班人",
        "许可编号", "申请编号", "状态", "创建时间", "签到时间", "签到结果",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["待交班", "已完成"]
    ACTION_RULES: dict[str, str] = {}
    FLOW_ONLY = True
