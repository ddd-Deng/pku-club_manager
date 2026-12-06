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

/** 答案引用的来源类型：知识库文档，或网站公开的平台数据 */
export type AiReferenceType = 'document' | 'club' | 'activity' | 'notice' | 'recruitment' | 'guide'

/** 答案引用的来源 */
export interface AiReference {
  type: AiReferenceType
  /** 文档为文档 id；平台来源为对应记录 id；网站说明为小节 id */
  id: string
  /** 仅 type 为 document 时存在，与 id 相同（保留的旧字段） */
  docId?: string
  title: string
  /** 社团、活动、公告、招新所属的社团 id，用于跳转 */
  clubId?: string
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
  /** 送入模型的来源总数（知识库片段 + 平台来源）；不含具体 id 与标题 */
  hitCount: number
  /** 只含知识库文档 id，不含平台来源 */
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
