import type { NotificationItem, NotificationType } from '@/types/notification'

import { mockDb } from '../db'
import { MockError, mockRoute, paginate, readNumber, readString, requireAuth } from '../registry'

/** 解析布尔查询参数：'true' / 'false'，其余视为未传 */
function readBool(source: Record<string, unknown>, key: string): boolean | undefined {
  const value = source?.[key]
  if (value === true) return true
  if (value === false) return false
  if (typeof value === 'string' && value.trim() !== '') return value === 'true'
  return undefined
}

/** 当前用户的通知，按类型 / 已读状态筛选 */
function filterMine(userId: string, type: string, read: boolean | undefined): NotificationItem[] {
  return mockDb.notifications
    .filter((item) => item.userId === userId)
    .filter((item) => (type ? item.type === type : true))
    .filter((item) => (read === undefined ? true : item.read === read))
    .sort((a, b) => b.createdAt.localeCompare(a.createdAt))
}

// 注意：/read-all 段数与 /:notification_id/read 相同，必须先注册，避免被路径参数抢先匹配
mockRoute('PUT', '/api/notifications/read-all', (ctx) => {
  const user = requireAuth(ctx)
  let updated = 0
  for (const item of mockDb.notifications) {
    if (item.userId === user.id && !item.read) {
      item.read = true
      updated += 1
    }
  }
  return { updated }
})

mockRoute('GET', '/api/notifications', (ctx) => {
  const user = requireAuth(ctx)
  const type = readString(ctx.params, 'type') as NotificationType | ''
  const read = readBool(ctx.params, 'read')
  const page = readNumber(ctx.params, 'page', 1)
  const pageSize = readNumber(ctx.params, 'pageSize', 8)
  return paginate(filterMine(user.id, type, read), page, pageSize)
})

mockRoute('GET', '/api/notifications/unread-count', (ctx) => {
  const user = requireAuth(ctx)
  return filterMine(user.id, '', false).length
})

mockRoute('PUT', '/api/notifications/:notification_id/read', (ctx) => {
  const user = requireAuth(ctx)
  const id = ctx.pathParams.notification_id
  const item = mockDb.notifications.find((entry) => entry.id === id && entry.userId === user.id)
  if (!item) throw new MockError(1404, '通知不存在')
  item.read = true
  return item
})
