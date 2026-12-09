import type {
  AiAuditAction,
  AiAuditLog,
  AiAuditStatus,
  AiChatResult,
  AiConversation,
  AiConversationDetail,
  AiReference,
  KbDocument,
  KbDocumentContent,
  KbVisibility
} from '@/types/ai'
import { AI_DAILY_CHAT_LIMIT_MESSAGE, PUBLIC_ACTIVITY_STATUSES } from '@/utils/constants'

import { mockDb, type MockConversation, type MockUser } from '../db'
import {
  MockError,
  mockRoute,
  paginate,
  readString,
  requireAuth,
  requireClubOwner,
  requireRole,
  type MockContext,
  type MockStreamPlan
} from '../registry'

const LEVELS: Record<KbVisibility, number> = { public: 1, member: 2, officer: 3, manager: 4 }
const MEMBER_LEVELS = { member: 2, officer: 3, owner: 4 } as const
const EXTENSIONS = ['.pdf', '.docx', '.md', '.txt']
const MAX_FILE_SIZE = 10 * 1024 * 1024
const DAILY_MODEL_LIMIT = 20
const beijingDay = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai' })
const NO_HIT_ANSWER =
  '抱歉，在你有权查看的资料里没有找到相关内容。可以换个问法，或直接向社团负责人询问。'
/** mock 专用：问题中含该词时模拟模型服务异常，便于手工检查失败提示 */
const FAILURE_KEYWORD = '模拟故障'
/** mock 每次只带入这么多个社团的详细介绍（后端为 5 个） */
const MOCK_CLUB_LIMIT = 2

/** 调用者对某社团的最高可见级别；admin 没有额外权限 */
function levelFor(user: MockUser, clubId: string): number {
  if (user.role === 'clubAdmin' && user.clubId === clubId) return LEVELS.manager
  const member = mockDb.members.find((item) => item.clubId === clubId && item.userId === user.id)
  return member ? MEMBER_LEVELS[member.role] : LEVELS.public
}

function requireClub(clubId: string): { id: string; name: string } {
  const club = mockDb.clubs.find((item) => item.id === clubId)
  if (!club) throw new MockError(1404, '社团不存在')
  return club
}

function retrievable(user: MockUser, clubId: string): KbDocument[] {
  return mockDb.kbDocuments.filter(
    (item) =>
      (!clubId || item.clubId === clubId) && LEVELS[item.visibility] <= levelFor(user, item.clubId)
  )
}

const ACTIVITY_WORDS = ['活动', '近期', '最近', '即将', '报名']
const NOTICE_WORDS = ['公告', '通知']
/** 网站使用说明：只有某一节自己的关键词才触发，“怎么”“如何”这类泛词不触发 */
const GUIDE_WORDS = ['注册', '登录', '入社', '报名']

/**
 * 平台数据来源：与真实后端一致，只取匿名可见的内容（已发布且未结束的活动、社团、公告），
 * 与调用者无关；admin 和社长也没有额外内容。
 */
function platformReferences(question: string, clubId: string): AiReference[] {
  const inScope = (id: string): boolean => !clubId || id === clubId
  const has = (words: string[]): boolean => words.some((word) => question.includes(word))
  const matched = mockDb.clubs.filter(
    (club) => inScope(club.id) && (question.includes(club.name) || has(['社团']))
  )
  const clubs = matched
    .slice(0, MOCK_CLUB_LIMIT)
    .map((club): AiReference => ({ type: 'club', id: club.id, title: club.name, clubId: club.id }))
  // 与后端一致：详细介绍装不下全部命中的社团时，另附只含名称和分类的名单
  const directory: AiReference[] =
    matched.length > MOCK_CLUB_LIMIT
      ? [{ type: 'club_list', id: 'club-directory', title: '全部社团名单' }]
      : []
  const activities = has(ACTIVITY_WORDS)
    ? mockDb.activities
        .filter(
          (item) =>
            item.status === 'published' &&
            Date.parse(item.endTime) > Date.now() &&
            inScope(item.clubId)
        )
        .slice(0, 2)
        .map((item): AiReference => ({
          type: 'activity',
          id: item.id,
          title: item.title,
          clubId: item.clubId
        }))
    : []
  const notices = has(NOTICE_WORDS)
    ? mockDb.notices
        .filter((item) => inScope(item.clubId))
        .slice(0, 2)
        .map((item): AiReference => ({
          type: 'notice',
          id: item.id,
          title: item.title,
          clubId: item.clubId
        }))
    : []
  const guide = has(GUIDE_WORDS)
    ? [{ type: 'guide', id: 'guide-account', title: '注册与登录' } satisfies AiReference]
    : []
  // 网站说明排在最前，其次是社团名单，与后端的编号顺序一致
  return [...guide, ...directory, ...clubs, ...activities, ...notices]
}

