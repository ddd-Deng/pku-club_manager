import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'
import test from 'node:test'

// Use Vite's installed esbuild; no additional test dependency or browser state.
const require = createRequire(import.meta.url)
const { build } = require('esbuild')
const directory = fileURLToPath(new URL('../', import.meta.url))
const compiled = await build({
  stdin: {
    contents: `export { mockDb } from './src/mock/db';
    export { findRoute } from './src/mock/registry';
    import './src/mock/handlers/auth'; import './src/mock/handlers/ai';`,
    resolveDir: directory,
    loader: 'ts'
  },
  bundle: true,
  write: false,
  platform: 'node',
  format: 'cjs',
  alias: { '@': `${directory}src` }
})

function setup() {
  const module = { exports: {} }
  vm.runInNewContext(compiled.outputFiles[0].text, {
    module,
    exports: module.exports,
    crypto: webcrypto,
    Date,
    FormData,
    File,
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} }
  })
  const { mockDb, findRoute } = module.exports
  function call(method, url, token = '', data = {}, params = {}) {
    const matched = findRoute(method, url)
    assert.ok(matched, url)
    return matched.handler({
      method,
      url,
      params,
      data,
      pathParams: matched.pathParams,
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    })
  }
  function login(account) {
    return call('POST', '/api/auth/login', '', { account, password: '123456' }).token
  }
  function visibleLevels(token) {
    const found = call('GET', '/api/ai/documents/search', token, {}, { keyword: '.' })
    return [...new Set(found.map((item) => item.visibility))].sort()
  }
  return { mockDb, call, login, visibleLevels }
}

test('retrieval follows the four visibility levels and gives admin no extra access', () => {
  const { login, visibleLevels, mockDb } = setup()
  assert.deepEqual(visibleLevels(login('2024001')), ['public'])
  assert.deepEqual(visibleLevels(login('admin')), ['public'])
  assert.deepEqual(visibleLevels(login('2021002')), ['manager', 'member', 'officer', 'public'])
  const membership = { id: 'm-t', clubId: 'c-1', userId: 'u-student', name: '林晓', joinedAt: '' }
  mockDb.members.push({ ...membership, role: 'officer' })
  assert.deepEqual(visibleLevels(login('2024001')), ['member', 'officer', 'public'])
  mockDb.members.at(-1).role = 'member'
  assert.deepEqual(visibleLevels(login('2024001')), ['member', 'public'])
})

test('document browsing requires login and lists only current readable metadata', () => {
  const { call, login, mockDb } = setup()
  const student = login('2024001')
  const owner = login('2021002')
  const admin = login('admin')
  const browse = (token, params = {}) => call('GET', '/api/ai/documents', token, {}, params)
  const ids = ({ list }) => Array.from(list, (item) => item.id)

  assert.throws(() => browse(), { code: 401 })
  assert.deepEqual(ids(browse(student)), ['kb-1'])
  assert.deepEqual(ids(browse(admin)), ['kb-1'])
  assert.deepEqual(ids(browse(owner)), ['kb-4', 'kb-3', 'kb-2', 'kb-1'])
  assert.deepEqual(ids(browse(student, { clubId: 'c-1' })), ['kb-1'])
  assert.deepEqual(ids(browse(student, { clubId: 'c-2' })), [])
  assert.throws(() => browse(student, { clubId: 'no-such-club' }), { code: 1404 })
  assert.equal(Object.hasOwn(browse(student).list[0], 'content'), false)

  mockDb.members.push({ clubId: 'c-1', userId: 'u-student', role: 'member' })
  assert.deepEqual(ids(browse(student)), ['kb-2', 'kb-1'])
  mockDb.members.pop()
  assert.deepEqual(ids(browse(student)), ['kb-1'])
  assert.equal(mockDb.aiAuditLogs.length, 0)
})

