import type {
  AiChatPayload,
  AiChatResult,
  AiConversation,
  AiConversationDetail,
  AiSearchQuery,
  KbDocument
} from '@/types/ai'
import type { PageQuery, PageResult } from '@/types/common'

import { request } from './request'

/** 模型调用可能较慢，单独放宽超时 */
const CHAT_TIMEOUT_MS = 70000

/** RAG 问答 */
export function chat(payload: AiChatPayload): Promise<AiChatResult> {
  return request<AiChatResult>({
    method: 'POST',
    url: '/api/ai/chat',
    data: payload,
    timeout: CHAT_TIMEOUT_MS
  })
}

/** 社团文档检索 */
export function searchDocuments(query: AiSearchQuery): Promise<KbDocument[]> {
  return request<KbDocument[]>({
    method: 'GET',
    url: '/api/ai/documents/search',
    params: { ...query }
  })
}

/** 我的对话列表 */
export function getConversations(query: PageQuery = {}): Promise<PageResult<AiConversation>> {
  return request<PageResult<AiConversation>>({
    method: 'GET',
    url: '/api/ai/conversations',
    params: { ...query }
  })
}

/** 对话详情（含消息） */
export function getConversation(id: string): Promise<AiConversationDetail> {
  return request<AiConversationDetail>({ method: 'GET', url: `/api/ai/conversations/${id}` })
}

/** 删除对话 */
export function deleteConversation(id: string): Promise<null> {
  return request<null>({ method: 'DELETE', url: `/api/ai/conversations/${id}` })
}