function record(
  user: MockUser,
  action: AiAuditAction,
  status: AiAuditStatus,
  extra: Partial<AiAuditLog> = {}
): void {
  mockDb.aiAuditLogs.unshift({
    id: `log-${crypto.randomUUID()}`,
    userId: user.id,
    clubId: null,
    conversationId: null,
    action,
    status,
    errorCode: null,
    hitCount: 0,
    refDocIds: [],
    questionLength: 0,
    model: null,
    latencyMs: 0,
    promptTokens: null,
    completionTokens: null,
    createdAt: new Date().toISOString(),
    ...extra
  })
}

/** 校验社团管理权限，越权时同时记录审计 */
function requireManager(
  ctx: MockContext,
  clubId: string,
  action: 'kb_upload' | 'kb_delete'
): MockUser {
  const user = requireAuth(ctx)
  try {
    return requireClubOwner(ctx, clubId)
  } catch (error) {
    record(user, action, 'denied', { clubId: clubId || null })
    throw error
  }
}

function ownConversation(user: MockUser, id: string): MockConversation {
  const found = mockDb.aiConversations.find((item) => item.id === id && item.userId === user.id)
  if (!found) throw new MockError(1404, '对话不存在')
  return found
}

function summary(item: MockConversation): AiConversation {
  const { id, title, clubId, createdAt, updatedAt } = item
  return { id, title, clubId, createdAt, updatedAt }
}

mockRoute('POST', '/api/kb/documents', async (ctx): Promise<KbDocument> => {
  const form: unknown = ctx.data
  if (!(form instanceof FormData)) throw new MockError(1003, '请以 multipart/form-data 上传')
  const current = requireAuth(ctx)
  const requested = String(form.get('clubId') ?? '').trim()
  const clubId = requested || (current.role === 'clubAdmin' ? (current.clubId ?? '') : '')
  const user = requireManager(ctx, clubId, 'kb_upload')
  if (!clubId) throw new MockError(1003, '请指定归属社团')
  const club = requireClub(clubId)
  const file = form.get('file')
  const visibility = String(form.get('visibility') ?? '')
  if (!(file instanceof File)) throw new MockError(1003, '请选择文件')
  if (!Object.hasOwn(LEVELS, visibility)) throw new MockError(1003, '可见级别不合法')
  if (!EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext))) {
    throw new MockError(1003, '仅支持 pdf、docx、md、txt 文件')
  }
  if (file.size === 0 || file.size > MAX_FILE_SIZE) {
    throw new MockError(1003, '文件不能为空且不能超过 10MB')
  }
  const content = /\.(md|txt)$/i.test(file.name) ? await file.text() : ''
  const document: KbDocument = {
    id: crypto.randomUUID(),
    clubId,
    clubName: club.name,
    title: file.name.slice(0, 255),
    size: file.size,
    visibility: visibility as KbVisibility,
    uploadedBy: user.name,
    uploadedAt: new Date().toISOString()
  }
  const replaceId = form.get('replaceId')
  if (replaceId) {
    const index = mockDb.kbDocuments.findIndex((d) => d.clubId === clubId && d.id === replaceId)
    if (index < 0) throw new MockError(1404, '文档不存在')
    document.visibility = mockDb.kbDocuments[index].visibility
    mockDb.kbDocuments.splice(index, 1)
    mockDb.kbDocumentText.delete(String(replaceId))
  }
  mockDb.kbDocuments.unshift(document)
  if (content) mockDb.kbDocumentText.set(document.id, content)
  record(user, 'kb_upload', 'ok', { clubId, refDocIds: [document.id] })
  return document
})

mockRoute('PUT', '/api/kb/documents/:id/visibility', (ctx) => {
  requireAuth(ctx)
  const doc = mockDb.kbDocuments.find((d) => d.id === ctx.pathParams.id)
  if (!doc) throw new MockError(1404, '文档不存在')
  const user = requireManager(ctx, doc.clubId, 'kb_upload')
  const form: unknown = ctx.data
  const visibility = form instanceof FormData ? String(form.get('visibility')) : ''
  if (!Object.hasOwn(LEVELS, visibility)) throw new MockError(1003, '可见级别不合法')
  doc.visibility = visibility as KbVisibility
  record(user, 'kb_upload', 'ok', { clubId: doc.clubId, refDocIds: [doc.id] })
  return doc
})

