import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ===== 临时代接 / 替班接单专用接口 =====

async function postRelief(path: string, values: Record<string, unknown>): Promise<ActionResult> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

/** 针对指定排期办理替班/原班续办，提交即核验并核发许可。 */
export function submitReliefApplication(values: Record<string, unknown>): Promise<ActionResult> {
  return postRelief('/api/relief/applications', values)
}

/** 巡检排期按替班接单许可受理签到，结果回写交班待办。 */
export function reliefCheckin(values: Record<string, unknown>): Promise<ActionResult> {
  return postRelief('/api/relief/checkin', values)
}

/** 码头当班发放巡检器材（原班领用/接班代领统一在此核验）。 */
export function issueEquipment(values: Record<string, unknown>): Promise<ActionResult> {
  return postRelief('/api/relief/equipment', values)
}

/** 查清原班能否领走器材，或器材已为接班安排保留。 */
export async function equipmentStatus(scheduleNo: string): Promise<Record<string, unknown>> {
  const query = new URLSearchParams({ 排期编号: scheduleNo }).toString()
  const response = await request(`/api/relief/equipment/status?${query}`)
  if (!response.ok) throw new Error('器材状态读取失败')
  return await response.json()
}

/** 按排期查出当时核验的证书、有效接班人及实际用掉的器材。 */
export async function reliefAudit(scheduleNo: string): Promise<Record<string, unknown>> {
  const query = new URLSearchParams({ 排期编号: scheduleNo }).toString()
  const response = await request(`/api/relief/audit?${query}`)
  if (!response.ok) throw new Error('交接审计读取失败')
  return await response.json()
}
