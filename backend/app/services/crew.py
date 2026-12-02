"""船员档案领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class CrewService(BaseModuleService):
    MODULE = "crew"
    ENTITY = "船员"
    OPERATION_TERM = "确认船员"
    ACTION_HOLD = None
    LIST_FIELDS = ["船员姓名", "技术等级", "证书等级", "证书编号", "证书到期", "所属班组", "登记编号", "负责人", "附注"]
    REQUIRED_FIELDS = ["船员姓名", "技术等级", "证书编号"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"确认船员": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
