import type { ComparisonCriteria } from '@/types'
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
  return paginate(rows, ctx.data.page, ctx.data.pageSize ?? 10)
})

mockRoute('POST', '/api/ai/club-recommendations', (ctx) => {
  const user = requireAuth(ctx)
  const text = String(ctx.data.question ?? '').trim()
  if (!text || text.length > 500) throw new MockError(1003, '请输入 1–500 字的兴趣描述')
  reserveDiscoveryCall(user, text.length)
  const terms = new Set(mockDb.clubs.flatMap((c) => [...c.tags, c.category]))
  const interests: string[] = []
  const avoid: string[] = []
  for (const term of terms) {
    const index = text.indexOf(term)
    if (index < 0) continue
    if (/(?:不喜欢|排除|不想要|不要)$/.test(text.slice(0, index))) avoid.push(term)
    else interests.push(term)
  }
  const upcoming = /最近|近期|有活动/.test(text)
  const questions = /新手|入门|零基础/.test(text) ? ['是否适合零基础'] : []
  const now = Date.now()
  const clubs = mockDb.clubs
    .flatMap((c) => {
      const events = mockDb.activities
        .filter(
          (a) =>
            a.clubId === c.id &&
            a.status === 'published' &&
            Date.parse(a.startTime) >= now &&
            Date.parse(a.startTime) < now + 30 * 86400000
        )
        .sort((a, b) => Date.parse(a.startTime) - Date.parse(b.startTime))
      if (upcoming && !events.length) return []
      const fields = [
        ['名称', c.name],
        ['标签', c.tags.join('、')],
        ['分类', c.category],
        ['简介', c.description],
        ...events.map((a) => ['近期活动', a.title])
      ]
      if (avoid.some((term) => fields.some(([, value]) => value.includes(term)))) return []
      const reasons = interests.flatMap((interest) => {
        const hit = fields.find(([, value]) => value.includes(interest))
        return hit ? [{ interest, field: hit[0], quote: hit[1] }] : []
      })
      if (!reasons.length && (interests.length || !upcoming)) return []
      const event = events[0]
      return [
        {
          id: c.id,
          name: c.name,
          reasons,
          activity: event ? { id: event.id, title: event.title, startTime: event.startTime } : null
        }
      ]
    })
    .sort((a, b) => b.reasons.length - a.reasons.length || a.id.localeCompare(b.id))
    .slice(0, 3)
  return { clubs, preferences: { interests, avoid, upcoming, questions } }
})

mockRoute('POST', '/api/ai/club-comparison', (ctx) => {
  const user = requireAuth(ctx)
  const { clubIds, question, previous } = ctx.data as {
    clubIds: string[]
    question: string
    previous?: ComparisonCriteria
  }
  if (
    !Array.isArray(clubIds) ||
    clubIds.length < 2 ||
    clubIds.length > 3 ||
    new Set(clubIds).size !== clubIds.length ||
    !question?.trim() ||
    question.length > 500
  )
    throw new MockError(1003, '请选择二至三个不同的社团并输入比较要求')
  reserveDiscoveryCall(user, question.length)
  const fields: ComparisonCriteria['fields'] = []
  if (/活动/.test(question)) fields.push('activities')
  if (/招新|新手|入门/.test(question)) fields.push('recruitment')
  if (/简介|兴趣/.test(question)) fields.push('profile')
  if (!fields.length)
    fields.push(...(previous?.fields ?? (['activities', 'recruitment', 'profile'] as const)))
  const days = /两周/.test(question) ? 14 : /一周/.test(question) ? 7 : (previous?.days ?? 14)
  const now = Date.now()
  const today = new Date(now + 8 * 3600000).toISOString().slice(0, 10)
  const clubs = clubIds.map((id) => {
    const club = mockDb.clubs.find((c) => c.id === id)
    if (!club) throw new MockError(1404, '所选社团已不存在，请重新选择')
    const events = mockDb.activities
      .filter(
        (a) =>
          a.clubId === id &&
          a.status === 'published' &&
          Date.parse(a.startTime) >= now &&
          Date.parse(a.startTime) < now + days * 86400000
      )
      .sort((a, b) => Date.parse(a.startTime) - Date.parse(b.startTime))
    const post = mockDb.recruitments
      .filter((r) => r.clubId === id && r.deadline >= today)
      .sort((a, b) => b.createdAt.localeCompare(a.createdAt))[0]
    return {
      id,
      name: club.name,
      ...(fields.includes('profile') ? { profile: club.description } : {}),
      ...(fields.includes('activities')
        ? { activityCount: events.length, activities: events.slice(0, 3) }
        : {}),
      ...(fields.includes('recruitment') ? { recruitment: post ?? null } : {})
    }
  })
  return { criteria: { days, fields, note: '' }, clubs }
})
