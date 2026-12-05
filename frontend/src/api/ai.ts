import type {
  AiChatPayload,
  AiChatResult,
  AiConversation,
  AiConversationDetail,
  AiSearchQuery,
  KbDocument
} from '@/types/ai'
import type { PageQuery, PageResult } from '@/types/common'

import { ApiError, request } from './request'

/** 模型调用可能较慢，单独放宽超时；须大于后端模型超时（默认 60 秒） */
const CHAT_TIMEOUT_MS = 70000

const AI_NOT_ENABLED = 'AI 功能暂未启用'

/** 问答失败时展示给用户的提示：只使用固定文案或契约内的业务提示，不透出技术细节 */
export function chatErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 5000) {
      return error.message === AI_NOT_ENABLED ? AI_NOT_ENABLED : 'AI 服务暂时不可用，请稍后重试'
    }
    if ([401, 403, 1003, 1404].includes(error.code)) {
      return error.message
    }
  }
  return '网络异常或响应超时，请稍后重试'
}

/** RAG 问答。失败提示由调用方用 chatErrorMessage 展示 */
export function chat(payload: AiChatPayload): Promise<AiChatResult> {
  return request<AiChatResult>({
    method: 'POST',
    url: '/api/ai/chat',
    data: payload,
    timeout: CHAT_TIMEOUT_MS,
    silent: true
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
