import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import test from 'node:test'

// Use Vite's installed esbuild; no additional test dependency or browser state.
const require = createRequire(import.meta.url)
const { build } = require('esbuild')
const directory = fileURLToPath(new URL('../', import.meta.url))

/** 请求层只用到 ElMessage；用记录器替换 Element Plus */
const stubElementPlus = {
  name: 'stub-element-plus',
  setup(builder) {
    builder.onResolve({ filter: /^element-plus$/ }, () => ({ path: 'ep', namespace: 'stub' }))
    builder.onLoad({ filter: /.*/, namespace: 'stub' }, () => ({
      contents: 'export const ElMessage = { error: (m) => globalThis.toasts.push(m) }'
    }))
  }
}

const compiled = await build({
  stdin: {
    contents: `export { createPinia, setActivePinia } from 'pinia';
    export { useAiChatStore } from './src/stores/aiChat';
    export { useUserStore } from './src/stores/user';
    export { useNotificationStore } from './src/stores/notifications';
    export { markAllNotificationsRead } from './src/api/notification';
    export { chatErrorMessage } from './src/api/ai';
    export { ApiError } from './src/api/request';
    export { checkKbFile } from './src/utils/kbFile';
    export { referenceRoute, referenceText } from './src/utils/aiReference';
    export { formatAuditErrorCode } from './src/utils/format';
    export { setToken } from './src/utils/storage';
    export { mockDb } from './src/mock/db';`,
    resolveDir: directory,
    loader: 'ts'
  },
  bundle: true,
  write: false,
  platform: 'node',
  format: 'cjs',
  alias: { '@': `${directory}src` },
  define: { 'import.meta.env.VITE_USE_MOCK': '"true"', 'import.meta.env.VITE_API_BASE_URL': '""' },
  plugins: [stubElementPlus]
})

async function setup(account = '2024001') {
  const storage = new Map()
  globalThis.toasts = []
  globalThis.localStorage = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key)
  }
  const module = { exports: {} }
  new Function('module', 'exports', 'require', compiled.outputFiles[0].text)(
    module,
    module.exports,
    require
  )
  const app = module.exports
  app.setActivePinia(app.createPinia())
  const user = app.useUserStore()
  await user.login({ account, password: '123456' })
  return { ...app, user, chat: app.useAiChatStore() }
}

test('a failed question stays in the input with a friendly message and no toast', async () => {
  const { chat, mockDb } = await setup()
  const document = mockDb.kbDocuments[0]
  assert.equal(chat.attachDocument(document), true)
  chat.draft = '请模拟故障'
  await chat.send()
  assert.equal(chat.draft, '请模拟故障')
  assert.equal(chat.attachment?.id, document.id)
  assert.equal(chat.sendError, 'AI 服务暂时不可用，请稍后重试')
  assert.equal(chat.messages.length, 0)
  assert.equal(chat.sending, false)
  assert.deepEqual(globalThis.toasts, [])
})

test('a successful question clears the input and can be continued, switched and deleted', async () => {
  const { chat } = await setup()
  chat.draft = '例会什么时候举行'
  await chat.send()
  assert.equal(chat.draft, '')
  assert.deepEqual(
    chat.messages.map((m) => m.role),
    ['user', 'assistant']
  )
  const first = chat.activeId
  chat.draft = '地点呢'
  await chat.send()
  assert.equal(chat.activeId, first)
  assert.equal(chat.messages.length, 4)
  chat.startNew()
  assert.deepEqual([chat.activeId, chat.messages.length], ['', 0])
  await chat.openConversation(first)
  assert.equal(chat.messages.length, 4)
  await chat.removeConversation(first)
  assert.deepEqual([chat.activeId, chat.total, chat.messages.length], ['', 0, 0])
})

