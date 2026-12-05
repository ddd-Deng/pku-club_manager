import type { PageQuery } from './common'

/** 知识库可见级别：级别逐级包含 */
export type KbVisibility = 'public' | 'member' | 'officer' | 'manager'

/** 知识库文档 */
export interface KbDocument {
  id: string
  clubId: string
  clubName: string
  title: string
  /** 文件大小（字节） */
  size: number
  visibility: KbVisibility
  uploadedBy: string
  uploadedAt: string
}

export interface KbDocumentQuery extends PageQuery {
  clubId?: string
}

/** 上传知识库文档（以 multipart/form-data 提交） */
export interface KbUploadPayload {
  file: File
  visibility: KbVisibility
  /** admin 必填；社长省略时取本人管理的社团 */
  clubId?: string
}

/** RAG 问答请求 */
export interface AiChatPayload {
  question: string
  clubId?: string
  conversationId?: string
}

/** 答案引用的知识库文档 */
export interface AiReference {
  docId: string
  title: string
}

export interface AiChatResult {
  conversationId: string
  answer: string
  references: AiReference[]
}

export interface AiSearchQuery {
  keyword: string
  clubId?: string
}

export type AiMessageRole = 'user' | 'assistant'

export interface AiMessage {
  id: string
  role: AiMessageRole
  content: string
  references: AiReference[]
  createdAt: string
}

export interface AiConversation {
  id: string
  title: string
  clubId: string | null
  createdAt: string
  updatedAt: string
}

export interface AiConversationDetail extends AiConversation {
  messages: AiMessage[]
}

export type AiAuditAction = 'chat' | 'search' | 'kb_upload' | 'kb_delete' | 'conversation_delete'

export type AiAuditStatus = 'ok' | 'no_hit' | 'denied' | 'error'

/** AI 调用审计记录：只含元数据 */
export interface AiAuditLog {
  id: string
  userId: string
  clubId: string | null
  conversationId: string | null
  action: AiAuditAction
  status: AiAuditStatus
  errorCode: number | null
  hitCount: number
  refDocIds: string[]
  questionLength: number
  model: string | null
  latencyMs: number
  promptTokens: number | null
  completionTokens: number | null
  createdAt: string
}

export interface AiAuditQuery extends PageQuery {
  userId?: string
  clubId?: string
  action?: AiAuditAction
  status?: AiAuditStatus
  from?: string
  to?: string
}