test('document browsing orders by upload time and id, and paginates the complete match set', () => {
  const { call, login, mockDb } = setup()
  const token = login('2024001')
  const initial = mockDb.kbDocuments[0]
  const recent = '2026-01-02T00:00:00.000Z'
  initial.uploadedAt = '2026-01-01T00:00:00.000Z'
  mockDb.kbDocuments.push(
    { ...initial, id: 'kb-new-b', uploadedAt: recent },
    { ...initial, id: 'kb-new-a', uploadedAt: recent }
  )
  const browse = (params) => call('GET', '/api/ai/documents', token, {}, params)
  const initialPage = browse({})
  assert.deepEqual(
    Array.from(initialPage.list, (item) => item.id),
    ['kb-new-a', 'kb-new-b', 'kb-1']
  )
  assert.deepEqual([initialPage.page, initialPage.pageSize, initialPage.total], [1, 10, 3])
  const secondPage = browse({ page: '2', pageSize: '2' })
  assert.deepEqual(
    Array.from(secondPage.list, (item) => item.id),
    ['kb-1']
  )
  assert.deepEqual([secondPage.page, secondPage.pageSize, secondPage.total], [2, 2, 3])
  assert.equal(browse({ pageSize: 100 }).pageSize, 100)
  assert.equal(browse({ page: 4, pageSize: 2 }).list.length, 0)
  assert.throws(() => browse({ pageSize: 101 }), { code: 1003 })
  assert.throws(() => browse({ page: 0 }), { code: 1003 })
  assert.throws(() => browse({ page: 1.5 }), { code: 1003 })
})

test('document search puts title matches first and scopes body matches to visible documents', () => {
  const { call, login, mockDb } = setup()
  const student = login('2024001')
  const owner = login('2021002')
  const admin = login('admin')
  const searchIds = (token, keyword, clubId) =>
    Array.from(
      call('GET', '/api/ai/documents/search', token, {}, { keyword, clubId }),
      (item) => item.id
    )

  assert.deepEqual(searchIds(student, '周五例会', 'c-1'), ['kb-1'])
  assert.deepEqual(searchIds(student, '周五例会', 'c-2'), [])
  assert.deepEqual(searchIds(student, '公章', 'c-1'), [])
  assert.deepEqual(searchIds(admin, '公章', 'c-1'), [])
  assert.deepEqual(searchIds(owner, '公章', 'c-1'), ['kb-4'])

  mockDb.kbDocuments.push({ ...mockDb.kbDocuments[0], id: 'kb-title', title: '周五例会通知.txt' })
  assert.deepEqual(searchIds(student, '周五例会', 'c-1'), ['kb-title', 'kb-1'])
})

test('admin lists all metadata and may upload; students may not', async () => {
  const { call, login, mockDb } = setup()
  const admin = login('admin')
  assert.equal(call('GET', '/api/kb/documents', admin).total, mockDb.kbDocuments.length)
  const form = new FormData()
  form.append('file', new File(['演示内容'], '演示.txt'))
  form.append('visibility', 'manager')
  form.append('clubId', 'c-1')
  assert.equal((await call('POST', '/api/kb/documents', admin, form)).visibility, 'manager')
  await assert.rejects(() => call('POST', '/api/kb/documents', login('2024001'), form), /无权限/)
  assert.equal(mockDb.aiAuditLogs[0].status, 'denied')
})

test('document preview requires login and uses current document visibility', () => {
  const { call, login, mockDb } = setup()
  const student = login('2024001')
  const owner = login('2021002')
  const admin = login('admin')
  const preview = (id, token) => call('GET', `/api/ai/documents/${id}/content`, token)
  const notFound = { code: 1404, message: '文档不存在' }

  assert.throws(() => preview('kb-1'), { code: 401 })
  assert.match(preview('kb-1', student).content, /周五例会/)
  assert.throws(() => preview('kb-2', student), notFound)
  assert.throws(() => preview('kb-4', admin), notFound)
  assert.throws(() => preview('kb-missing', student), notFound)
  assert.match(preview('kb-4', owner).content, /公章/)

  const membership = { clubId: 'c-1', userId: 'u-student', role: 'member' }
  mockDb.members.push(membership)
  assert.match(preview('kb-2', student).content, /相机/)
  mockDb.members.pop()
  assert.throws(() => preview('kb-2', student), notFound)
  assert.equal(mockDb.aiAuditLogs.length, 0)

  call('DELETE', '/api/kb/documents/kb-1', owner)
  assert.throws(() => preview('kb-1', student), notFound)
  assert.equal(mockDb.kbDocumentText.has('kb-1'), false)
})

