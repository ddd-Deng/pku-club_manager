import type { KbDocument, KbDocumentQuery, KbUploadPayload, KbVisibility } from '@/types/ai'
import type { PageResult } from '@/types/common'

import { request } from './request'

/** 上传与解析大文件耗时较长 */
const UPLOAD_TIMEOUT_MS = 60000

/** 上传知识库文档（社长 / 管理员） */
export function uploadDocument(payload: KbUploadPayload): Promise<KbDocument> {
  const form = new FormData()
  form.append('file', payload.file)
  if (payload.replaceId) form.append('replaceId', payload.replaceId)
  form.append('visibility', payload.visibility)
  if (payload.clubId) {
    form.append('clubId', payload.clubId)
  }
  return request<KbDocument>({
    method: 'POST',
    url: '/api/kb/documents',
    data: form,
    timeout: UPLOAD_TIMEOUT_MS
  })
}

/** 知识库文档列表 */
export function getDocuments(query: KbDocumentQuery = {}): Promise<PageResult<KbDocument>> {
  return request<PageResult<KbDocument>>({
    method: 'GET',
    url: '/api/kb/documents',
    params: { ...query }
  })
}

/** 删除知识库文档（社长 / 管理员） */
export function deleteDocument(id: string): Promise<null> {
  return request<null>({ method: 'DELETE', url: `/api/kb/documents/${id}` })
}

export function changeDocumentVisibility(
  id: string,
  visibility: KbVisibility
): Promise<KbDocument> {
  const form = new FormData()
  form.append('visibility', visibility)
  return request({
    method: 'PUT',
    url: '/api/kb/documents/' + encodeURIComponent(id) + '/visibility',
    data: form
  })
}
