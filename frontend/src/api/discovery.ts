import type { ComparisonCriteria, ClubComparison } from '@/types'
import type {
  ActivityFilters,
  ActivityIntent,
  ClubSuggestions,
  FoundActivity,
  PageResult
} from '@/types'
import { request } from './request'

export function recommendClubs(question: string) {
  return request<ClubSuggestions>({
    method: 'POST',
    url: '/api/ai/club-recommendations',
    data: { question },
    timeout: 70000,
    silent: true
  })
}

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

export function compareClubs(
  question: string,
  clubIds: string[],
  previous?: ComparisonCriteria
) {
  return request<ClubComparison>({
    method: 'POST',
    url: '/api/ai/club-comparison',
    data: { question, clubIds, previous },
    silent: true,
    timeout: 70000
  })
}
