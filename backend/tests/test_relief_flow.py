"""替班接单全链路场景测试。

用一份全新的临时 SQLite 库 + 真实 HTTP 服务跑通需求中的全部交错场景，
不依赖 pytest/httpx，仅用标准库，可直接：

    WORKBENCH_DB=runtime/test.sqlite3 .venv/bin/python tests/test_relief_flow.py
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BACKEND_DIR / "runtime" / "test_relief.sqlite3"
BASE = f"http://127.0.0.1:{os.environ.get('TEST_PORT', '8091')}"

PASS = 0
FAIL = 0


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    if method == "GET" and "?" in path:
        target, query = path.split("?", 1)
        path = target + "?" + urllib.parse.quote(query, safe="=&")
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read().decode("utf-8"))


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def apply(schedule: str, person: str, moment: str, cert_no: str = "",
          apply_type: str = "临时代接") -> dict:
    values = {"排期编号": schedule, "申请人": person, "发生时间": moment,
              "申请类型": apply_type}
    if cert_no:
        values["证书编号"] = cert_no
    return call("POST", "/api/relief/applications", {"values": values})


def checkin(permit: str, moment: str) -> dict:
    return call("POST", "/api/relief/checkin",
                {"values": {"许可编号": permit, "发生时间": moment}})


def issue(schedule: str, person: str, moment: str, permit: str = "") -> dict:
    values = {"排期编号": schedule, "领用人": person, "发生时间": moment}
    if permit:
        values["许可编号"] = permit
    return call("POST", "/api/relief/equipment", {"values": values})


def wait_for_port(port: int, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return
        except OSError:
            time.sleep(0.3)
    raise RuntimeError("后端测试服务未在规定时间内启动")


def main() -> int:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    DB_PATH.unlink(missing_ok=True)
    env = dict(os.environ, WORKBENCH_DB=str(DB_PATH))
    port = int(os.environ.get("TEST_PORT", "8091"))
    proc = subprocess.Popen(
        [".venv/bin/uvicorn", "app.main:app", "--host", "127.0.0.1",
         "--port", str(port)],
        cwd=BACKEND_DIR, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        wait_for_port(port)
        run_scenarios()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        DB_PATH.unlink(missing_ok=True)
    print(f"\n结果：通过 {PASS} 项，失败 {FAIL} 项")
    return 1 if FAIL else 0


def run_scenarios() -> None:
    print("\n[场景1] 提交替班申请，返回含路线等级/适用时段/接班人的许可")
    r = apply("SCHE-S21", "小周", "2026-12-02 11:00", cert_no="CERT-XZ-02")
    check("申请受理并核发许可", r["ok"], r.get("message", ""))
    permit_s21 = r["entry"]["许可编号"] if r["ok"] else ""
    check("许可含路线等级(二级=2)", r.get("entry", {}).get("路线等级") == 2,
          str(r.get("entry")))
    check("许可含适用时段", r.get("entry", {}).get("适用开始") == "2026-12-02 08:00"
          and r.get("entry", {}).get("适用结束") == "2026-12-02 20:00")
    check("许可含接班人", r.get("entry", {}).get("接班人") == "小周")
    check("快照当时核验的二级证书", r.get("entry", {}).get("核验证书编号") == "CERT-XZ-02")

    print("\n[场景2] 原班与小周同时提交，仅一人取得本次交接资格")
    r2 = apply("SCHE-S21", "老郑", "2026-12-02 11:05", apply_type="原班续办")
    check("原班续办冲突被驳回", not r2["ok"], r2.get("message", ""))
    check("驳回原因指明唯一接班人", "一位有效接班人" in r2.get("message", ""))

    print("\n[场景3] 证书 12:00 到期，到期后申请被拒")
    r3 = apply("SCHE-S22", "小周", "2026-12-02 12:30", cert_no="CERT-XZ-02")
    check("过期证书申请驳回", not r3["ok"], r3.get("message", ""))
    check("提示证书已到期", "到期" in r3.get("message", ""))

    print("\n[场景4] 候选人不具备路线等级，申请被拒")
    r4 = apply("SCHE-S22", "小周", "2026-12-02 09:00", cert_no="CERT-XZ-02")
    check("二级证书申请一级路线 S22 驳回", not r4["ok"], r4.get("message", ""))
    check("提示等级不足", "等级" in r4.get("message", ""))

    print("\n[场景5] 一张许可只可用于指定排期：S21 许可不能用于 S22")
    # 许可与排期绑定：拿 S21 的许可去 S22 代领器材，应被拒（签到留到场景8）。
    r5 = issue("SCHE-S22", "小周", "2026-12-02 11:10", permit=permit_s21)
    check("S21 许可用于 S22 代领被拒", not r5["ok"], r5.get("message", ""))
    check("提示许可不属于该排期", "SCHE-S22" in r5.get("message", ""))

    print("\n[场景6] 小周合格申请未办结时，器材状态：已为接班保留，原班不能领")
    status = call("GET", "/api/relief/equipment/status?排期编号=SCHE-S21")
    check("器材状态为接班保留", status.get("器材状态") == "器材已为接班安排保留",
          str(status))
    check("原班不能领料", status.get("原班能否领料") is False)
    check("可查到保留对应的接班人", status.get("接班人") == "小周")
    r6 = issue("SCHE-S21", "老郑", "2026-12-02 11:20")
    check("原班实际领料被拒", not r6["ok"], r6.get("message", ""))

    print("\n[场景7] 接班正式代领须出示 S21 有效许可")
    r7 = issue("SCHE-S21", "小周", "2026-12-02 11:30", permit=permit_s21)
    check("凭有效许可代领成功", r7["ok"], r7.get("message", ""))
    r7b = issue("SCHE-S21", "小周", "2026-12-02 11:40", permit=permit_s21)
    check("器材已发后重复领用拒绝", not r7b["ok"], r7b.get("message", ""))
    r7c = issue("SCHE-S21", "旁人甲", "2026-12-02 11:35", permit=permit_s21)
    check("许可接班人与领用人不一致拒绝", not r7c["ok"], r7c.get("message", ""))

    print("\n[场景8] 巡检排期按许可受理签到，结果回写交班待办")
    r8 = checkin(permit_s21, "2026-12-02 14:00")
    check("许可时段内签到成功", r8["ok"], r8.get("message", ""))
    todos = call("GET", "/api/handover?size=200")["items"]
    todo = next((t for t in todos if t["许可编号"] == permit_s21), None)
    check("交班待办已回写为已完成", todo is not None and todo["状态"] == "已完成",
          str(todo))
    check("待办记录签到结果", bool(todo and todo.get("签到结果")))

    print("\n[场景9] 证书变更后，已办结排期归属/验收只读")
    sched = call("GET", "/api/schedule?登记编号=SCHE-S21&size=200")["items"][0]
    check("排期归属已移交给接班人小周", sched.get("归属船员") == "小周", str(sched))
    check("排期已交接锁定只读", sched.get("交接锁定") is True)
    r9 = apply("SCHE-S21", "老郑", "2026-12-03 09:00", apply_type="原班续办")
    check("办结后再办替班被拒", not r9["ok"], r9.get("message", ""))
    r9b = checkin(permit_s21, "2026-12-03 09:00")
    check("重复签到被拒", not r9b["ok"], r9b.get("message", ""))

    print("\n[场景10] 先低等级证书申请被拒，换符合等级证书后许可仍绑定原排期")
    # 小周先用二级证书申请 S22（等级不足被拒，无许可）；
    # 再换一级证书申请 S21 之外的新排期，许可只能用于该排期。
    r10a = apply("SCHE-S22", "小周", "2026-12-02 09:30", cert_no="CERT-XZ-02")
    check("低等级证书申请 S22 被拒", not r10a["ok"], r10a.get("message", ""))
    r10b = apply("SCHE-S22", "小周", "2026-12-02 13:00", cert_no="CERT-XZ-01")
    check("换一级证书后申请 S22 成功", r10b["ok"], r10b.get("message", ""))
    permit_s22 = r10b["entry"]["许可编号"] if r10b["ok"] else ""
    check("S22 许可绑定 S22 排期", r10b.get("entry", {}).get("排期编号") == "SCHE-S22")
    # 拿 S22 的许可去 S21（已办结）代领，应被拒
    r10c = issue("SCHE-S21", "小周", "2026-12-02 13:10", permit=permit_s22)
    check("S22 许可不能用于 S21", not r10c["ok"], r10c.get("message", ""))

    print("\n[场景11] 原班领料、小周申请、证书到期交错：原班先领料的可行性")
    # 新登记一条当日 S21 路线（二级）排期，交错事件都发生在证书到期日 12-02。
    new_sched = call("POST", "/api/schedule", {"values": {
        "计划日期": "2026-12-02", "巡检路线": "S21", "船员班组": "甲班",
        "适用开始": "2026-12-02 08:00", "适用结束": "2026-12-02 20:00",
        "原班船员": "老郑", "归属船员": "老郑"}})
    s23 = new_sched["entry"]["登记编号"]
    # 08:30 原班先领料：此时无接班申请，应可实际领走
    r11a = issue(s23, "老郑", "2026-12-02 08:30")
    check("无接班申请时原班可先实际领料", r11a["ok"], r11a.get("message", ""))
    # 小周随后申请：用 12:00 到期的二级证，09:00 证书仍有效，申请受理
    r11b = apply(s23, "小周", "2026-12-02 09:00", cert_no="CERT-XZ-02")
    check("原班已领料后小周申请仍受理（许可有效、待办在等）",
          r11b["ok"], r11b.get("message", ""))
    permit_s23 = r11b["entry"]["许可编号"] if r11b["ok"] else ""
    # 12:30 同一排期再用已过期证书申请，应被拒，且不影响既有有效接班人
    r11c = apply(s23, "小周", "2026-12-02 12:30", cert_no="CERT-XZ-02")
    check("证书 12:00 到期后再次申请被拒", not r11c["ok"], r11c.get("message", ""))
    st11 = call("GET", f"/api/relief/equipment/status?排期编号={s23}")
    check("查询显示器材已实际发放", st11.get("器材状态") == "已实际发放", str(st11))
    waiting = call("GET", "/api/handover?状态=待交班&size=200")["items"]
    check("小周合格申请未办结，交班待办仍在等待",
          any(t["许可编号"] == permit_s23 and t["状态"] == "待交班" for t in waiting),
          str(waiting))

    print("\n[场景12] 刷新后重新提交原领料，下一步不能再办理")
    r12 = issue(s23, "老郑", "2026-12-02 09:30")
    check("重复领料被拒（器材唯一发放）", not r12["ok"], r12.get("message", ""))

    print("\n[场景13] 最终唯一有效接班人 + 按排期审计证书与实际器材")
    audit_s21 = call("GET", "/api/relief/audit?排期编号=SCHE-S21")
    check("S21 唯一有效接班人为小周", audit_s21.get("有效接班人") == "小周",
          str(audit_s21))
    check("审计含当时核验的证书",
          (audit_s21.get("替班申请") or [{}])[0].get("核验证书编号") == "CERT-XZ-02")
    check("审计含实际用掉的器材",
          bool(audit_s21.get("器材领用")) and
          audit_s21["器材领用"][0]["领用人"] == "小周")
    audit_s23 = call("GET", f"/api/relief/audit?排期编号={s23}")
    check("S23 接班人为小周但器材由原班老郑实际领走",
          audit_s23.get("有效接班人") == "小周" and
          audit_s23["器材领用"][0]["领用人"] == "老郑",
          str(audit_s23))

    print("\n[场景14] 许可适用时段外签到被拒")
    r14 = checkin(permit_s23, "2026-12-02 21:00")
    check("超出适用时段签到驳回", not r14["ok"], r14.get("message", ""))
    r14b = checkin(permit_s23, "2026-12-02 10:00")
    check("时段内补签到成功", r14b["ok"], r14b.get("message", ""))

    print("\n[场景15] 被驳回的受理申请同样留痕，可对照当时证书与原因")
    audit21 = call("GET", "/api/relief/audit?排期编号=SCHE-S21")
    apps21 = audit21["替班申请"]
    rejected = [a for a in apps21 if a["状态"] == "已驳回"]
    check("S21 存在被驳回的受理申请记录", len(rejected) >= 1, str(apps21))
    zheng = next((a for a in rejected if a["申请人"] == "老郑"), None)
    check("驳回记录快照老郑当时的证书",
          zheng is not None and zheng["核验证书编号"] == "CERT-LZ-01", str(zheng))
    check("驳回记录留存冲突原因", zheng is not None and "有效接班人" in zheng["驳回原因"])
    check("驳回记录不占许可编号", zheng is not None and zheng["许可编号"] == "")
    check("驳回记录不改变唯一有效接班人", audit21["有效接班人"] == "小周")
    # S22 上：场景3 到期、场景4 与场景10a 等级不足，共 3 次不合格驳回均留痕
    audit22 = call("GET", "/api/relief/audit?排期编号=SCHE-S22")
    s22_rejected = [a for a in audit22["替班申请"] if a["状态"] == "已驳回"]
    check("S22 三次不合格申请均留痕", len(s22_rejected) == 3, str(s22_rejected))
    check("等级不足驳回快照二级证书",
          any(a["核验证书编号"] == "CERT-XZ-02" and "等级" in a["驳回原因"]
              for a in s22_rejected))
    check("到期驳回留存到期原因",
          any("到期" in a["驳回原因"] for a in s22_rejected))
    check("S22 最终有效接班人仍为持一级证的小周", audit22["有效接班人"] == "小周")
    # 驳回记录不产生交班待办
    todos22 = [t for t in call("GET", "/api/handover?size=200")["items"]
               if t["排期编号"] == "SCHE-S22"]
    check("S22 仅成功申请生成 1 条待办", len(todos22) == 1, str(todos22))


if __name__ == "__main__":
    sys.exit(main())
