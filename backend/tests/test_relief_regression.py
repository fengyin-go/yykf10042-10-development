"""回归与并发验证：通用资源接口、新台账列表、并发申请冲突、跨模块一致性。"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BACKEND_DIR / "runtime" / "test_reg.sqlite3"
PORT = int(os.environ.get("TEST_PORT", "8095"))
BASE = f"http://127.0.0.1:{PORT}"
PASS = 0
FAIL = 0


def call(method, path, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    if method == "GET" and "?" in path:
        target, query = path.split("?", 1)
        path = target + "?" + urllib.parse.quote(query, safe="=&")
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        return json.loads(exc.read().decode())


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✓ {name}")
    else:
        FAIL += 1
        print(f"  ✗ {name}  {detail}")


def wait_port():
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=1):
                return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError("服务未启动")


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    DB_PATH.unlink(missing_ok=True)
    env = dict(os.environ, WORKBENCH_DB=str(DB_PATH))
    proc = subprocess.Popen(
        [".venv/bin/uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=BACKEND_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_port()
        run()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        DB_PATH.unlink(missing_ok=True)
    print(f"\n结果：通过 {PASS}，失败 {FAIL}")
    return 1 if FAIL else 0


def run():
    print("\n[回归] 通用资源接口（store.edit 重构后仍可用）")
    r = call("POST", "/api/crew", {"values": {"船员姓名": "测试员", "技术等级": "三级", "证书编号": "CERT-T"}})
    check("通用登记接口可用", r["ok"], r.get("message", ""))
    cid = r["entry"]["id"]
    r = call("POST", f"/api/crew/{cid}/actions", {"action": "确认船员"})
    check("通用状态动作可用", r["ok"] and r["entry"]["status"] == "已确认", str(r))
    r = call("GET", "/api/crew?size=200")
    check("列表分页结构不变", r["total"] >= 1 and "items" in r)

    print("\n[回归] 新台账只读模块可列表、可筛选")
    for mod in ("relief", "handover", "equipment"):
        r = call("GET", f"/api/{mod}?size=200")
        check(f"{mod} 列表可访问", r["total"] == 0 and r["items"] == [], str(r))

    print("\n[并发] 原班与小周同时提交 S21，恰好一人取得资格")
    outcomes = []

    def apply(person, cert, moment, apply_type="临时代接"):
        values = {"排期编号": "SCHE-S21", "申请人": person, "发生时间": moment,
                  "申请类型": apply_type}
        if cert:
            values["证书编号"] = cert
        outcomes.append(call("POST", "/api/relief/applications", {"values": values}))

    t1 = threading.Thread(target=apply, args=("小周", "CERT-XZ-02", "2026-12-02 11:00"))
    t2 = threading.Thread(target=apply, args=("老郑", "", "2026-12-02 11:00", "原班续办"))
    t1.start(); t2.start(); t1.join(); t2.join()
    oks = [o["ok"] for o in outcomes]
    check("两次提交恰好一次成功", oks.count(True) == 1 and oks.count(False) == 1, str(oks))
    winner = next(o for o in outcomes if o["ok"])
    check("成功者持有有效许可编号", str(winner["entry"]["许可编号"]).startswith("PRMT-"),
          str(winner))
    check("失败者提示唯一接班人冲突",
          "一位有效接班人" in next(o for o in outcomes if not o["ok"])["message"])
    relief = call("GET", "/api/relief?排期编号=SCHE-S21&size=200")["items"]
    check("S21 仅一条有效许可", sum(1 for x in relief if x["状态"] in ("已发许可", "已签到")) == 1,
          str([(x["许可编号"], x["状态"]) for x in relief]))

    print("\n[一致性] 许可核发后交班待办同步生成，失败申请不产生待办")
    handover = call("GET", "/api/handover?size=200")["items"]
    check("成功申请生成 1 条待交班待办", len(handover) == 1 and handover[0]["状态"] == "待交班",
          str(handover))

    print("\n[审计] 按排期返回完整证据链")
    audit = call("GET", "/api/relief/audit?排期编号=SCHE-S21")
    check("审计识别唯一接班人", audit["有效接班人"] == winner["entry"]["接班人"], str(audit))
    check("审计有效许可与赢家一致",
          audit["有效许可"] == winner["entry"]["许可编号"])
    check("审计留存当时证书快照",
          next(a for a in audit["替班申请"]
               if a["许可编号"] == winner["entry"]["许可编号"])["核验证书编号"]
          == winner["entry"]["核验证书编号"])
    check("审计暴露排期只读状态字段", not audit["排期"].get("交接锁定"))

    print("\n[边界] 未知排期、错误时刻格式的友好报错")
    r = call("POST", "/api/relief/applications",
             {"values": {"排期编号": "SCHE-NOPE", "申请人": "小周", "发生时间": "2026-12-02 11:00"}})
    check("未知排期被拒", not r["ok"], r.get("message", ""))
    r = call("POST", "/api/relief/applications",
             {"values": {"排期编号": "SCHE-S22", "申请人": "小周", "发生时间": "not-a-time"}})
    check("错误时间格式被拒", not r["ok"] and "时间格式" in r.get("message", ""), str(r))
    r = call("GET", "/api/relief/audit?排期编号=SCHE-NOPE")
    check("审计未知排期返回 ok=false", r.get("ok") is False, str(r))


if __name__ == "__main__":
    sys.exit(main())