test('a first question fixes the club scope and reopening restores it for follow-ups', async () => {
  const { chat, mockDb } = await setup()
  const document = mockDb.kbDocuments[0]
  chat.setClubId('c-1')
  chat.draft = '例会什么时候举行'
  await chat.send()
  const id = chat.activeId
  assert.equal(mockDb.aiConversations.find((item) => item.id === id)?.clubId, 'c-1')
  chat.setClubId('c-2')
  assert.equal(chat.clubId, 'c-1')
  assert.equal(chat.attachDocument({ ...document, clubId: 'c-2' }), false)
  assert.equal(chat.attachDocument(document), true)

  chat.startNew()
  assert.equal(chat.clubId, '')
  assert.equal(chat.attachment, null)
  assert.equal(chat.attachDocument(document), true)
  chat.setClubId('c-2')
  assert.equal(chat.attachment, null)
  assert.equal(chat.attachDocument({ ...document, clubId: 'c-2' }), true)
  const opened = chat.openConversation(id)
  assert.equal(chat.attachment, null)
  assert.equal(chat.attachDocument(document), false)
  await opened
  assert.equal(chat.clubId, 'c-1')
  chat.draft = '地点呢'
  await chat.send()
  assert.equal(chat.activeId, id)
  assert.equal(chat.messages.length, 4)
  assert.equal(mockDb.aiConversations.find((item) => item.id === id)?.messages.length, 4)

  assert.equal(chat.attachDocument(document), true)
  await chat.removeConversation(id)
  assert.equal(chat.clubId, '')
  assert.equal(chat.attachment, null)
})

test('a selected document is reused for follow-ups until removed and checked again on each send', async () => {
  const { chat, mockDb } = await setup()
  const first = mockDb.kbDocuments[0]
  const selected = { ...first, id: 'kb-selected', title: '指定附件.txt' }
  mockDb.kbDocuments.push({ ...first, id: 'kb-other' }, selected)
  mockDb.kbDocumentText.set(selected.id, '这是本轮选定的资料。')

  assert.equal(chat.attachDocument(first), true)
  assert.equal(chat.attachDocument(selected), true)
  assert.deepEqual(chat.attachment, {
    id: selected.id,
    clubId: selected.clubId,
    title: selected.title
  })
  chat.removeAttachment()
  assert.equal(chat.attachment, null)
  assert.equal(chat.attachDocument(selected), true)
  chat.draft = '请概括这份材料'
  await chat.send()
  assert.ok(chat.messages.at(-1).references.some((item) => item.docId === selected.id))
  assert.equal(chat.attachment?.id, selected.id)
  assert.equal(chat.clubId, '')

  chat.draft = '继续聊聊'
  await chat.send()
  assert.equal(chat.messages.length, 4)
  assert.ok(chat.messages.at(-1).references.some((item) => item.docId === selected.id))

  selected.visibility = 'manager'
  chat.draft = '还能查看吗'
  await chat.send()
  assert.ok(chat.sendError)
  assert.equal(chat.messages.length, 4)
  assert.equal(chat.draft, '还能查看吗')

  chat.removeAttachment()
  await chat.send()
  assert.equal(chat.messages.length, 6)
  assert.ok(!chat.messages.at(-1).references.some((item) => item.docId === selected.id))
})

test('stopping the first scoped question keeps its scope, attachment and draft', async () => {
  const { chat, mockDb } = await setup()
  const document = mockDb.kbDocuments[0]
  chat.setClubId('c-1')
  assert.equal(chat.attachDocument(document), true)
  chat.draft = '例会什么时候举行'
  const pending = chat.send()
  chat.setClubId('c-2')
  assert.equal(chat.attachDocument(document), false)
  chat.stop()
  await pending
  assert.equal(chat.activeId, '')
  assert.equal(chat.clubId, 'c-1')
  assert.equal(chat.attachment?.id, document.id)
  assert.equal(chat.draft, '例会什么时候举行')
  assert.equal(mockDb.aiConversations.length, 0)
  chat.setClubId('c-2')
  assert.equal(chat.clubId, 'c-2')
  assert.equal(chat.attachment, null)
})

