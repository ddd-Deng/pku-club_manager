import type { HelloResult } from '@/types/common'
import type { SearchHistoryItem, SearchHit } from '@/types/search'
import type { VenueReservation } from '@/types/venue'
import {
  ACTIVITY_TYPES,
  CLUB_CATEGORIES,
  PUBLIC_ACTIVITY_STATUSES,
  SEARCH_HISTORY_STORAGE_KEY
} from '@/utils/constants'

import { mockDb } from '../db'
import {
  MockError,
  mockRoute,
  optionalAuth,
  paginate,
  readString,
  requireAuth,
  requireRole
} from '../registry'

/* ---------------- 连通性测试 ---------------- */

mockRoute('GET', '/api/test/hello', (): HelloResult => {
  return {
    message: 'hello world',
    source: 'mock',
    serverTime: new Date().toISOString()
  }
})

/* ---------------- 消息与通知 ---------------- */

mockRoute('GET', '/api/notifications', (ctx) => {
  const user = requireAuth(ctx)
  const type = readString(ctx.params, 'type')
  const readParam = ctx.params.read
  const list = mockDb.notifications
    .filter((item) => {
      if (item.userId !== user.id) return false
      if (type && item.type !== type) return false
      if (typeof readParam === 'string') {
        return item.read === (readParam === 'true')
      }
      return true
    })
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
  return paginate(list, ctx.params.page, ctx.params.pageSize)
})

mockRoute('GET', '/api/notifications/unread-count', (ctx) => {
  const user = requireAuth(ctx)
  return mockDb.notifications.filter((item) => item.userId === user.id && !item.read).length
})

mockRoute('PUT', '/api/notifications/:id/read', (ctx) => {
  const user = requireAuth(ctx)
  const notification = mockDb.notifications.find(
    (item) => item.id === ctx.pathParams.id && item.userId === user.id
  )
  if (!notification) {
    throw new MockError(1404, '通知不存在')
  }
  notification.read = true
  return notification
})

mockRoute('PUT', '/api/notifications/read-all', (ctx) => {
  const user = requireAuth(ctx)
  let updated = 0
  mockDb.notifications.forEach((item) => {
    if (item.userId === user.id && !item.read) {
      item.read = true
      updated += 1
    }
  })
  return { updated }
})

/* ---------------- 场地与物资预约 ---------------- */

mockRoute('GET', '/api/venues', () => mockDb.venues)

mockRoute('POST', '/api/venue-reservations', (ctx) => {
  const user = requireRole(ctx, ['clubAdmin', 'admin'])
  const venue = mockDb.venues.find((item) => item.id === readString(ctx.data, 'venueId'))
  if (!venue) {
    throw new MockError(1404, '场地不存在')
  }
  const date = readString(ctx.data, 'date')
  const timeSlot = readString(ctx.data, 'timeSlot')
  const slot = venue.slots.find((item) => item.date === date && item.timeSlot === timeSlot)
  if (!slot) {
    throw new MockError(1413, '该时段不存在')
  }
  if (!slot.available) {
    throw new MockError(1414, '该时段已被预约')
  }
  slot.available = false
  const reservation: VenueReservation = {
    id: `vr-${Date.now()}`,
    venueId: venue.id,
    venueName: venue.name,
    clubId: user.clubId ?? '-',
    clubName: user.clubName ?? '-',
    date,
    timeSlot,
    purpose: readString(ctx.data, 'purpose'),
    items: Array.isArray(ctx.data.items)
      ? (ctx.data.items as unknown[]).filter((item): item is string => typeof item === 'string')
      : [],
    status: 'pending',
    createdAt: new Date().toISOString()
  }
  mockDb.reservations.push(reservation)
  return reservation
})

mockRoute('GET', '/api/venue-reservations', (ctx) => {
  const user = requireRole(ctx, ['clubAdmin', 'admin'])
  const status = readString(ctx.params, 'status')
  const list = mockDb.reservations.filter((item) => {
    if (user.role === 'clubAdmin' && item.clubId !== user.clubId) return false
    if (status && item.status !== status) return false
    return true
  })
  return paginate(list, ctx.params.page, ctx.params.pageSize)
})

mockRoute('PUT', '/api/venue-reservations/:id', (ctx) => {
  requireRole(ctx, ['admin'])
  const reservation = mockDb.reservations.find((item) => item.id === ctx.pathParams.id)
  if (!reservation) {
    throw new MockError(1404, '预约单不存在')
  }
  if (reservation.status !== 'pending') {
    throw new MockError(1410, '该预约单已审批')
  }
  const action = readString(ctx.data, 'action')
  if (action !== 'approve' && action !== 'reject') {
    throw new MockError(1003, 'action 只能为 approve 或 reject')
  }
  reservation.status = action === 'approve' ? 'approved' : 'rejected'
  return reservation
})

/* ---------------- 搜索与历史 ---------------- */

const BEIJING_OFFSET_MS = 8 * 60 * 60 * 1000

function searchHistoryKey(userId: string): string {
  return `${SEARCH_HISTORY_STORAGE_KEY}:${userId}`
}

