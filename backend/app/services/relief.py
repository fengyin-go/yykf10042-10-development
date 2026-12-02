"""替班接单领域服务。

班组长针对指定巡检排期办理替班（含原班续办）申请，服务在一个跨模块写事务内：
1. 对照「受理当时」的船员证书核验路线等级与证书时效，快照留存当时核验的证书；
2. 保证一张排期同时只有一个有效接班人（许可未被替代/未作废前，他人申请冲突驳回）；
3. 核发仅绑定该排期、含路线等级/适用时段/接班人的替班接单许可；
4. 签到时按许可受理，并把结果回写到船员交班待办。

证书变更只改船员档案当前值，已办结排期的归属、证书快照与验收记录只读。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services import domain
from app.services.base import BaseModuleService
from app.store import store

# 许可仍占据「本次交接资格」的状态：已发许可（待签到）、已签到。
EFFECTIVE_STATUSES = ("已发许可", "已签到")


class ReliefService(BaseModuleService):
    MODULE = "relief"
    ENTITY = "替班申请"
    LIST_FIELDS = [
        "申请编号", "排期编号", "巡检路线", "申请人", "申请类型",
        "许可编号", "状态", "提交时间", "适用开始", "适用结束",
        "接班人", "核验证书编号", "核验等级", "驳回原因",
    ]
    REQUIRED_FIELDS = ["排期编号", "申请人"]
    STATUS_ORDER = ["已发许可", "已签到", "已驳回"]
    ACTION_RULES: dict[str, str] = {}
    FLOW_ONLY = True

    # ------------------------------------------------------------------ 申请
    def submit(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        try:
            moment = domain.at_time(payload.get("发生时间"))
        except ValueError as exc:
            return None, str(exc)
        schedule_ref = payload.get("排期编号")
        applicant = str(payload.get("申请人") or "").strip()
        cert_no = payload.get("证书编号")
        apply_type = str(payload.get("申请类型") or "临时代接").strip() or "临时代接"
        if not schedule_ref or not applicant:
            return None, "缺少必填字段：排期编号、申请人"

        modules = ["relief", "schedule", "route", "crew", "handover"]
        with store.edit_many(modules):
            schedule = domain.find_schedule(schedule_ref)
            if schedule is None:
                return None, f"巡检排期 {schedule_ref} 不存在或已归档"
            if schedule.get("交接锁定"):
                return None, "该排期已办结交接，归属与验收记录只读，不能再办理替班"

            route = domain.find_route(schedule.get("巡检路线"))
            if route is None:
                return None, f"巡检路线 {schedule.get('巡检路线')} 未登记，无法核验路线等级"
            route_level = domain.level_of(route, "路线等级")
            if route_level is None:
                return None, "巡检路线缺少路线等级，无法核验"

            relief_rows = store.rows("relief")
            schedule_no = schedule["登记编号"]
            application_id = self._new_application_no(relief_rows, schedule_no)

            crew_rows = domain.find_crew(applicant)
            if not crew_rows:
                return None, f"船员档案中找不到申请人 {applicant}"
            cert = domain.choose_cert(crew_rows, moment, cert_no)
            snapshot_cert = cert or min(
                crew_rows, key=lambda r: domain.level_of(r, "证书等级") or 99)

            # 先核验本人证书资格，再判断接班人冲突，驳回原因取最具体的一项。
            reason = ""
            if cert is None:
                reason = (f"{applicant} 在 {moment:%Y-%m-%d %H:%M} 没有有效证书"
                          "（证书已到期或未登记），本次申请驳回")
            elif not domain.cert_valid_at(cert, moment):
                reason = (f"证书 {cert.get('证书编号')} 已于 {cert.get('证书到期')} 到期，"
                          f"{moment:%Y-%m-%d %H:%M} 办理时证书无效，本次申请驳回")
            elif not domain.crew_meets_route(cert, route):
                reason = (f"证书等级（{cert.get('技术等级')}）低于路线 "
                          f"{route['路线名称']} 要求的等级（{route_level} 级），本次申请驳回")
            if not reason:
                # 同一排期只允许一个有效接班人：先通过核验者锁定资格。
                conflict = next(
                    (r for r in relief_rows
                     if r["排期编号"] == schedule_no and r["状态"] in EFFECTIVE_STATUSES),
                    None,
                )
                if conflict is not None:
                    reason = (
                        f"排期 {schedule_no} 已存在有效接班人{conflict['接班人']}"
                        f"（许可 {conflict['许可编号']}），"
                        "一次交接仅允许一位有效接班人，本次申请冲突驳回"
                    )
            if reason:
                # 驳回申请同样留痕：快照当时依据的证书，便于事后对照核验。
                rejected = self._record(
                    application_id, schedule, route_level, applicant, apply_type,
                    moment, snapshot_cert, granted=False, reason=reason)
                rejected["id"] = domain.next_id(relief_rows)
                relief_rows.append(rejected)
                return None, reason

            permit_id = self._new_permit_no(relief_rows)
            entry = self._record(
                application_id, schedule, route_level, applicant, apply_type,
                moment, cert, granted=True, reason="", permit_id=permit_id)
            entry["id"] = domain.next_id(relief_rows)
            relief_rows.append(entry)

            # 许可核发即生成一条交班待办，等待接班人签到回写。
            handover_rows = store.rows("handover")
            handover_rows.append({
                "id": domain.next_id(handover_rows),
                "status": "待交班",
                "pending": True,
                "abnormal": False,
                "待办编号": f"HD-{len(handover_rows) + 1:03d}",
                "排期编号": schedule_no,
                "巡检路线": schedule["巡检路线"],
                "原班船员": schedule.get("原班船员"),
                "接班人": applicant,
                "许可编号": permit_id,
                "申请编号": application_id,
                "状态": "待交班",
                "创建时间": moment.strftime("%Y-%m-%d %H:%M"),
                "签到时间": "",
                "签到结果": "",
            })
            return entry, f"替班接单许可 {permit_id} 已核发，接班人 {applicant}"

    # ------------------------------------------------------------------ 签到
    def checkin(self, payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        try:
            moment = domain.at_time(payload.get("发生时间"))
        except ValueError as exc:
            return None, str(exc)
        permit_id = str(payload.get("许可编号") or "").strip()
        if not permit_id:
            return None, "缺少必填字段：许可编号"

        modules = ["relief", "schedule", "handover"]
        with store.edit_many(modules):
            relief_rows = store.rows("relief")
            entry = next((r for r in relief_rows if r["许可编号"] == permit_id), None)
            if entry is None:
                return None, f"替班接单许可 {permit_id} 不存在"
            if entry["状态"] == "已驳回":
                return None, f"许可 {permit_id} 对应申请已驳回，不能签到"
            if entry["状态"] == "已签到":
                return None, f"许可 {permit_id} 已完成签到，一次交接仅允许一次签到"

            schedule = domain.find_schedule(entry["排期编号"])
            if schedule is None:
                return None, f"排期 {entry['排期编号']} 不存在或已归档"
            if schedule.get("交接锁定"):
                return None, "该排期已办结交接，记录只读，不能重复签到"
            # 许可仅可用于指定排期且须在适用时段内办理。
            if not self._inside_window(entry, moment):
                return None, (
                    f"当前时刻 {moment:%Y-%m-%d %H:%M} 不在许可适用时段"
                    f"（{entry['适用开始']} ~ {entry['适用结束']}）内，签到驳回"
                )

            entry["状态"] = "已签到"
            entry["status"] = "已签到"
            entry["pending"] = False
            entry["签到时间"] = moment.strftime("%Y-%m-%d %H:%M")

            handover_rows = store.rows("handover")
            todo = next((r for r in handover_rows if r["许可编号"] == permit_id), None)
            result_text = (
                f"{entry['接班人']} 持许可 {permit_id} 于 "
                f"{moment:%Y-%m-%d %H:%M} 完成 {entry['巡检路线']} 签到"
            )
            if todo is not None:
                todo["状态"] = "已完成"
                todo["status"] = "已完成"
                todo["pending"] = False
                todo["签到时间"] = entry["签到时间"]
                todo["签到结果"] = result_text
            else:
                handover_rows.append({
                    "id": domain.next_id(handover_rows),
                    "status": "已完成",
                    "pending": False,
                    "abnormal": False,
                    "待办编号": f"HD-{len(handover_rows) + 1:03d}",
                    "排期编号": entry["排期编号"],
                    "巡检路线": entry["巡检路线"],
                    "原班船员": entry["原班船员"],
                    "接班人": entry["接班人"],
                    "许可编号": permit_id,
                    "申请编号": entry["申请编号"],
                    "状态": "已完成",
                    "创建时间": entry["提交时间"],
                    "签到时间": entry["签到时间"],
                    "签到结果": result_text,
                })

            # 排期归属正式移交给接班人，办结后只读。
            schedule["归属船员"] = entry["接班人"]
            schedule["交接锁定"] = True
            schedule["交接许可"] = permit_id
            schedule["交接时间"] = entry["签到时间"]
            return entry, f"签到成功，排期 {entry['排期编号']} 归属已移交 {entry['接班人']}"

    # ------------------------------------------------------------- 审计查询
    def audit(self, schedule_ref: Any) -> dict[str, Any]:
        """按排期返回当时核验的证书、有效接班人及实际领用的器材等全链路证据。"""
        schedule = domain.find_schedule(schedule_ref)
        if schedule is None:
            return {"ok": False, "message": f"巡检排期 {schedule_ref} 不存在或已归档"}
        schedule_no = schedule["登记编号"]
        relief_rows = [r for r in store.rows("relief") if r["排期编号"] == schedule_no]
        effective = next((r for r in relief_rows if r["状态"] in EFFECTIVE_STATUSES), None)
        handover_rows = [r for r in store.rows("handover") if r["排期编号"] == schedule_no]
        equipment_rows = [r for r in store.rows("equipment") if r["排期编号"] == schedule_no]
        return {
            "ok": True,
            "排期": schedule,
            "有效接班人": effective["接班人"] if effective else None,
            "有效许可": effective["许可编号"] if effective else None,
            "替班申请": relief_rows,
            "交班待办": handover_rows,
            "器材领用": equipment_rows,
            "已办结": bool(schedule.get("交接锁定")),
        }

    # --------------------------------------------------------------- 工具
    @staticmethod
    def _inside_window(entry: dict[str, Any], moment: datetime) -> bool:
        start = domain.parse_time(entry.get("适用开始"))
        end = domain.parse_time(entry.get("适用结束"))
        if start is None or end is None:
            return True
        return start <= moment <= end

    @staticmethod
    def _new_application_no(relief_rows: list[dict[str, Any]], schedule_no: str) -> str:
        """按排期顺序生成申请编号，被驳回的申请也占用一个号，保证可追溯。"""
        seq = sum(1 for r in relief_rows if r["排期编号"] == schedule_no) + 1
        return f"RLF-{schedule_no.split('-')[-1]}-{seq:02d}"

    @staticmethod
    def _new_permit_no(relief_rows: list[dict[str, Any]]) -> str:
        """许可编号只对实际核发的许可连续编号，不受驳回记录影响。"""
        issued = sum(1 for r in relief_rows if r.get("许可编号"))
        return f"PRMT-{issued + 1:04d}"

    @staticmethod
    def _record(application_id: str, schedule: dict[str, Any], route_level: int,
                applicant: str, apply_type: str, moment: datetime,
                cert: dict[str, Any], *, granted: bool, reason: str,
                permit_id: str = "") -> dict[str, Any]:
        status = "已发许可" if granted else "已驳回"
        return {
            "申请编号": application_id,
            "pending": granted,
            "abnormal": not granted,
            "申请编号": application_id,
            "排期编号": schedule["登记编号"],
            "巡检路线": schedule["巡检路线"],
            "申请人": applicant,
            "申请类型": apply_type,
            "接班人": applicant if granted else "",
            "许可编号": permit_id,
            "状态": status,
            "提交时间": moment.strftime("%Y-%m-%d %H:%M"),
            "适用开始": schedule.get("适用开始"),
            "适用结束": schedule.get("适用结束"),
            "路线等级": route_level,
            "核验证书编号": cert.get("证书编号"),
            "核验等级": cert.get("技术等级"),
            "证书到期快照": cert.get("证书到期"),
            "核验时刻": moment.strftime("%Y-%m-%d %H:%M"),
            "原班船员": schedule.get("原班船员"),
            "驳回原因": reason,
            "签到时间": "",
        }