test('a search result opens an unsent new draft and replaces any previous attachment', async () => {
  const { chat, mockDb } = await setup()
  chat.draft = '例会在哪里举行'
  await chat.send()
  const previousId = chat.activeId
  assert.equal(chat.attachDocument(mockDb.kbDocuments[0]), true)

  const club = mockDb.clubs[0]
  const source = { type: 'club', id: club.id, title: club.name, clubId: club.id }
  chat.draft = '请概括活动信息'
  assert.equal(chat.startWithPlatformSource(source), true)
  assert.equal(chat.activeId, '')
  assert.equal(chat.clubId, club.id)
  assert.equal(chat.draft, '请概括活动信息')
  assert.deepEqual(chat.attachment, source)
  assert.equal(mockDb.aiConversations.length, 1)
  assert.equal(chat.attachDocument(mockDb.kbDocuments[0]), true)
  assert.equal(chat.attachment.id, mockDb.kbDocuments[0].id)
  assert.equal(chat.startWithPlatformSource(source), true)
  await chat.send()
  assert.deepEqual(chat.messages.at(-1).references, [source])
  assert.deepEqual(chat.attachment, source)
  assert.notEqual(chat.activeId, previousId)
  assert.equal(mockDb.aiConversations.find((item) => item.id === previousId).messages.length, 2)
  assert.equal(mockDb.aiConversations.find((item) => item.id === chat.activeId).clubId, club.id)

  chat.draft = '地点呢'
  await chat.send()
  assert.deepEqual(chat.messages.at(-1).references, [source])
  assert.deepEqual(chat.attachment, source)
  await chat.openConversation(previousId)
  assert.equal(chat.attachment, null)
})

test('a platform source remains after stop or failure and clears on session change', async () => {
  const { chat, mockDb, user } = await setup()
  const activity = mockDb.activities[0]
  activity.status = 'finished'
  const source = {
    type: 'activity',
    id: activity.id,
    title: activity.title,
    clubId: activity.clubId
  }
  assert.equal(chat.startWithPlatformSource(source), true)
  chat.draft = '请模拟故障'
  const pending = chat.send()
  assert.equal(chat.startWithPlatformSource(source), false)
  chat.stop()
  await pending
  assert.deepEqual(chat.attachment, source)
  await chat.send()
  assert.deepEqual(chat.attachment, source)
  assert.equal(chat.draft, '请模拟故障')
  await user.logout()
  assert.equal(chat.attachment, null)
})

test('switching accounts clears chat state and drops responses still in flight', async () => {
  const { chat, mockDb, user } = await setup()
  chat.setClubId('c-1')
  chat.draft = '例会什么时候举行'
  await chat.send()
  chat.widgetOpen = true
  assert.equal(chat.attachDocument(mockDb.kbDocuments[0]), true)
  chat.draft = '尚未返回的问题'
  const pending = chat.send()
  await user.logout()
  await pending
  assert.deepEqual(
    [chat.activeId, chat.messages.length, chat.conversations.length, chat.draft, chat.clubId],
    ['', 0, 0, '', '']
  )
  assert.equal(chat.attachment, null)
  assert.deepEqual([chat.sending, chat.widgetOpen, chat.pendingQuestion], [false, false, ''])
})

test('a token changed in another tab cannot send an old draft or attachment', async () => {
  const { chat, mockDb, setToken } = await setup()
  const document = mockDb.kbDocuments[0]
  assert.equal(chat.attachDocument(document), true)
  chat.draft = '这个问题属于之前的账号'
  const nextUser = mockDb.users.find((user) => user.studentNo === '2021002')
  nextUser.token = 'mock-other-tab-session'
  setToken(nextUser.token)

  await chat.send()
  assert.equal(mockDb.aiConversations.length, 0)
  assert.equal(mockDb.aiAuditLogs.length, 0)
  assert.equal(chat.draft, '')
  assert.equal(chat.attachment, null)
  assert.equal(chat.attachDocument(document), false)
})

test('blank or overlong questions are not sent', async () => {
  const { chat, mockDb } = await setup()
  for (const draft of ['   ', '问'.repeat(501)]) {
    chat.draft = draft
    await chat.send()
    assert.equal(chat.draft, draft)
  }
  assert.equal(mockDb.aiConversations.length, 0)
})

test('error messages never expose technical details', async () => {
  const { chatErrorMessage, ApiError } = await setup()
  assert.equal(chatErrorMessage(new ApiError(5000, 'AI 功能暂未启用')), 'AI 功能暂未启用')
  for (const error of [
    new ApiError(5000, 'Traceback: connection to 10.0.0.1 refused'),
    new ApiError(-1, '网络异常，请检查后端服务是否启动'),
    new ApiError(502, '<html>Bad Gateway</html>'),
    new TypeError('x is undefined')
  ]) {
    assert.match(chatErrorMessage(error), /^(AI 服务暂时不可用|网络异常或响应超时)，请稍后重试$/)
  }
  assert.equal(chatErrorMessage(new ApiError(1404, '对话不存在')), '对话不存在')
  assert.equal(
    chatErrorMessage(new ApiError(429, 'Too Many Requests')),
    '今日个人 AI 提问额度已用完，请明天再试'
  )
})