function loadSearchHistory(userId: string): SearchHistoryItem[] {
  const stored = localStorage.getItem(searchHistoryKey(userId))
  try {
    const parsed = JSON.parse(stored ?? '[]') as unknown
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveSearchHistory(userId: string, history: SearchHistoryItem[]): void {
  localStorage.setItem(searchHistoryKey(userId), JSON.stringify(history))
}

function isDate(value: string): boolean {
  const parsed = new Date(`${value}T00:00:00Z`)
  return (
    /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !Number.isNaN(parsed.valueOf()) &&
    parsed.toISOString().slice(0, 10) === value
  )
}

mockRoute('GET', '/api/search', (ctx) => {
  const rawKeyword = readString(ctx.params, 'keyword')
  const keyword = rawKeyword.toLowerCase()
  const type = readString(ctx.params, 'type')
  const category = readString(ctx.params, 'category')
  const activityType = readString(ctx.params, 'activityType')
  const startDate = readString(ctx.params, 'startDate')
  const endDate = readString(ctx.params, 'endDate')
  const page = Number(ctx.params.page ?? 1)
  const pageSize = Number(ctx.params.pageSize ?? 10)
  if (!keyword || rawKeyword.length > 200) throw new MockError(1003, '请输入不超过 200 字的关键词')
  if (type && type !== 'club' && type !== 'activity') throw new MockError(1003, '搜索类型不合法')
  if (category && category !== '全部类型' && !CLUB_CATEGORIES.some((item) => item === category)) {
    throw new MockError(1003, '社团分类不合法')
  }
  if (activityType && !ACTIVITY_TYPES.some((item) => item === activityType)) {
    throw new MockError(1003, '活动类型不合法')
  }
  if (
    (startDate && !isDate(startDate)) ||
    (endDate && !isDate(endDate)) ||
    (startDate && endDate && startDate > endDate)
  ) {
    throw new MockError(1003, '活动日期范围不合法')
  }
  if (
    !Number.isInteger(page) ||
    page < 1 ||
    !Number.isInteger(pageSize) ||
    pageSize < 1 ||
    pageSize > 100
  ) {
    throw new MockError(1003, '分页参数不合法')
  }

  const hits: SearchHit[] = []
  if (type !== 'activity') {
    mockDb.clubs
      .filter((club) => {
        const hitKeyword =
          club.name.toLowerCase().includes(keyword) ||
          club.description.toLowerCase().includes(keyword) ||
          club.tags.some((tag) => tag.toLowerCase().includes(keyword))
        const hitCategory = !category || category === '全部类型' || club.category === category
        return hitKeyword && hitCategory
      })
      .forEach((club) => {
        hits.push({ type: 'club', id: club.id, title: club.name, subtitle: club.description })
      })
  }
  if (type !== 'club') {
    mockDb.activities
      .filter((activity) => {
        if (!PUBLIC_ACTIVITY_STATUSES.includes(activity.status)) return false
        const hitKeyword =
          activity.title.toLowerCase().includes(keyword) ||
          activity.description.toLowerCase().includes(keyword)
        const hitType = !activityType || activity.type === activityType
        const club = mockDb.clubs.find((item) => item.id === activity.clubId)
        const hitCategory = !category || category === '全部类型' || club?.category === category
        const day = new Date(Date.parse(activity.startTime) + BEIJING_OFFSET_MS)
          .toISOString()
          .slice(0, 10)
        const hitDate = (!startDate || day >= startDate) && (!endDate || day <= endDate)
        return hitKeyword && hitType && hitCategory && hitDate
      })
      .forEach((activity) => {
        hits.push({
          type: 'activity',
          id: activity.id,
          title: activity.title,
          subtitle: `${activity.clubName} · ${activity.type}`
        })
      })
  }

  const user = optionalAuth(ctx)
  if (user) {
    const history = loadSearchHistory(user.id)
    const index = history.findIndex((item) => item.keyword === rawKeyword)
    const previous = index >= 0 ? history.splice(index, 1)[0] : undefined
    history.unshift({
      id: previous?.id ?? crypto.randomUUID(),
      keyword: rawKeyword,
      searchedAt: new Date().toISOString()
    })
    saveSearchHistory(user.id, history)
  }
  hits.sort(
    (a, b) =>
      Number(a.type === 'activity') - Number(b.type === 'activity') || a.id.localeCompare(b.id)
  )
  return paginate(hits, page, pageSize)
})

mockRoute('GET', '/api/search/history', (ctx) => {
  const user = requireAuth(ctx)
  const limit = Number(ctx.params.limit ?? 10)
  if (!Number.isInteger(limit) || limit < 1 || limit > 100)
    throw new MockError(1003, '搜索历史条数不合法')
  return loadSearchHistory(user.id).slice(0, limit)
})

mockRoute('DELETE', '/api/search/history/:id', (ctx) => {
  const user = requireAuth(ctx)
  const history = loadSearchHistory(user.id)
  const index = history.findIndex((item) => item.id === ctx.pathParams.id)
  if (index === -1) {
    throw new MockError(1404, '历史记录不存在')
  }
  history.splice(index, 1)
  saveSearchHistory(user.id, history)
  return null
})

mockRoute('DELETE', '/api/search/history', (ctx) => {
  const user = requireAuth(ctx)
  localStorage.removeItem(searchHistoryKey(user.id))
  return null
})