mockRoute('GET', '/api/kb/documents', (ctx) => {
  const user = requireAuth(ctx)
  const clubId = readString(ctx.params, 'clubId')
  if (clubId) requireClub(clubId)
  // admin 可查看全部文档元数据
  const list =
    user.role === 'admin'
      ? mockDb.kbDocuments.filter((item) => !clubId || item.clubId === clubId)
      : retrievable(user, clubId)
  return paginate(list, ctx.params.page, ctx.params.pageSize ?? 10)
})

mockRoute('DELETE', '/api/kb/documents/:id', (ctx) => {
  requireAuth(ctx)
  const index = mockDb.kbDocuments.findIndex((item) => item.id === ctx.pathParams.id)
  if (index === -1) throw new MockError(1404, '文档不存在')
  const { id, clubId } = mockDb.kbDocuments[index]
  const user = requireManager(ctx, clubId, 'kb_delete')
  mockDb.kbDocuments.splice(index, 1)
  mockDb.kbDocumentText.delete(id)
  record(user, 'kb_delete', 'ok', { clubId, refDocIds: [id] })
  return null
})

interface ChatPlan {
  user: MockUser
  question: string
  clubId: string
  existing: MockConversation | null
  documents: KbDocument[]
  references: AiReference[]
  answer: string
  /** 问题含 FAILURE_KEYWORD：模拟模型服务异常 */
  failing: boolean
}

function selectedPlatformReference(value: unknown, clubId: string): AiReference | null {
  if (value === undefined) return null
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new MockError(1003, '请求参数不完整、格式错误或超出允许范围')
  }
  const source = value as Record<string, unknown>
  const type = source.type
  const id = readString(source, 'id')
  if (
    (type !== 'club' && type !== 'activity') ||
    !id ||
    id.length > 36 ||
    Object.keys(source).some((key) => key !== 'type' && key !== 'id')
  ) {
    throw new MockError(1003, '请求参数不完整、格式错误或超出允许范围')
  }
  if (type === 'club') {
    const club = mockDb.clubs.find((item) => item.id === id && (!clubId || item.id === clubId))
    if (club) return { type, id, title: club.name, clubId: club.id }
  } else {
    const activity = mockDb.activities.find(
      (item) =>
        item.id === id &&
        (!clubId || item.clubId === clubId) &&
        PUBLIC_ACTIVITY_STATUSES.includes(item.status) &&
        mockDb.clubs.some((club) => club.id === item.clubId)
    )
    if (activity) return { type, id, title: activity.title, clubId: activity.clubId }
  }
  throw new MockError(1404, '来源不存在或不可查看')
}

/** 校验与计算回答，不产生任何保存；/chat 与 /chat/stream 共用 */
function planChat(ctx: MockContext): ChatPlan {
  const user = requireAuth(ctx)
  const question = readString(ctx.data, 'question')
  if (!question || question.length > 500) {
    throw new MockError(1003, '问题不能为空且不能超过 500 字')
  }
  const documentId = readString(ctx.data, 'documentId')
  if (ctx.data.documentId !== undefined && (!documentId || documentId.length > 36)) {
    throw new MockError(1003, '请求参数不完整、格式错误或超出允许范围')
  }
  if (documentId && ctx.data.platformSource !== undefined) {
    throw new MockError(1003, '请求参数不完整、格式错误或超出允许范围')
  }
  const conversationId = readString(ctx.data, 'conversationId')
  const existing = conversationId ? ownConversation(user, conversationId) : null
  const requested = readString(ctx.data, 'clubId')
  if (existing && requested && requested !== existing.clubId) {
    throw new MockError(1003, '社团范围与当前对话不一致')
  }
  const clubId = existing ? (existing.clubId ?? '') : requested
  if (clubId) requireClub(clubId)
  const platform = selectedPlatformReference(ctx.data.platformSource, clubId)
  const readable = platform ? [] : retrievable(user, clubId)
  const selected = documentId ? readable.find((item) => item.id === documentId) : undefined
  if (documentId && !selected) throw new MockError(1404, '文档不存在或不可查看')
  if (selected && !mockDb.kbDocumentText.get(documentId)?.trim()) {
    throw new MockError(1003, '这份文档没有可用于问答的文字')
  }
  const failing = question.includes(FAILURE_KEYWORD)
  const documents = failing ? [] : selected ? [selected] : readable.slice(0, 2)
  const references: AiReference[] = failing
    ? []
    : platform
      ? [platform]
      : [
          ...documents.map((item): AiReference => ({
            type: 'document',
            id: item.id,
            docId: item.id,
            chunkIndex: 0,
            title: item.title
          })),
          ...platformReferences(question, clubId)
        ]
  const answer = references.length
    ? '【mock 回答】这是演示用的固定回答，未解析任何文档内容。'
    : NO_HIT_ANSWER
  return { user, question, clubId, existing, documents, references, answer, failing }
}