test('mock previews uploaded text literally and leaves other uploaded formats without content', async () => {
  const { call, login } = setup()
  const owner = login('2021002')
  const text = '# 章程\n\n这里的 <strong> 是示例文字。'

  async function upload(name, contents) {
    const form = new FormData()
    form.append('file', new File([contents], name))
    form.append('visibility', 'public')
    return call('POST', '/api/kb/documents', owner, form)
  }

  const doc = await upload('演示.md', text)
  const pdf = await upload('演示.pdf', 'mock pdf data')
  const preview = (id) => call('GET', `/api/ai/documents/${id}/content`, owner)
  assert.equal(preview(doc.id).content, text)
  assert.equal(preview(pdf.id).content, '')
  assert.equal(Object.hasOwn(doc, 'content'), false)

  const question = '概括这份资料'
  const answer = call('POST', '/api/ai/chat', owner, { question, documentId: doc.id })
  assert.deepEqual(
    Array.from(answer.references, (item) => item.id),
    [doc.id]
  )
  assert.throws(
    () => call('POST', '/api/ai/chat/stream', owner, { question, documentId: pdf.id }),
    {
      code: 1003,
      message: '这份文档没有可用于问答的文字'
    }
  )
})

test('both chat endpoints use only the attached document and still include matching platform sources', () => {
  for (const endpoint of ['/api/ai/chat', '/api/ai/chat/stream']) {
    const { call, login, mockDb } = setup()
    const owner = login('2021002')
    const question = '请结合这份资料说明怎么注册账号'
    const response = call('POST', endpoint, owner, {
      question,
      clubId: 'c-1',
      documentId: ' kb-4 '
    })
    if (endpoint.endsWith('/stream')) {
      assert.equal(response.mockStream, true)
      assert.deepEqual([response.docCount, response.platformCount], [1, 1])
      assert.equal(mockDb.aiAuditLogs.length, 0)
    }
    const result = response.mockStream ? response.commit() : response
    assert.match(result.answer, /固定回答/)
    assert.deepEqual(
      Array.from(result.references, (item) => item.id),
      ['kb-4', 'guide-account']
    )
    const [record] = mockDb.aiAuditLogs
    assert.equal(record.hitCount, 2)
    assert.equal(record.questionLength, question.length)
    assert.deepEqual(Array.from(record.refDocIds), ['kb-4'])
    assert.equal(mockDb.aiConversations[0].messages[0].content, question)

    const { conversationId } = result
    const followUp = call('POST', endpoint, owner, { question: '下一问', conversationId })
    const next = followUp.mockStream ? followUp.commit() : followUp
    assert.equal(next.conversationId, conversationId)
    assert.deepEqual(
      Array.from(next.references, (item) => item.id),
      ['kb-1', 'kb-2']
    )
  }
})

test('both chat endpoints validate attachment ids and current access', () => {
  for (const endpoint of ['/api/ai/chat', '/api/ai/chat/stream']) {
    const { call, login, mockDb } = setup()
    const student = login('2024001')
    const owner = login('2021002')
    const admin = login('admin')
    const ask = (token, documentId, extra = {}) =>
      call('POST', endpoint, token, { question: '概括这份资料', documentId, ...extra })
    const notFound = { code: 1404, message: '文档不存在或不可查看' }

    assert.throws(() => ask('', 'kb-1'), { code: 401 })
    for (const invalid of [null, 1, '', '  ', 'x'.repeat(37)]) {
      assert.throws(() => ask(owner, invalid), { code: 1003 })
    }
    assert.throws(() => ask(student, 'kb-2'), notFound)
    assert.throws(() => ask(admin, 'kb-4'), notFound)
    assert.throws(() => ask(owner, 'no-such-document'), notFound)
    assert.throws(() => ask(owner, 'kb-4', { clubId: 'c-2' }), notFound)
    assert.equal(mockDb.aiAuditLogs.length, 0)

    mockDb.members.push({ clubId: 'c-1', userId: 'u-student', role: 'member' })
    const response = ask(student, 'kb-2', { clubId: 'c-1' })
    const result = response.mockStream ? response.commit() : response
    assert.equal(result.references[0].id, 'kb-2')
    mockDb.members.pop()
    assert.throws(() => ask(student, 'kb-2', { conversationId: result.conversationId }), notFound)

    const other = { ...mockDb.kbDocuments[0], id: 'other-club-doc', clubId: 'c-2' }
    mockDb.kbDocuments.push(other)
    mockDb.kbDocumentText.set(other.id, '另一个社团的公开资料')
    assert.throws(() => ask(student, other.id, { conversationId: result.conversationId }), notFound)
    call('DELETE', '/api/kb/documents/kb-1', owner)
    assert.throws(() => ask(student, 'kb-1'), notFound)
  }
})

