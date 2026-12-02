# 航标巡检调度中心

接收巡检任务请求，分配可过期的航道巡检租约并核对完成回执与设备状态上报。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/ReliefDesk.vue         班组长替班办理台（申请/签到/器材/审计）
│   ├── src/data/modules.ts              业务模块配置（含只读台账）
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/routers/relief.py    替班接单专用接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/relief.py   替班申请/许可/签到/审计
│   ├── app/services/equipment.py 巡检器材发放与保留
│   ├── app/services/domain.py   证书时效、路线等级等共享核验
│   ├── app/services/base.py     共享服务骨架
│   ├── app/store.py          数据仓库（支持跨模块写事务）与示例数据
│   └── tests/                替班全链路与并发回归测试
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 航标登记 | `beacon` | 航标 | 航标编号、航标类型、安装位置 |
| 航段划分 | `waterway` | 航段 | 航段名称、起点坐标、终点坐标 |
| 巡检路线 | `route` | 巡检路线 | 路线名称、包含航段、巡检周期 |
| 巡检排期 | `schedule` | 巡检排期 | 计划日期、巡检路线、船员班组 |
| 船员档案 | `crew` | 船员 | 船员姓名、技术等级、证书编号 |
| 巡检报告 | `inspection` | 巡检报告 | 报告日期、巡检路线、巡检结果 |
| 维修记录 | `maintenance` | 维修记录 | 维修日期、维修内容、更换部件 |
| 故障上报 | `fault` | 故障上报 | 故障时间、故障现象、影响范围 |
| 备件管理 | `sparepart` | 备件 | 备件名称、规格型号、现有数量 |
| 气象记录 | `weather` | 气象记录 | 记录日期、风速风向、浪高等级 |
| 船舶轨迹 | `vessel` | 船舶轨迹 | 船舶名称、轨迹时间、途经航段 |
| 航行通告 | `notice` | 航行通告 | 通告编号、发布单位、发布时间 |
| 灯光检测 | `light` | 灯光检测 | 检测日期、光强读数、闪烁频率 |
| 电源状态 | `power` | 电源状态 | 航标编号、电池电压、太阳能板功率 |
| 信号测试 | `signal` | 信号测试 | 测试时间、信号频率、信号强度 |
| 浮标定位 | `position` | 浮标定位 | 浮标编号、当前经度、当前纬度 |
| 塔台巡检 | `tower` | 塔台巡检 | 塔台编号、结构评估、防腐状态 |
| 电池日志 | `battery` | 电池日志 | 电池编号、安装日期、预期寿命 |
| 太阳能板 | `panel` | 太阳能板 | 板体编号、额定功率、清洁日期 |
| 通信检查 | `commcheck` | 通信检查 | 检查时间、通信设备、信号质量 |
| 替班接单 | `relief` | 替班申请/许可 | 排期编号、接班人、许可编号、核验证书（只读台账） |
| 船员交班待办 | `handover` | 交班待办 | 排期编号、接班人、许可编号、签到结果（只读台账） |
| 巡检器材 | `equipment` | 巡检器材 | 排期编号、领用人、领用身份、许可编号（只读台账） |

## 临时代接 / 替班接单

班组长在「替班办理台」（前端 `/relief-desk`）针对指定巡检排期办理替班或原班续办，
全程对照**受理当时**的船员证书核验，证据随记录快照留存。

### 专用接口（前缀 `/api/relief`）

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| POST | `/applications` | 提交替班/续办申请，核验通过即核发绑定该排期的许可 |
| POST | `/checkin` | 按替班接单许可受理接班人签到，结果回写交班待办 |
| POST | `/equipment` | 巡检器材发放（原班领用 / 接班正式代领） |
| GET | `/equipment/status?排期编号=` | 查清原班能否领走，或器材已为接班保留 |
| GET | `/audit?排期编号=` | 按排期查当时核验证书、唯一接班人与实际器材 |

### 业务规则

- **许可内容**：含路线等级、适用时段（取自排期）、接班人及当时核验的证书编号/等级/到期快照。
- **证书核验**：候选人证书等级数字不大于路线要求等级（一级=1 最高），且办理时刻证书未到期；
  到期时刻本身即失效，可在申请时用 `证书编号` 显式指定依据哪张证书。
- **唯一接班人**：一个排期在许可未替代/未作废前只允许一个有效接班人；原班与接班人同时提交，
  先通过核验者取得资格，另一申请冲突驳回。写路径在 `store.edit_many` 跨模块事务内串行化。
- **许可绑定排期**：一张许可只能用于其指定排期，跨排期签到/代领一律拒绝。
- **器材权限**：排期存在有效替班许可时器材为接班人保留，原班不能领走；无有效许可时原班可按归属领料；
  接班正式代领必须出示签发给本人的该排期有效许可；一套器材只发放一次。
- **只读留痕**：签到办结后排期归属移交接班人并 `交接锁定`，此后证书变更不影响已办结排期，
  原归属、证书快照、验收与器材记录只读。
- 三个新台账（`relief`/`handover`/`equipment`）由流程自动生成，工作台中为只读，不提供登记与动作。

### 测试

```bash
cd backend
TEST_PORT=8101 .venv/bin/python tests/test_relief_flow.py        # 15 组需求场景，53 项断言
TEST_PORT=8102 .venv/bin/python tests/test_relief_regression.py  # 通用接口回归 + 并发冲突，18 项断言
```

测试用标准库临时起真实 uvicorn 服务并使用独立临时 SQLite 库，结束后自动清理。
被驳回的受理申请（证书到期、等级不足、接班人冲突）也会落 `已驳回` 记录并快照当时证书与原因，
可在 `/api/relief/audit` 与「替班接单」台账中对照核验，但不生成许可与交班待办。

## 约定

- 通用模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由；替班流转走专用路由与办理台。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
- 跨模块一致性写入使用 `store.edit_many([...])`，单模块写入仍可用 `store.edit(module)`。