test('files are checked for type and size before uploading', async () => {
  const { checkKbFile } = await setup()
  const limit = 10 * 1024 * 1024
  for (const name of ['a.pdf', 'A.DOCX', 'b.md', 'c.Txt']) {
    assert.equal(checkKbFile({ name, size: limit }), '')
  }
  assert.equal(checkKbFile({ name: 'a.pdf', size: limit + 1 }), '文件不能超过 10 MB')
  assert.equal(checkKbFile({ name: 'a.txt', size: 0 }), '文件不能为空')
  for (const name of ['a.exe', 'a.doc', 'pdf', 'a.txt.zip']) {
    assert.match(checkKbFile({ name, size: 1 }), /仅支持/)
  }
})

test('reference tags show their type and only link to pages that exist', async () => {
  const { referenceRoute, referenceText } = await setup()
  const doc = { type: 'document', id: 'kb-1', docId: 'kb-1', title: '章程.pdf' }
  const club = { type: 'club', id: 'c-1', title: '摄影社', clubId: 'c-1' }
  const activity = { type: 'activity', id: 'a-1', title: '摄影大赛', clubId: 'c-1' }
  const notice = { type: 'notice', id: 'n-1', title: '招新提醒', clubId: 'c-3' }
  const recruitment = { type: 'recruitment', id: 'rc-1', title: '秋招', clubId: 'c-1' }
  assert.equal(referenceText(doc), '文档｜章程.pdf')
  assert.equal(referenceText(club), '社团｜摄影社')
  assert.equal(referenceText(activity), '活动｜摄影大赛')
  assert.equal(referenceText({ type: 'guide', id: 'g-1', title: '报名活动' }), '网站说明｜报名活动')
  assert.deepEqual(referenceRoute(club), { name: 'club-detail', params: { id: 'c-1' } })
  assert.deepEqual(referenceRoute(activity), { name: 'activity-detail', params: { id: 'a-1' } })
  // 公告和招新没有独立页面，跳转所属社团
  assert.deepEqual(referenceRoute(notice), { name: 'club-detail', params: { id: 'c-3' } })
  assert.deepEqual(referenceRoute(recruitment), { name: 'club-detail', params: { id: 'c-1' } })
  assert.equal(referenceRoute({ type: 'notice', id: 'n-2', title: '无社团' }), null)
  assert.equal(referenceRoute(doc), null)
  assert.equal(referenceRoute({ type: 'guide', id: 'g-1', title: '报名活动' }), null)
})

test('audit labels identify an exhausted quota and client interruption', async () => {
  const { formatAuditErrorCode } = await setup()
  assert.equal(formatAuditErrorCode(429), '个人提问额度已用完')
  assert.equal(formatAuditErrorCode(499), '客户端中断')
  assert.equal(formatAuditErrorCode(5000), 5000)
  assert.equal(formatAuditErrorCode(null), '—')
})

test('the club list reference is labelled as such and links to the club plaza', async () => {
  const { referenceRoute, referenceText } = await setup()
  const list = { type: 'club_list', id: 'club-directory', title: '全部社团名单' }
  assert.equal(referenceText(list), '社团名单｜全部社团名单')
  assert.deepEqual(referenceRoute(list), { name: 'club-plaza' })
})


test('notification count refreshes after reads and resets immediately on account changes', async () => {
  const { user, useNotificationStore, markAllNotificationsRead } = await setup()
  const notices = useNotificationStore()
  await notices.refresh()
  assert.equal(notices.unreadCount, 1)
  await markAllNotificationsRead()
  await notices.refresh()
  assert.equal(notices.unreadCount, 0)

  await user.login({ account: '2021002', password: '123456' })
  await notices.refresh()
  assert.equal(notices.unreadCount, 1)

  const previousAccountRefresh = notices.refresh()
  // Synchronous store reset invalidates in-flight reads from the old account.
  user.reset()
  assert.equal(notices.unreadCount, 0)
  await previousAccountRefresh
  assert.equal(notices.unreadCount, 0)
})