test('both chat endpoints resolve exactly the selected public platform source', () => {
  for (const endpoint of ['/api/ai/chat', '/api/ai/chat/stream']) {
    const { call, login, mockDb } = setup()
    const student = login('2024001')
    const admin = login('admin')
    const activity = mockDb.activities[0]
    activity.status = 'finished'
    const platformSource = { type: 'activity', id: activity.id }
    const ask = (token, source, fields = {}) =>
      call('POST', endpoint, token, {
        question: '活动怎么报名',
        platformSource: source,
        ...fields
      })
    const notFound = { code: 1404, message: '来源不存在或不可查看' }
    const invalid = [
      null,
      { type: 'notice', id: activity.id },
      { type: 'activity', id: ' ' },
      { ...platformSource, title: '客户端标题' }
    ]
    for (const source of invalid) {
      assert.throws(() => ask(student, source), { code: 1003 })
    }
    assert.throws(() => ask(student, platformSource, { documentId: 'kb-1' }), { code: 1003 })
    assert.throws(() => ask(admin, { type: 'activity', id: 'missing' }), notFound)
    const otherClub = mockDb.clubs.find((item) => item.id !== activity.clubId)
    assert.throws(() => ask(admin, platformSource, { clubId: otherClub.id }), notFound)
    assert.equal(mockDb.aiDailyModelUsage.size, 0)

    const response = ask(student, platformSource, { clubId: activity.clubId })
    if (response.mockStream) {
      assert.deepEqual([response.docCount, response.platformCount], [0, 1])
      response.start()
    }
    const result = response.mockStream ? response.commit() : response
    assert.deepEqual(
      Array.from(result.references, ({ type, id }) => [type, id]),
      [['activity', activity.id]]
    )
    assert.equal(mockDb.aiAuditLogs[0].hitCount, 1)
    assert.equal(mockDb.aiAuditLogs[0].refDocIds.length, 0)

    const { conversationId } = result
    assert.throws(
      () => ask(student, { type: 'club', id: otherClub.id }, { conversationId }),
      notFound
    )
    for (const status of ['draft', 'unpublished']) {
      activity.status = status
      assert.throws(() => ask(student, platformSource, { conversationId }), notFound)
      assert.throws(() => ask(admin, platformSource), notFound)
    }
    mockDb.activities.shift()
    assert.throws(() => ask(admin, platformSource), notFound)
  }
})

test('conversations belong to their creator and audit logs are admin only', () => {
  const { call, login, mockDb } = setup()
  const student = login('2024001')
  const admin = login('admin')
  const question = '特征问题-7f3a'
  const { conversationId } = call('POST', '/api/ai/chat', student, { question })
  const url = `/api/ai/conversations/${conversationId}`
  assert.equal(call('GET', url, student).messages.length, 2)
  assert.throws(() => call('GET', url, admin), /对话不存在/)
  assert.throws(() => call('DELETE', url, admin), /对话不存在/)
  assert.throws(() => call('GET', '/api/admin/ai/audit-logs', student), /无权限/)
  assert.ok(call('GET', '/api/admin/ai/audit-logs', admin).total >= 1)
  assert.ok(!JSON.stringify(mockDb.aiAuditLogs).includes(question))
})

test('references carry a type; platform sources are identical for every role and hide non-public activities', () => {
  const { call, login, mockDb } = setup()
  const later = new Date(Date.now() + 3 * 86400000).toISOString()
  const earlier = new Date(Date.now() - 86400000).toISOString()
  const base = mockDb.activities[0]
  mockDb.activities.push(
    {
      ...base,
      id: 'a-draft',
      title: '草稿活动',
      status: 'draft',
      startTime: later,
      endTime: later
    },
    { ...base, id: 'a-old', title: '已结束活动', status: 'published', endTime: earlier }
  )
  const ask = (account, question) =>
    call('POST', '/api/ai/chat', login(account), { question }).references
  const platform = (references) => references.filter((item) => item.type !== 'document')

  const student = platform(ask('2024001', '近期有什么活动'))
  assert.ok(student.length > 0 && student.every((item) => item.type === 'activity'))
  assert.deepEqual(platform(ask('admin', '近期有什么活动')), student)
  assert.deepEqual(platform(ask('2021002', '近期有什么活动')), student)
  assert.ok(!student.some((item) => ['a-draft', 'a-old'].includes(item.id)))

  const listed = platform(ask('2024001', '有哪些社团'))
  // 命中的社团多于详细介绍的上限时，另附一条社团名单
  assert.equal(
    listed
      .filter((item) => item.type === 'club_list')
      .map((item) => item.id)
      .join(','), // 数组来自 vm 沙箱，按字符串比较
    'club-directory'
  )
  const clubs = listed.filter((item) => item.type !== 'club_list')
  assert.ok(
    clubs.length > 0 && clubs.every((item) => item.type === 'club' && item.clubId === item.id)
  )
  const documents = ask('2021002', '例会').filter((item) => item.type === 'document')
  assert.ok(documents.length > 0 && documents.every((item) => item.docId === item.id))
  assert.equal(platform(ask('2024001', '你好')).length, 0) // 数组来自 vm 沙箱，按长度比较
  const guide = platform(ask('2024001', '怎么注册账号'))
  assert.equal(guide.length, 1)
  assert.equal(guide[0].type, 'guide')
  assert.equal(guide[0].clubId, undefined)
  assert.equal(platform(ask('2024001', '怎么使用')).length, 0) // 泛词单独出现不触发
})

