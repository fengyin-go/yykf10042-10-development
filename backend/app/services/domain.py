"""替班接单领域共享工具：时间口径、证书时效、路线等级与快照查找。

等级用整数表示，数字越小等级越高（一级=1、二级=2、三级=3）。
船员证书等级数字不大于路线要求等级数字时，视为具备该路线等级。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d")


def parse_time(value: Any) -> datetime | None:
    """把前端传入的时间字符串解析为 datetime；空值返回 None。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in TIME_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"时间格式无法识别：{text}（支持 YYYY-MM-DD HH:MM）")


def at_time(value: Any) -> datetime:
    """业务办理时刻；未显式传入时取服务器当前时间。"""
    return parse_time(value) or datetime.now()


def cert_valid_at(cert_row: dict[str, Any], moment: datetime) -> bool:
    """证书在指定时刻是否仍有效：到期时刻晚于办理时刻（到期点本身即失效）。"""
    expiry = parse_time(cert_row.get("证书到期"))
    if expiry is None:
        return False
    return expiry > moment


def level_of(row: dict[str, Any], field: str) -> int | None:
    try:
        return int(row.get(field))
    except (TypeError, ValueError):
        return None


def crew_meets_route(crew_row: dict[str, Any], route_row: dict[str, Any]) -> bool:
    """候选人证书等级是否达到路线要求等级。"""
    crew_level = level_of(crew_row, "证书等级")
    route_level = level_of(route_row, "路线等级")
    if crew_level is None or route_level is None:
        return False
    return crew_level <= route_level


def find_schedule(schedule_ref: Any) -> dict[str, Any] | None:
    """按 id 或登记编号查找巡检排期。"""
    if schedule_ref is None or str(schedule_ref).strip() == "":
        return None
    text = str(schedule_ref).strip()
    rows = store.rows("schedule")
    if text.isdigit():
        by_id = next((r for r in rows if int(r["id"]) == int(text)), None)
        if by_id is not None:
            return by_id
    return next((r for r in rows if str(r.get("登记编号")) == text), None)


def find_route(route_name: Any) -> dict[str, Any] | None:
    if route_name is None:
        return None
    return next(
        (r for r in store.rows("route") if r.get("路线名称") == route_name),
        None,
    )


def find_crew(name: Any) -> list[dict[str, Any]]:
    """同名船员可能持有多本证书，返回其全部证书档案。"""
    if name is None:
        return []
    return [r for r in store.rows("crew") if r.get("船员姓名") == name]


def choose_cert(crew_rows: list[dict[str, Any]], moment: datetime,
                cert_no: Any = None) -> dict[str, Any] | None:
    """挑出本次办理所依据的证书：优先按证书编号指定，否则取当时有效的最高等级证书。"""
    if cert_no:
        wanted = str(cert_no).strip()
        matched = next((r for r in crew_rows if r.get("证书编号") == wanted), None)
        return matched
    valid = [r for r in crew_rows if cert_valid_at(r, moment)]
    if not valid:
        return None
    return min(valid, key=lambda r: level_of(r, "证书等级") or 99)


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(r.get("id", 0)) for r in rows), default=0) + 1
