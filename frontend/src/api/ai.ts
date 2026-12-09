import type { AiQuota } from '@/types'
import type {
  AiChatPayload,
  AiChatResult,
  AiConversation,
  AiConversationDetail,
  AiSearchQuery,
  AiStreamDone,
  AiStreamHandlers,
  AiStreamStatus,
  KbDocument,
  KbDocumentContent,
  KbDocumentQuery
} from '@/types/ai'
import type { PageQuery, PageResult } from '@/types/common'
import { AI_DAILY_CHAT_LIMIT_MESSAGE } from '@/utils/constants'

import { ApiError, request, requestStream } from './request'

/** 模型调用可能较慢，单独放宽超时；须大于后端模型超时（默认 60 秒） */
const CHAT_TIMEOUT_MS = 70000

const AI_NOT_ENABLED = 'AI 功能暂未启用'

/** 问答失败时展示给用户的提示：只使用固定文案或契约内的业务提示，不透出技术细节 */
export function chatErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === 5000) {
      return error.message === AI_NOT_ENABLED ? AI_NOT_ENABLED : 'AI 服务暂时不可用，请稍后重试'
    }
    if (error.code === 429) return AI_DAILY_CHAT_LIMIT_MESSAGE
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

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

/**
 * 流式 RAG 问答（POST /api/ai/chat/stream）。
 *
 * 没有来源时服务端直接返回 JSON，这里按 truncated=false 的最终结果返回；
 * 否则边读事件边回调 handlers，返回 done 事件的最终结果（回答以它为准）。
 * error 事件抛 ApiError；流结束却没有 done 也没有 error 抛 ApiError(-1)；signal 中止抛 AbortError。
 * 失败提示同样由调用方用 chatErrorMessage 展示。
 */
export async function chatStream(
  payload: AiChatPayload,
  handlers: AiStreamHandlers = {},
  signal?: AbortSignal
): Promise<AiStreamDone> {
  const outcome: { done?: AiStreamDone; error?: ApiError } = {}
  const direct = await requestStream<AiChatResult>(
    { method: 'POST', url: '/api/ai/chat/stream', data: payload, silent: true },
    (event, data) => {
      if (!isRecord(data)) return
      if (event === 'status') {
        handlers.onStatus?.(data as unknown as AiStreamStatus)
      } else if (event === 'delta') {
        if (typeof data.text === 'string') handlers.onDelta?.(data.text)
      } else if (event === 'done') {
        outcome.done = { ...(data as unknown as AiStreamDone), truncated: data.truncated === true }
      } else if (event === 'error') {
        outcome.error = new ApiError(
          typeof data.code === 'number' ? data.code : 5000,
          typeof data.message === 'string' ? data.message : '请求失败'
        )
      }
    },
    signal
  )
  if (direct) return { ...direct, truncated: false }
  if (outcome.error) throw outcome.error
  if (!outcome.done) throw new ApiError(-1, '网络异常，连接已中断')
  return outcome.done
}

/** 浏览当前账号有权阅读的知识库文档 */
export function getReadableDocuments(query: KbDocumentQuery = {}): Promise<PageResult<KbDocument>> {
  return request<PageResult<KbDocument>>({
    method: 'GET',
    url: '/api/ai/documents',
    params: { ...query },
    silent: true
  })
}

/** 社团文档检索 */
export function searchDocuments(query: AiSearchQuery): Promise<KbDocument[]> {
  return request<KbDocument[]>({
    method: 'GET',
    url: '/api/ai/documents/search',
    params: { ...query },
    silent: true
  })
}

/** 查看已提取的知识库正文，由预览弹窗显示错误 */
export function getDocumentContent(id: string, chunkIndex?: number): Promise<KbDocumentContent> {
  return request<KbDocumentContent>({
    method: 'GET',
    url: `/api/ai/documents/${id}/content`,
    params: { chunkIndex },
    silent: true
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

export function getAiQuota() {
  return request<AiQuota>({
    method: 'GET',
    url: '/api/ai/quota',
    silent: true
  })
}