test('daily quota is per account, shared by chat modes, and resets at Beijing midnight', (t) => {
  let instant = Date.parse('2026-12-06T15:59:59.999Z')
  t.mock.method(Date, 'now', () => instant)
  const { call, login, mockDb } = setup()
  const student = login('2024001')
  const admin = login('admin')
  const sync = '/api/ai/chat'
  const stream = '/api/ai/chat/stream'
  const ask = (route, token = student, data = {}) =>
    call('POST', route, token, { question: '例会', clubId: 'c-1', ...data })
  const usage = () => mockDb.aiDailyModelUsage.get('u-student')

  assert.throws(() => ask(sync, student, { question: ' ' }), { code: 1003 })
  assert.equal(usage(), undefined)
  for (let attempt = 0; attempt < 18; attempt += 1) {
    assert.ok(ask(sync).references.length > 0)
  }
  assert.throws(() => ask(sync, student, { question: '例会模拟故障' }), { code: 5000 })
  assert.equal(usage().count, 19)

  const last = ask(stream)
  assert.equal(usage().count, 19)
  last.start()
  const { conversationId } = last.commit()
  const yesterday = usage().day
  assert.equal(usage().count, 20)

  const exhausted = { code: 429, message: '今日个人 AI 提问额度已用完，请明天再试' }
  assert.throws(() => ask(sync), exhausted)
  assert.throws(() => ask(stream, student, { conversationId }).start(), exhausted)
  const [denial] = mockDb.aiAuditLogs
  assert.deepEqual(
    [denial.status, denial.errorCode, denial.hitCount, denial.model],
    ['denied', 429, 0, null]
  )
  assert.deepEqual(Array.from(denial.refDocIds), [])
  assert.equal(denial.conversationId, conversationId)

  for (const route of [sync, stream]) {
    const noSources = ask(route, student, { question: '火星基地气象', clubId: 'c-2' })
    assert.match(noSources.answer, /没有找到相关内容/)
    assert.equal(usage().count, 20)
  }
  assert.ok(ask(sync, admin).references.length > 0)
  assert.equal(mockDb.aiDailyModelUsage.get('u-admin').count, 1)

  instant += 1
  assert.ok(ask(sync).references.length > 0)
  assert.equal(usage().count, 1)
  assert.notEqual(usage().day, yesterday)
})

test('doc replacement retires old references, preserves access and permits visibility edits', async () => {
  const { call, login } = setup()
  const owner = login('2021002'),
    student = login('2024001')
  const form = new FormData()
  form.append('file', new File(['new terms'], 'new.txt'))
  form.append('clubId', 'c-1')
  form.append('visibility', 'manager')
  form.append('replaceId', 'kb-1')
  const updated = await call('POST', '/api/kb/documents', owner, form)
  assert.notEqual(updated.id, 'kb-1')
  assert.equal(updated.visibility, 'public')
  const path = '/api/ai/documents/' + updated.id + '/content'
  const content = call('GET', path, student, {}, { chunkIndex: 0 })
  assert.equal(content.content.slice(content.highlight.start, content.highlight.end), 'new terms')
  assert.throws(() => call('GET', '/api/ai/documents/kb-1/content', student), { code: 1404 })
  const edit = new FormData()
  edit.append('visibility', 'manager')
  const endpoint = '/api/kb/documents/' + updated.id + '/visibility'
  assert.throws(() => call('PUT', endpoint, student, edit), { code: 403 })
  call('PUT', endpoint, owner, edit)
  assert.throws(() => call('GET', path, student), { code: 1404 })
  assert.equal(call('GET', path, owner).content, 'new terms')
})
