"""巡检器材领用领域服务。

码头当班为排期发放下一轮巡检器材，领料权限由该排期关联的接班申请决定：
- 排期存在有效替班许可时，器材为接班人保留，原班不能再领走；
- 不存在有效替班许可时，原班可凭排期归属实际领料；
- 接班人正式代领必须出示该排期的有效许可；
- 一张排期只有一套器材，已实际发放后任何重复领料都被拒绝。
"""
from __future__ import annotations

from typing import Any

from app.services import domain
from app.services.base import BaseModuleService
from app.services.relief import EFFECTIVE_STATUSES
from app.store import store


class EquipmentService(BaseModuleService):
    MODULE = "equipment"
    ENTITY = "巡检器材"
    LIST_FIELDS = [
        "器材编号", "排期编号", "巡检路线", "器材名称", "领用人",
        "领用身份", "许可编号", "状态", "发放时间",
    ]
    REQUIRED_FIELDS = ["排期编号", "领用人"]
    STATUS_ORDER = ["已发放"]
    ACTION_RULES: dict[str, str] = {}
    FLOW_ONLY = True

    def issue(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        try:
            moment = domain.at_time(payload.get("发生时间"))
        except ValueError as exc:
            return None, str(exc)
        schedule_ref = payload.get("排期编号")
        person = str(payload.get("领用人") or "").strip()
        permit_id = str(payload.get("许可编号") or "").strip()
        item_name = str(payload.get("器材名称") or "巡检器材包").strip() or "巡检器材包"
        if not schedule_ref or not person:
            return None, "缺少必填字段：排期编号、领用人"

        with store.edit_many(["equipment", "relief", "schedule"]):
            schedule = domain.find_schedule(schedule_ref)
            if schedule is None:
                return None, f"巡检排期 {schedule_ref} 不存在或已归档"
            schedule_no = schedule["登记编号"]
            equipment_rows = store.rows("equipment")

            existing = next((r for r in equipment_rows if r["排期编号"] == schedule_no), None)
            if existing is not None:
                return None, (
                    f"排期 {schedule_no} 的器材已由 {existing['领用人']}"
                    f"（{existing['领用身份']}）实际领走，不能重复发放"
                )

            effective = next(
                (r for r in store.rows("relief")
                 if r["排期编号"] == schedule_no and r["状态"] in EFFECTIVE_STATUSES),
                None,
            )

            identity = ""
            if permit_id:
                # 接班人正式代领：必须出示该排期签发给本人的有效许可。
                if effective is None or effective["许可编号"] != permit_id:
                    return None, (
                        f"许可 {permit_id} 不是排期 {schedule_no} 的有效替班接单许可，"
                        "正式代领被拒绝"
                    )
                if effective["接班人"] != person:
                    return None, (
                        f"许可 {permit_id} 的接班人为 {effective['接班人']}，"
                        f"与领用人 {person} 不一致，代领被拒绝"
                    )
                identity = "接班代领"
            else:
                # 未出示许可：按原班领料处理。存在有效接班人时器材已为接班保留。
                if effective is not None:
                    return None, (
                        f"排期 {schedule_no} 已为接班人 {effective['接班人']}"
                        f"（许可 {effective['许可编号']}）保留器材，原班不能再领走"
                    )
                if schedule.get("归属船员") and person != schedule.get("归属船员"):
                    return None, (
                        f"排期当前归属 {schedule.get('归属船员')}，"
                        f"{person} 无该排期领料权限"
                    )
                identity = "原班领用"

            record_id = domain.next_id(equipment_rows)
            entry = {
                "id": record_id,
                "status": "已发放",
                "pending": False,
                "abnormal": False,
                "器材编号": f"EQ-{record_id:04d}",
                "排期编号": schedule_no,
                "巡检路线": schedule.get("巡检路线"),
                "器材名称": item_name,
                "领用人": person,
                "领用身份": identity,
                "许可编号": permit_id,
                "状态": "已发放",
                "发放时间": moment.strftime("%Y-%m-%d %H:%M"),
                "关联许可": effective["许可编号"] if effective else "",
            }
            equipment_rows.append(entry)
            return entry, (
                f"排期 {schedule_no} 器材已发放给 {person}（{identity}）"
            )

    def status_for(self, schedule_ref: Any) -> dict[str, Any]:
        """班组长查询：原班能否领走，或器材已为接班安排保留。"""
        schedule = domain.find_schedule(schedule_ref)
        if schedule is None:
            return {"ok": False, "message": f"巡检排期 {schedule_ref} 不存在或已归档"}
        schedule_no = schedule["登记编号"]
        issued = next(
            (r for r in store.rows("equipment") if r["排期编号"] == schedule_no),
            None,
        )
        effective = next(
            (r for r in store.rows("relief")
             if r["排期编号"] == schedule_no and r["状态"] in EFFECTIVE_STATUSES),
            None,
        )
        if issued is not None:
            verdict = "已实际发放"
            original_can_pick = False
        elif effective is not None:
            verdict = "器材已为接班安排保留"
            original_can_pick = False
        else:
            verdict = "暂无有效接班申请，原班可按排期归属领料"
            original_can_pick = True
        return {
            "ok": True,
            "排期编号": schedule_no,
            "巡检路线": schedule.get("巡检路线"),
            "当前归属": schedule.get("归属船员"),
            "原班船员": schedule.get("原班船员"),
            "器材状态": verdict,
            "原班能否领料": original_can_pick,
            "有效接班许可": effective["许可编号"] if effective else None,
            "接班人": effective["接班人"] if effective else None,
            "已发放记录": issued,
        }
