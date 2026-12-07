import type { RouteLocationRaw } from 'vue-router'

import type { AiReference, AiReferenceType } from '@/types/ai'

/** 引用来源的类型名，作为标签前缀 */
export const AI_REFERENCE_LABELS: Record<AiReferenceType, string> = {
  document: '文档',
  club: '社团',
  club_list: '社团名单',
  activity: '活动',
  notice: '公告',
  recruitment: '招新',
  guide: '网站说明'
}

/** el-tag 的颜色类型 */
export const AI_REFERENCE_TAG_TYPES: Record<
  AiReferenceType,
  'primary' | 'success' | 'warning' | 'info'
> = {
  document: 'info',
  club: 'primary',
  club_list: 'primary',
  activity: 'success',
  notice: 'warning',
  recruitment: 'warning',
  guide: 'info'
}

/** 标签文字，形如“活动｜秋日校园摄影大赛” */
export function referenceText(reference: Pick<AiReference, 'type' | 'title'>): string {
  return `${AI_REFERENCE_LABELS[reference.type]}｜${reference.title}`
}

/** 点击标签的跳转目标；文档与网站说明没有可跳转的页面，社团名单跳转社团广场 */
export function referenceRoute(reference: AiReference): RouteLocationRaw | null {
  switch (reference.type) {
    case 'club':
      return { name: 'club-detail', params: { id: reference.id } }
    case 'club_list':
      return { name: 'club-plaza' }
    case 'activity':
      return { name: 'activity-detail', params: { id: reference.id } }
    case 'notice':
    case 'recruitment':
      return reference.clubId ? { name: 'club-detail', params: { id: reference.clubId } } : null
    default:
      return null
  }
}
