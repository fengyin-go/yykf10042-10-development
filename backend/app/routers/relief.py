"""临时代接 / 替班接单专用路由。

通用资源路由只承载列表/登记/状态动作，替班的核验与跨模块流转走这里；
路由层不做业务判断，全部逻辑落在 services 里，统一回 {ok, message, entry}。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import service_for
from app.services.equipment import EquipmentService
from app.services.relief import ReliefService

router = APIRouter(prefix="/api/relief", tags=["替班接单"])


class ReliefPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


def _relief_service() -> ReliefService:
    return service_for("relief")  # type: ignore[return-value]


def _equipment_service() -> EquipmentService:
    return service_for("equipment")  # type: ignore[return-value]


@router.post("/applications", response_model=ActionResult)
def submit_application(payload: ReliefPayload) -> ActionResult:
    """班组长针对指定排期办理替班/原班续办，提交即核验并核发许可。"""
    entry, message = _relief_service().submit(payload.values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/checkin", response_model=ActionResult)
def checkin(payload: ReliefPayload) -> ActionResult:
    """巡检排期按替班接单许可受理接班人签到，结果回写交班待办。"""
    entry, message = _relief_service().checkin(payload.values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/equipment", response_model=ActionResult)
def issue_equipment(payload: ReliefPayload) -> ActionResult:
    """码头当班发放巡检器材：原班领料、接班保留或正式代领统一在此核验。"""
    entry, message = _equipment_service().issue(payload.values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/equipment/status")
def equipment_status(排期编号: str) -> dict[str, Any]:
    """查清原班能否领走器材，或器材已为接班安排保留。"""
    return _equipment_service().status_for(排期编号)


@router.get("/audit")
def audit(排期编号: str) -> dict[str, Any]:
    """按排期查出当时核验的证书、有效接班人及实际用掉的器材。"""
    return _relief_service().audit(排期编号)