function recordFailure(plan: ChatPlan): void {
  record(plan.user, 'chat', 'error', {
    clubId: plan.clubId || null,
    questionLength: plan.question.length,
    errorCode: 5000
  })
}

/** Mock 的同步和流式问答共用同一个账号额度，在开始生成时计数。 */
function takeQuota(user: MockUser, action: AiAuditAction, extra: Partial<AiAuditLog>): void {
  const previous = mockDb.aiDailyModelUsage.get(user.id)
  const day = beijingDay.format(Date.now())
  const count = previous?.day === day ? previous.count : 0
  if (count >= DAILY_MODEL_LIMIT) {
    record(user, action, 'denied', { ...extra, errorCode: 429 })
    throw new MockError(429, AI_DAILY_CHAT_LIMIT_MESSAGE)
  }
  mockDb.aiDailyModelUsage.set(user.id, { day, count: count + 1 })
}

function reserveModelCall(plan: ChatPlan): void {
  takeQuota(plan.user, 'chat', {
    clubId: plan.clubId || null,
    conversationId: plan.existing?.id ?? null,
    questionLength: plan.question.length
  })
}

export function reserveDiscoveryCall(user: MockUser, questionLength: number): void {
  takeQuota(user, 'search', { questionLength })
  record(user, 'search', 'ok', { questionLength })
}

/** 保存一问一答并记审计；流式只在正常结束时调用 */
function commitChat(plan: ChatPlan): AiChatResult {
  const { user, question, clubId, existing, documents, references, answer } = plan
  const now = new Date().toISOString()
  const conversation: MockConversation = existing ?? {
    id: `conv-${crypto.randomUUID()}`,
    userId: user.id,
    title: question.slice(0, 30),
    clubId: clubId || null,
    createdAt: now,
    updatedAt: now,
    messages: []
  }
  if (!existing) mockDb.aiConversations.push(conversation)
  conversation.updatedAt = now
  conversation.messages.push(
    {
      id: `msg-${crypto.randomUUID()}`,
      role: 'user',
      content: question,
      references: [],
      createdAt: now
    },
    {
      id: `msg-${crypto.randomUUID()}`,
      role: 'assistant',
      content: answer,
      references,
      createdAt: now
    }
  )
  record(user, 'chat', references.length ? 'ok' : 'no_hit', {
    clubId: clubId || null,
    conversationId: conversation.id,
    questionLength: question.length,
    hitCount: references.length,
    refDocIds: documents.map((item) => item.id),
    model: references.length ? 'mock-model' : null
  })
  return { conversationId: conversation.id, answer, references }
}

mockRoute('POST', '/api/ai/chat', (ctx): AiChatResult => {
  const plan = planChat(ctx)
  if (plan.failing || plan.references.length > 0) reserveModelCall(plan)
  if (plan.failing) {
    recordFailure(plan)
    throw new MockError(5000, 'AI 服务暂时不可用')
  }
  return commitChat(plan)
})

/**
 * 流式问答：没有来源时与后端一样直接返回 JSON；有来源时返回流式计划，由 mock 层按
 * status → delta → done 的顺序模拟。中途停止则不保存（commit 不会被调用）。
 */
mockRoute('POST', '/api/ai/chat/stream', (ctx): AiChatResult | MockStreamPlan => {
  const plan = planChat(ctx)
  if (!plan.failing && plan.references.length === 0) return commitChat(plan)
  return {
    mockStream: true,
    docCount: plan.documents.length,
    platformCount: plan.references.length - plan.documents.length,
    start: () => reserveModelCall(plan),
    text: plan.failing ? '【mock 回答】正在生成…' : plan.answer,
    failure: plan.failing
      ? { code: 5000, message: 'AI 服务暂时不可用', record: () => recordFailure(plan) }
      : undefined,
    commit: () => commitChat(plan)
  }
})

