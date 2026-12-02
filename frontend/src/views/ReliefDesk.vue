<template>
  <section class="page relief-desk">
    <header class="page-head">
      <div>
        <h2>替班办理台</h2>
        <p class="page-desc">
          班组长针对指定巡检排期办理临时代接 / 原班续办：受理时对照当时证书核验路线等级与时效，
          核发绑定该排期的替班接单许可；签到、器材领用与交接审计均在此办理。
        </p>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">有效替班许可</span>
        <strong class="stat-value">{{ effectiveCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待交班待办</span>
        <strong class="stat-value">{{ pendingHandover }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已发放器材</span>
        <strong class="stat-value">{{ equipmentRows.length }}</strong>
      </article>
    </div>

    <p v-if="message.text" :class="['result-banner', message.ok ? 'ok' : 'fail']" role="status">
      {{ message.text }}
    </p>

    <div class="desk-grid">
      <!-- 申请受理 -->
      <form class="desk-card" @submit.prevent="submitApplication">
        <h3>① 替班 / 续办申请受理</h3>
        <label><span>排期编号 *</span><input v-model="application.排期编号" placeholder="如 SCHE-S21" required /></label>
        <label><span>申请人 *</span><input v-model="application.申请人" placeholder="如 小周" required /></label>
        <label><span>证书编号（可空，空则取当时有效最高等级证书）</span><input v-model="application.证书编号" placeholder="如 CERT-XZ-02" /></label>
        <label><span>申请类型</span>
          <select v-model="application.申请类型">
            <option>临时代接</option>
            <option>原班续办</option>
          </select>
        </label>
        <label><span>发生时间 *</span><input v-model="application.发生时间" placeholder="2026-12-02 11:00" required /></label>
        <button class="btn primary" type="submit" :disabled="busy">提交并核验许可</button>
      </form>

      <!-- 接班签到 -->
      <form class="desk-card" @submit.prevent="doCheckin">
        <h3>② 接班签到（按许可受理）</h3>
        <label><span>替班接单许可编号 *</span><input v-model="checkinForm.许可编号" placeholder="如 PRMT-0001" required /></label>
        <label><span>签到时间 *</span><input v-model="checkinForm.发生时间" placeholder="2026-12-02 14:00" required /></label>
        <button class="btn primary" type="submit" :disabled="busy">受理签到并回写待办</button>
        <p class="hint">签到成功后排期归属移交接班人，该排期交接记录转为只读。</p>
      </form>

      <!-- 器材发放 -->
      <form class="desk-card" @submit.prevent="doIssue">
        <h3>③ 巡检器材发放</h3>
        <label><span>排期编号 *</span><input v-model="equipment.排期编号" placeholder="如 SCHE-S21" required /></label>
        <label><span>领用人 *</span><input v-model="equipment.领用人" placeholder="如 老郑 / 小周" required /></label>
        <label><span>许可编号（接班代领必填，原班领用留空）</span><input v-model="equipment.许可编号" placeholder="正式代领须出示该排期有效许可" /></label>
        <label><span>器材名称</span><input v-model="equipment.器材名称" placeholder="默认 巡检器材包" /></label>
        <label><span>发放时间 *</span><input v-model="equipment.发放时间" placeholder="2026-12-02 11:30" required /></label>
        <button class="btn primary" type="submit" :disabled="busy">办理器材发放</button>
      </form>

      <!-- 器材状态 + 审计 -->
      <form class="desk-card" @submit.prevent="queryEquipmentStatus">
        <h3>④ 器材权限查询</h3>
        <label><span>排期编号 *</span><input v-model="statusQuery" placeholder="如 SCHE-S21" required /></label>
        <button class="btn" type="submit" :disabled="busy">查清原班能否领料 / 是否保留</button>
        <dl v-if="equipmentStatusData" class="detail-list">
          <dt>器材状态</dt><dd>{{ equipmentStatusData['器材状态'] }}</dd>
          <dt>原班能否领料</dt><dd>{{ equipmentStatusData['原班能否领料'] ? '可以' : '不可以' }}</dd>
          <dt>当前归属</dt><dd>{{ equipmentStatusData['当前归属'] ?? '—' }}</dd>
          <dt>保留接班人</dt><dd>{{ equipmentStatusData['接班人'] ?? '—' }}</dd>
          <dt>有效许可</dt><dd>{{ equipmentStatusData['有效接班许可'] ?? '—' }}</dd>
        </dl>
      </form>
    </div>

    <!-- 交接审计 -->
    <form class="desk-card audit-card" @submit.prevent="queryAudit">
      <h3>⑤ 交接审计（按排期查当时核验证书与实际器材）</h3>
      <div class="audit-input-row">
        <input v-model="auditQuery" placeholder="输入排期编号，如 SCHE-S21" required />
        <button class="btn primary" type="submit" :disabled="busy">查询交接证据链</button>
      </div>
    </form>

    <div v-if="auditData" class="audit-result">
      <dl class="detail-list">
        <dt>排期</dt><dd>{{ auditData['排期']?.['登记编号'] }}（{{ auditData['排期']?.['巡检路线'] }}）</dd>
        <dt>唯一有效接班人</dt><dd>{{ auditData['有效接班人'] ?? '无' }}</dd>
        <dt>有效许可</dt><dd>{{ auditData['有效许可'] ?? '无' }}</dd>
        <dt>是否已办结</dt><dd>{{ auditData['已办结'] ? '已办结（记录只读）' : '未办结' }}</dd>
      </dl>
      <div class="table-scroll"><table class="data-table">
        <thead><tr><th>申请编号</th><th>接班人</th><th>许可</th><th>状态</th><th>核验证书</th><th>核验等级</th><th>核验时刻</th><th>驳回原因</th></tr></thead>
        <tbody>
          <tr v-for="row in auditData['替班申请']" :key="String(row['申请编号'])">
            <td>{{ row['申请编号'] }}</td><td>{{ row['接班人'] || '—' }}</td><td>{{ row['许可编号'] || '—' }}</td>
            <td>{{ row['状态'] }}</td><td>{{ row['核验证书编号'] }}</td><td>{{ row['核验等级'] }}</td><td>{{ row['核验时刻'] }}</td>
            <td>{{ row['驳回原因'] || '—' }}</td>
          </tr>
          <tr v-if="!auditData['替班申请']?.length"><td colspan="8" class="empty-state">该排期暂无替班申请</td></tr>
        </tbody>
      </table></div>
      <div class="table-scroll"><table class="data-table">
        <thead><tr><th>器材编号</th><th>领用人</th><th>领用身份</th><th>关联许可</th><th>发放时间</th></tr></thead>
        <tbody>
          <tr v-for="row in auditData['器材领用']" :key="row['器材编号']">
            <td>{{ row['器材编号'] }}</td><td>{{ row['领用人'] }}</td><td>{{ row['领用身份'] }}</td>
            <td>{{ row['关联许可'] || '—' }}</td><td>{{ row['发放时间'] }}</td>
          </tr>
          <tr v-if="!auditData['器材领用']?.length"><td colspan="5" class="empty-state">该排期暂无器材实际领用记录</td></tr>
        </tbody>
      </table></div>
    </div>

    <h3 class="section-title">替班接单许可台账</h3>
    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr><th>申请编号</th><th>排期</th><th>路线</th><th>接班人</th><th>许可编号</th><th>路线等级</th><th>适用时段</th><th>核验证书</th><th>状态</th></tr>
      </thead>
      <tbody>
        <tr v-for="row in reliefRows" :key="String(row['申请编号'])" :data-status="row['状态']">
          <td>{{ row['申请编号'] }}</td><td>{{ row['排期编号'] }}</td><td>{{ row['巡检路线'] }}</td>
          <td>{{ row['接班人'] }}</td><td>{{ row['许可编号'] }}</td><td>{{ row['路线等级'] }} 级</td>
          <td>{{ row['适用开始'] }} ~ {{ row['适用结束'] }}</td><td>{{ row['核验证书编号'] }}</td><td>{{ row['状态'] }}</td>
        </tr>
        <tr v-if="!reliefRows.length"><td colspan="9" class="empty-state">暂无替班申请</td></tr>
      </tbody>
    </table></div>

    <h3 class="section-title">船员交班待办</h3>
    <div class="table-scroll"><table class="data-table">
      <thead><tr><th>待办编号</th><th>排期</th><th>原班</th><th>接班人</th><th>许可</th><th>状态</th><th>签到时间</th><th>签到结果</th></tr></thead>
      <tbody>
        <tr v-for="row in handoverRows" :key="String(row['待办编号'])">
          <td>{{ row['待办编号'] }}</td><td>{{ row['排期编号'] }}</td><td>{{ row['原班船员'] }}</td>
          <td>{{ row['接班人'] }}</td><td>{{ row['许可编号'] }}</td><td>{{ row['状态'] }}</td>
          <td>{{ row['签到时间'] || '—' }}</td><td>{{ row['签到结果'] || '—' }}</td>
        </tr>
        <tr v-if="!handoverRows.length"><td colspan="8" class="empty-state">暂无交班待办</td></tr>
      </tbody>
    </table></div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  equipmentStatus,
  issueEquipment,
  listEntries,
  reliefAudit,
  reliefCheckin,
  submitReliefApplication,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

const reliefRows = ref<EntryRow[]>([])
const handoverRows = ref<EntryRow[]>([])
const equipmentRows = ref<EntryRow[]>([])
const busy = ref(false)
const message = reactive({ ok: true, text: '' })
const equipmentStatusData = ref<Record<string, unknown> | null>(null)
const auditData = ref<Record<string, any> | null>(null)
const statusQuery = ref('SCHE-S21')
const auditQuery = ref('SCHE-S21')

const application = reactive({
  排期编号: 'SCHE-S21',
  申请人: '小周',
  证书编号: 'CERT-XZ-02',
  申请类型: '临时代接',
  发生时间: '2026-12-02 11:00',
})
const checkinForm = reactive({ 许可编号: 'PRMT-0001', 发生时间: '2026-12-02 14:00' })
const equipment = reactive({
  排期编号: 'SCHE-S21',
  领用人: '小周',
  许可编号: 'PRMT-0001',
  器材名称: '',
  发放时间: '2026-12-02 11:30',
})

const effectiveCount = computed(() =>
  reliefRows.value.filter((row) => row['状态'] === '已发许可' || row['状态'] === '已签到').length)
const pendingHandover = computed(() =>
  handoverRows.value.filter((row) => row['状态'] === '待交班').length)

function flash(ok: boolean, text: string) {
  message.ok = ok
  message.text = text
}

async function reload() {
  const [relief, handover, equip] = await Promise.all([
    listEntries('relief'),
    listEntries('handover'),
    listEntries('equipment'),
  ])
  reliefRows.value = relief.items
  handoverRows.value = handover.items
  equipmentRows.value = equip.items
}

async function run(task: () => Promise<{ ok: boolean; message: string }>) {
  busy.value = true
  try {
    const result = await task()
    flash(result.ok, result.message)
    await reload()
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '操作失败')
  } finally {
    busy.value = false
  }
}

function submitApplication() {
  void run(() => submitReliefApplication({ ...application }))
}

function doCheckin() {
  void run(() => reliefCheckin({ 许可编号: checkinForm.许可编号, 发生时间: checkinForm.发生时间 }))
}

function doIssue() {
  const values: Record<string, unknown> = {
    排期编号: equipment.排期编号,
    领用人: equipment.领用人,
    发生时间: equipment.发放时间,
  }
  if (equipment.许可编号) values['许可编号'] = equipment.许可编号
  if (equipment.器材名称) values['器材名称'] = equipment.器材名称
  void run(() => issueEquipment(values))
}

async function queryEquipmentStatus() {
  busy.value = true
  try {
    equipmentStatusData.value = await equipmentStatus(statusQuery.value)
    flash(true, '器材权限已刷新')
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '查询失败')
  } finally {
    busy.value = false
  }
}

async function queryAudit() {
  busy.value = true
  try {
    auditData.value = await reliefAudit(auditQuery.value)
    if (auditData.value && auditData.value['ok'] === false) {
      flash(false, String(auditData.value['message']))
    } else {
      flash(true, '交接审计证据链已加载')
    }
  } catch (error) {
    flash(false, error instanceof Error ? error.message : '审计查询失败')
  } finally {
    busy.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.relief-desk { display: block; }
.result-banner { padding: 10px 14px; border-radius: 8px; font-size: 13px; margin: 8px 0 16px; }
.result-banner.ok { background: #e3f3e8; color: #1d6f3c; border: 1px solid #9ed4b0; }
.result-banner.fail { background: #fbe9e7; color: #b42318; border: 1px solid #f0b4ac; }
.desk-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }
.desk-card { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 14px; }
.desk-card h3 { margin: 0 0 12px; font-size: 15px; }
.desk-card label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); margin-bottom: 10px; }
.desk-card input, .desk-card select { padding: 8px; border: 1px solid #9eafa4; border-radius: 6px; font: inherit; }
.hint { font-size: 12px; color: var(--muted); margin: 8px 0 0; }
.audit-card { margin-top: 4px; }
.audit-input-row { display: flex; gap: 10px; }
.audit-input-row input { flex: 1; padding: 8px; border: 1px solid #9eafa4; border-radius: 6px; }
.detail-list { display: grid; grid-template-columns: auto 1fr; gap: 6px 14px; margin: 12px 0 0; font-size: 13px; }
.detail-list dt { color: var(--muted); }
.detail-list dd { margin: 0; }
.audit-result { background: #fff; border: 1px solid var(--border); border-radius: 10px; padding: 16px; margin-bottom: 18px; display: grid; gap: 12px; }
.section-title { font-size: 16px; margin: 20px 0 10px; }
</style>
