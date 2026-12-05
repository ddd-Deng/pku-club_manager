import type { AiAuditLog, AiAuditQuery } from '@/types/ai'
import type { PageResult } from '@/types/common'

import { request } from './request'

/** AI 调用审计日志（仅 admin） */
export function getAuditLogs(query: AiAuditQuery = {}): Promise<PageResult<AiAuditLog>> {
  return request<PageResult<AiAuditLog>>({
    method: 'GET',
    url: '/api/admin/ai/audit-logs',
    params: { ...query }
  })
}