mockRoute('GET', '/api/ai/documents', (ctx) => {
  const user = requireAuth(ctx)
  const clubId = readString(ctx.params, 'clubId')
  const page = Number(ctx.params.page ?? 1)
  const pageSize = Number(ctx.params.pageSize ?? 10)
  if (
    clubId.length > 36 ||
    !Number.isInteger(page) ||
    page < 1 ||
    !Number.isInteger(pageSize) ||
    pageSize < 1 ||
    pageSize > 100
  ) {
    throw new MockError(1003, '请求参数不完整、格式错误或超出允许范围')
  }
  if (clubId) requireClub(clubId)
  const list = retrievable(user, clubId).sort(
    (a, b) => b.uploadedAt.localeCompare(a.uploadedAt) || a.id.localeCompare(b.id)
  )
  return paginate(list, page, pageSize)
})

mockRoute('GET', '/api/ai/documents/search', (ctx) => {
  const user = requireAuth(ctx)
  const keyword = readString(ctx.params, 'keyword').toLowerCase()
  if (!keyword || keyword.length > 200) {
    throw new MockError(1003, '请输入不超过 200 字的关键词')
  }
  const clubId = readString(ctx.params, 'clubId')
  if (clubId) requireClub(clubId)
  const titleMatches: KbDocument[] = []
  const bodyMatches: KbDocument[] = []
  for (const document of retrievable(user, clubId)) {
    if (document.title.toLowerCase().includes(keyword)) {
      titleMatches.push(document)
    } else if (mockDb.kbDocumentText.get(document.id)?.toLowerCase().includes(keyword)) {
      bodyMatches.push(document)
    }
  }
  const list = [...titleMatches, ...bodyMatches].slice(0, 20)
  record(user, 'search', list.length ? 'ok' : 'no_hit', {
    clubId: clubId || null,
    questionLength: keyword.length,
    hitCount: list.length,
    refDocIds: list.map((item) => item.id)
  })
  return list
})

mockRoute('GET', '/api/ai/documents/:id/content', (ctx): KbDocumentContent => {
  const user = requireAuth(ctx)
  const id = ctx.pathParams.id
  if (!retrievable(user, '').some((document) => document.id === id)) {
    throw new MockError(1404, '文档不存在')
  }
  const content = mockDb.kbDocumentText.get(id) ?? ''
  return {
    content,
    ...(Number(ctx.params.chunkIndex) === 0 && content
      ? { highlight: { start: 0, end: Math.min(500, content.length) } }
      : {})
  }
})

mockRoute('GET', '/api/ai/conversations', (ctx) => {
  const user = requireAuth(ctx)
  const list = mockDb.aiConversations
    .filter((item) => item.userId === user.id)
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    .map(summary)
  return paginate(list, ctx.params.page, ctx.params.pageSize ?? 10)
})

mockRoute('GET', '/api/ai/conversations/:id', (ctx): AiConversationDetail => {
  const found = ownConversation(requireAuth(ctx), ctx.pathParams.id)
  return { ...summary(found), messages: found.messages }
})

mockRoute('DELETE', '/api/ai/conversations/:id', (ctx) => {
  const user = requireAuth(ctx)
  const found = ownConversation(user, ctx.pathParams.id)
  mockDb.aiConversations.splice(mockDb.aiConversations.indexOf(found), 1)
  record(user, 'conversation_delete', 'ok', { clubId: found.clubId, conversationId: found.id })
  return null
})

mockRoute('GET', '/api/admin/ai/audit-logs', (ctx) => {
  requireRole(ctx, ['admin'])
  const filters = ['userId', 'clubId', 'action', 'status'] as const
  const from = readString(ctx.params, 'from')
  const to = readString(ctx.params, 'to')
  if ([from, to].some((value) => value && Number.isNaN(Date.parse(value)))) {
    throw new MockError(1003, '时间格式不正确')
  }
  const list = mockDb.aiAuditLogs.filter(
    (item) =>
      filters.every((key) => {
        const value = readString(ctx.params, key)
        return !value || item[key] === value
      }) &&
      (!from || Date.parse(item.createdAt) >= Date.parse(from)) &&
      (!to || Date.parse(item.createdAt) <= Date.parse(to))
  )
  return paginate(list, ctx.params.page, ctx.params.pageSize ?? 10)
})

mockRoute('GET', '/api/ai/quota', (ctx) => {
  const user = requireAuth(ctx)
  const entry = mockDb.aiDailyModelUsage.get(user.id)
  const used = entry?.day === beijingDay.format(Date.now()) ? entry.count : 0
  const local = new Date(Date.now() + 8 * 3600000)
  local.setUTCHours(24, 0, 0, 0)
  const resetsAt = new Date(local.getTime() - 8 * 3600000).toISOString()
  return {
    limit: DAILY_MODEL_LIMIT,
    used,
    remaining: Math.max(0, DAILY_MODEL_LIMIT - used),
    resetsAt
  }
})
