"""巡检路线领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class RouteService(BaseModuleService):
    MODULE = "route"
    ENTITY = "巡检路线"
    OPERATION_TERM = "确认路线"
    ACTION_HOLD = None
    LIST_FIELDS = ["路线名称", "包含航段", "巡检周期", "优先级", "路线等级", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["路线名称", "包含航段", "巡检周期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认路线": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
