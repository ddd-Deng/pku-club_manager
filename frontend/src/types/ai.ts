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

/** 从知识库文档中提取的纯文本 */
export interface KbDocumentContent {
  highlight?: { start: number; end: number }
  content: string
}

export interface KbDocumentQuery extends PageQuery {
  clubId?: string
}

/** 上传知识库文档（以 multipart/form-data 提交） */
export interface KbUploadPayload {
  replaceId?: string
  file: File
  visibility: KbVisibility
  /** admin 必填；社长省略时取本人管理的社团 */
  clubId?: string
}

/** 本轮问答指定的站内公开资料 */
export interface AiPlatformSource {
  type: 'club' | 'activity'
  id: string
}

/** RAG 问答请求 */
export interface AiChatPayload {
  question: string
  clubId?: string
  conversationId?: string
  /** 本轮问答指定的知识库文档 */
  documentId?: string
  /** 与 documentId 互斥 */
  platformSource?: AiPlatformSource
}

/** 答案引用的来源类型：知识库文档，或网站公开的平台数据 */
export type AiReferenceType =
  'document' | 'club' | 'club_list' | 'activity' | 'notice' | 'recruitment' | 'guide'

/** 答案引用的来源 */
export interface AiReference {
  type: AiReferenceType
  /** 文档为文档 id；平台来源为对应记录 id；网站说明为小节 id */
  id: string
  /** 仅 type 为 document 时存在，与 id 相同（保留的旧字段） */
  docId?: string
  chunkIndex?: number
  title: string
  /** 社团、活动、公告、招新所属的社团 id，用于跳转 */
  clubId?: string
}

export interface AiChatResult {
  conversationId: string
  answer: string
  references: AiReference[]
}

/** 流式问答的进度阶段：只含阶段和数量，不含资料标题或正文 */
export type AiStreamStage = 'retrieved' | 'generating'

export interface AiStreamStatus {
  stage: AiStreamStage
  /** 送入模型的知识库片段数（retrieved 阶段） */
  docCount?: number
  /** 送入模型的平台来源数（retrieved 阶段） */
  platformCount?: number
}

/** 流式问答的最终结果（done 事件）；truncated 为 true 表示回答可能不完整 */
export interface AiStreamDone extends AiChatResult {
  truncated: boolean
}

export interface AiStreamHandlers {
  onStatus?: (status: AiStreamStatus) => void
  /** 文字增量，已去掉引用行；最终回答以返回值为准 */
  onDelta?: (text: string) => void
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
  /** 仅前端本地：刚生成的回答被截断时为 true，不入库，刷新后不再显示 */
  truncated?: boolean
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

export interface AiQuota {
  limit: number
  used: number
  remaining: number
  resetsAt: string
}
