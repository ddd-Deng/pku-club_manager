import { mockDb } from './db'

const HOUR = 3600000
const views = new Map<string, { activityId: string; viewedAt: number; searchedAt?: number }>()

export function recordView(activityId: string, userId: string, fromSearch: boolean, now: number) {
  const day = new Date(now + 8 * HOUR).toISOString().slice(0, 10)
  const key = JSON.stringify([activityId, userId, day])
  views.set(key, {
    activityId,
    viewedAt: now,
    searchedAt: fromSearch ? now : views.get(key)?.searchedAt
  })
}

export function activityHeat(activityId: string, now: number): number {
  const cutoff = now - 72 * HOUR
  const recent = (time: number) => time >= cutoff && time <= now
  const registrations = mockDb.registrations.filter(
    (r) =>
      r.activityId === activityId && r.status === 'registered' && recent(Date.parse(r.createdAt))
  )
  let score = registrations.length * 10
  for (const view of views.values()) {
    if (view.activityId !== activityId || !recent(view.viewedAt)) continue
    score += 1
    if (view.searchedAt !== undefined && recent(view.searchedAt)) score += 2
  }
  return score
}
