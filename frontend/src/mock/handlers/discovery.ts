import type { ActivityFilters } from '@/types'
import { ACTIVITY_TYPES, CLUB_CATEGORIES, PUBLIC_ACTIVITY_STATUSES } from '@/utils/constants'
import { mockDb } from '../db'
import { mockRoute, paginate, requireAuth, MockError } from '../registry'
import { reserveDiscoveryCall } from './ai'

mockRoute('POST', '/api/ai/activity-search/interpret', (ctx) => {
  const user = requireAuth(ctx)
  const text = String(ctx.data.question ?? '').trim()
  if (!text || text.length > 500) throw new MockError(1003, '请输入 1–500 字的需求')
  reserveDiscoveryCall(user, text.length)
  const filters: ActivityFilters = { ...(ctx.data.filters as ActivityFilters) }
  const category = CLUB_CATEGORIES.find((c) => text.includes(c) || text.includes(c.slice(0, 2)))
  const kind = ACTIVITY_TYPES.find((t) => text.includes(t))
  if (category) filters.category = category
  if (kind) filters.activityType = kind
  if (text.includes('周末')) {
    const today = new Date(Date.now() + 8 * 3600000)
    today.setUTCHours(0, 0, 0, 0)
    today.setUTCDate(today.getUTCDate() + 5 - ((today.getUTCDay() + 6) % 7))
    filters.start = today.toISOString().slice(0, 10) + 'T00:00'
    today.setUTCDate(today.getUTCDate() + 2)
    filters.end = today.toISOString().slice(0, 10) + 'T00:00'
  }
  return { filters, notice: '模拟模式可识别本周末、社团分类和活动类型；其他条件请手动填写。' }
})

mockRoute('POST', '/api/ai/activity-search/results', (ctx) => {
  requireAuth(ctx)
  const f = ctx.data.filters as ActivityFilters
  if (!f || (f.start && f.end && f.end <= f.start)) throw new MockError(1003, '请检查筛选条件')
  const rows = mockDb.activities
    .filter((a) => {
      const time = Date.parse(a.startTime)
      return (
        PUBLIC_ACTIVITY_STATUSES.includes(a.status) &&
        (!f.keyword || [a.title, a.description, a.clubName].some((s) => s.includes(f.keyword!))) &&
        (!f.category || mockDb.clubs.some((c) => c.id === a.clubId && c.category === f.category)) &&
        (!f.activityType || a.type === f.activityType) &&
        (!f.start || time >= Date.parse(f.start + '+08:00')) &&
        (!f.end || time < Date.parse(f.end + '+08:00'))
      )
    })
    .sort((a, b) => Date.parse(a.startTime) - Date.parse(b.startTime) || a.id.localeCompare(b.id))
  return paginate(rows, ctx.data.page, ctx.data.pageSize)
})
