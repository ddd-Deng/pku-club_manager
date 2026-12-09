import type { ActivityFilters, ActivityIntent, FoundActivity, PageResult } from '@/types'
import { request } from './request'

export function interpretActivities(question: string, filters: ActivityFilters) {
  return request<ActivityIntent>({
    method: 'POST',
    url: '/api/ai/activity-search/interpret',
    data: { question, filters },
    timeout: 70000,
    silent: true
  })
}

export function findActivities(filters: ActivityFilters, page: number) {
  return request<PageResult<FoundActivity>>({
    method: 'POST',
    url: '/api/ai/activity-search/results',
    data: { filters, page },
    silent: true
  })
}
