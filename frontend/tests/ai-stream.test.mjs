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

globalThis.toasts = []
globalThis.localStorage = {
  getItem: () => null,
  setItem: () => undefined,
  removeItem: () => undefined
}

async function bundle(contents, mock) {
  const result = await build({
    stdin: { contents, resolveDir: directory, loader: 'ts' },
    bundle: true,
    write: false,
    platform: 'node',
    format: 'cjs',
    alias: { '@': `${directory}src` },
    define: {
      'import.meta.env.VITE_USE_MOCK': mock ? '"true"' : '"false"',
      'import.meta.env.VITE_API_BASE_URL': '"http://api.test"'
    },
    plugins: [stubElementPlus]
  })
  const module = { exports: {} }
  new Function('module', 'exports', 'require', result.outputFiles[0].text)(
    module,
    module.exports,
    require
  )
  return module.exports
}

const real = await bundle(
  `export { SseParser, readEvents, StreamIdleError, isAbortError } from './src/utils/sse';
  export { chatStream } from './src/api/ai';
  export { ApiError, requestStream, setUnauthorizedHandler } from './src/api/request';`,
  false
)
const mocked = await bundle(
  `export { createPinia, setActivePinia } from 'pinia';
  export { useAiChatStore } from './src/stores/aiChat';
  export { useUserStore } from './src/stores/user';
  export { setToken } from './src/utils/storage';
  export { mockDb } from './src/mock/db';
  export { dispatchMockStream } from './src/mock';`,
  true
)

const encoder = new TextEncoder()
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

function memoryStorage(initial = {}) {
  const storage = new Map(Object.entries(initial))
  globalThis.toasts = []
  globalThis.localStorage = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key)
  }
  return storage
}

/** 按给定的字节块（可带延迟）逐个送出的 ReadableStream */
function streamOf(pieces, { delay = 0, never = false } = {}) {
  let index = 0
  return new ReadableStream({
    async pull(controller) {
      if (index >= pieces.length) {
        if (never) await new Promise(() => undefined)
        controller.close()
        return
      }
      if (delay) await sleep(delay)
      const piece = pieces[index++]
      controller.enqueue(typeof piece === 'string' ? encoder.encode(piece) : piece)
    }
  })
}

function sse(event, data) {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' }
  })
}

function eventResponse(body) {
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
}

// ---- SSE 解析 -------------------------------------------------------------

test('parser yields the same events however the text is cut', () => {
  const text = ': ping\n\n' + sse('delta', { text: '社团' }) + sse('done', { answer: '好' })
  const expected = [
    { event: 'delta', data: '{"text":"社团"}' },
    { event: 'done', data: '{"answer":"好"}' }
  ]
  for (let cut = 0; cut <= text.length; cut++) {
    const parser = new real.SseParser()
    const got = [...parser.push(text.slice(0, cut)), ...parser.push(text.slice(cut))]
    assert.deepEqual(got, expected, `cut at ${cut}`)
  }
  const parser = new real.SseParser()
  const chars = [...text].flatMap((char) => parser.push(char))
  assert.deepEqual(chars, expected)
})

test('parser handles CRLF, a lone CR split across chunks, multi-line data and comments', () => {
  const crlf = new real.SseParser()
  assert.deepEqual(crlf.push('event: a\r\ndata: 1\r\n\r\n'), [{ event: 'a', data: '1' }])
  const split = new real.SseParser()
  assert.deepEqual(
    [
      ...split.push('event: a\r'),
      ...split.push('\ndata: 1\r'),
      ...split.push('\n\r'),
      ...split.push('\n')
    ],
    [{ event: 'a', data: '1' }]
  )
  const multi = new real.SseParser()
  assert.deepEqual(multi.push('data: x\ndata: y\n\n: just a comment\n\n'), [
    { event: 'message', data: 'x\ny' }
  ])
})

test('multi-byte characters split across byte chunks stay intact', async () => {
  const bytes = encoder.encode(sse('delta', { text: '社团例会' }))
  const cut = bytes.indexOf(0xe4) + 1 // 落在“社”的三个字节中间
  const events = []
  await real.readEvents(
    streamOf([bytes.slice(0, cut), bytes.slice(cut, cut + 1), bytes.slice(cut + 1)]),
    (event) => events.push(event),
    { idleMs: 1000 }
  )
  assert.deepEqual(events, [{ event: 'delta', data: '{"text":"社团例会"}' }])
})

// ---- 空闲超时与心跳 ---------------------------------------------------------

test('heartbeat-only comments keep the stream alive past the idle limit', async () => {
  // 总时长 360ms 远超 120ms 的空闲上限，但每 40ms 就有一次心跳
  const pieces = Array.from({ length: 9 }, () => ': ping\n\n')
  pieces.push(sse('done', { answer: '好' }))
  const events = []
  await real.readEvents(streamOf(pieces, { delay: 40 }), (event) => events.push(event), {
    idleMs: 120
  })
  assert.deepEqual(events, [{ event: 'done', data: '{"answer":"好"}' }])
})

test('silence longer than the limit is a timeout', async () => {
  const started = Date.now()
  await assert.rejects(
    real.readEvents(streamOf([sse('status', { stage: 'generating' })], { never: true }), () => {}, {
      idleMs: 80
    }),
    (error) => error instanceof real.StreamIdleError
  )
  assert.ok(Date.now() - started < 1000)
})

test('requestStream reports an idle timeout as a plain network-style error', async () => {
  memoryStorage()
  globalThis.fetch = async () => eventResponse(streamOf([': ping\n\n'], { never: true }))
  await assert.rejects(
    real.requestStream(
      { method: 'POST', url: '/api/ai/chat/stream', silent: true },
      () => {},
      undefined,
      80
    ),
    (error) =>
      error instanceof real.ApiError &&
      error.code === -1 &&
      error.message === '响应超时，请稍后重试'
  )
})

test('requestStream does not time out while only heartbeats arrive', async () => {
  memoryStorage()
  const pieces = [...Array.from({ length: 8 }, () => ': ping\n\n'), sse('done', { answer: '好' })]
  globalThis.fetch = async () => eventResponse(streamOf(pieces, { delay: 40 }))
  const seen = []
  await real.requestStream(
    { method: 'POST', url: '/api/ai/chat/stream', silent: true },
    (event, data) => seen.push([event, data]),
    undefined,
    120
  )
  assert.deepEqual(seen, [['done', { answer: '好' }]])
})

test('aborting stops reading and rejects with AbortError', async () => {
  memoryStorage()
  const controller = new AbortController()
  globalThis.fetch = async (_url, init) => {
    init.signal.addEventListener('abort', () => undefined)
    return eventResponse(streamOf([sse('delta', { text: '一' })], { never: true }))
  }
  const pending = real.requestStream(
    { method: 'POST', url: '/api/ai/chat/stream', silent: true },
    () => controller.abort(),
    controller.signal,
    5000
  )
  await assert.rejects(pending, (error) => real.isAbortError(error))
})

// ---- requestStream 对 JSON 响应的处理 -----------------------------------------

test('HTTP 503 JSON (AI not enabled) becomes an ApiError with the business code', async () => {
  memoryStorage()
  globalThis.fetch = async () =>
    jsonResponse({ code: 5000, message: 'AI 功能暂未启用', data: null }, 503)
  await assert.rejects(
    real.chatStream({ question: '你好' }),
    (error) =>
      error instanceof real.ApiError && error.code === 5000 && error.message === 'AI 功能暂未启用'
  )
  assert.deepEqual(globalThis.toasts, [])
})

test('HTTP 200 JSON envelope: success is the direct answer, failure is an ApiError', async () => {
  memoryStorage()
  const data = { conversationId: 'c1', answer: '没有相关内容', references: [] }
  globalThis.fetch = async () => jsonResponse({ code: 0, message: 'ok', data })
  assert.deepEqual(await real.chatStream({ question: '你好' }), { ...data, truncated: false })
  globalThis.fetch = async () => jsonResponse({ code: 1404, message: '对话不存在', data: null })
  await assert.rejects(
    real.chatStream({ question: '你好', conversationId: 'x' }),
    (error) => error instanceof real.ApiError && error.code === 1404
  )
})

test('HTTP 401 clears the token and calls the unauthorized handler', async () => {
  const storage = memoryStorage({ campus_club_token: 'abc' })
  let called = 0
  real.setUnauthorizedHandler(() => (called += 1))
  globalThis.fetch = async () => jsonResponse({ code: 401, message: '登录已失效', data: null }, 401)
  await assert.rejects(real.chatStream({ question: '你好' }), (error) => error.code === 401)
  assert.equal(called, 1)
  assert.equal([...storage.values()].includes('abc'), false)
})

test('an HTML error page or a dropped connection is a generic network error', async () => {
  memoryStorage()
  globalThis.fetch = async () => new Response('<html>Bad Gateway</html>', { status: 502 })
  await assert.rejects(real.chatStream({ question: '你好' }), (error) => error.code === -1)
  globalThis.fetch = async () => {
    throw new TypeError('fetch failed: 10.0.0.1 refused')
  }
  await assert.rejects(
    real.chatStream({ question: '你好' }),
    (error) => error.code === -1 && !error.message.includes('10.0.0.1')
  )
})

test('request carries the bearer token and a JSON body', async () => {
  memoryStorage()
  globalThis.localStorage.setItem('campus_club_token', 'tok')
  let seen
  globalThis.fetch = async (url, init) => {
    seen = { url, init }
    return jsonResponse({
      code: 0,
      message: 'ok',
      data: { conversationId: 'c', answer: 'a', references: [] }
    })
  }
  await real.chatStream({ question: '问题', conversationId: 'c' })
  assert.equal(seen.url, 'http://api.test/api/ai/chat/stream')
  assert.equal(seen.init.method, 'POST')
  assert.equal(seen.init.headers.Authorization, 'Bearer tok')
  assert.deepEqual(JSON.parse(seen.init.body), { question: '问题', conversationId: 'c' })
})

// ---- chatStream 事件 ---------------------------------------------------------

test('chatStream passes status and delta events on and returns the done result', async () => {
  memoryStorage()
  const done = {
    conversationId: 'c1',
    answer: '例会每周三。',
    references: [{ type: 'document', id: 'd1', docId: 'd1', title: 'a.txt' }],
    truncated: true
  }
  globalThis.fetch = async () =>
    eventResponse(
      streamOf([
        sse('status', { stage: 'retrieved', docCount: 1, platformCount: 0 }),
        sse('status', { stage: 'generating' }),
        ': ping\n\n',
        sse('delta', { text: '例会' }),
        sse('delta', { text: '每周三。' }),
        sse('done', done)
      ])
    )
  const statuses = []
  let text = ''
  const result = await real.chatStream(
    { question: '例会' },
    { onStatus: (s) => statuses.push(s), onDelta: (t) => (text += t) }
  )
  assert.deepEqual(statuses, [
    { stage: 'retrieved', docCount: 1, platformCount: 0 },
    { stage: 'generating' }
  ])
  assert.equal(text, '例会每周三。')
  assert.deepEqual(result, done)
})

test('an error event is an ApiError; a stream that ends without done is a broken connection', async () => {
  memoryStorage()
  globalThis.fetch = async () =>
    eventResponse(
      streamOf([
        sse('delta', { text: '前半' }),
        sse('error', { code: 5000, message: 'AI 服务暂时不可用' })
      ])
    )
  await assert.rejects(
    real.chatStream({ question: '你好' }),
    (error) => error.code === 5000 && error.message === 'AI 服务暂时不可用'
  )
  globalThis.fetch = async () => eventResponse(streamOf([sse('delta', { text: '前半' })]))
  await assert.rejects(real.chatStream({ question: '你好' }), (error) => error.code === -1)
})

// ---- store（mock 模式）：增量、停止、错误 -----------------------------------------

async function setup(account = '2024001') {
  const storage = new Map()
  globalThis.toasts = []
  globalThis.localStorage = {
    getItem: (key) => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: (key) => storage.delete(key)
  }
  // mock 数据库是模块级单例：每个用例从没有对话开始
  mocked.mockDb.aiConversations.splice(0)
  mocked.mockDb.aiAuditLogs?.splice(0)
  mocked.mockDb.aiDailyModelUsage.clear()
  mocked.setActivePinia(mocked.createPinia())
  const user = mocked.useUserStore()
  await user.login({ account, password: '123456' })
  return { user, chat: mocked.useAiChatStore(), mockDb: mocked.mockDb }
}

/** 发送期间每 10ms 采样一次进度与增量 */
function sample(chat) {
  const samples = []
  const timer = setInterval(
    () =>
      samples.push({
        text: chat.streamText,
        status: chat.streamStatus ? { ...chat.streamStatus } : null,
        sending: chat.sending
      }),
    10
  )
  return { samples, stop: () => clearInterval(timer) }
}

test('text arrives incrementally with progress, then the final answer replaces it', async () => {
  const { chat } = await setup()
  chat.draft = '例会什么时候举行'
  const probe = sample(chat)
  await chat.send()
  probe.stop()
  const texts = probe.samples.map((item) => item.text).filter(Boolean)
  assert.ok(new Set(texts).size >= 3, '应当看到逐步变长的文字')
  for (let i = 1; i < texts.length; i++) assert.ok(texts[i].startsWith(texts[i - 1]))
  const stages = probe.samples.map((item) => item.status?.stage).filter(Boolean)
  assert.ok(stages.includes('retrieved') || stages.includes('generating'))
  assert.ok(probe.samples.some((item) => item.status && item.status.docCount > 0))
  // 完成后：最终回答入列、增量与进度清空、输入框清空
  const answer = chat.messages.at(-1)
  assert.equal(answer.role, 'assistant')
  assert.match(answer.content, /^【mock 回答】/)
  assert.ok(answer.references.length > 0)
  assert.equal(texts.at(-1), answer.content.slice(0, texts.at(-1).length))
  assert.deepEqual(
    [chat.streamText, chat.streamStatus, chat.sending, chat.draft],
    ['', null, false, '']
  )
  assert.equal(answer.truncated, undefined)
  await sleep(600) // 成功后会后台刷新对话列表，等它结束再进入下一个用例
})

test('stop discards the partial text, keeps the question and saves nothing', async () => {
  const { chat, mockDb } = await setup()
  chat.draft = '例会什么时候举行'
  const sending = chat.send()
  const deadline = Date.now() + 3000
  while (!chat.streamText && Date.now() < deadline) await sleep(5)
  assert.ok(chat.streamText, '停止前应已有部分文字')
  chat.stop()
  await sending
  assert.deepEqual(
    [chat.sending, chat.streamText, chat.pendingQuestion, chat.draft, chat.messages.length],
    [false, '', '', '例会什么时候举行', 0]
  )
  assert.match(chat.sendNotice, /已停止生成/)
  assert.equal(chat.sendError, '')
  assert.equal(mockDb.aiConversations.length, 0)
  assert.equal(mockDb.aiDailyModelUsage.get('u-student').count, 1)
  // 可以直接重新发送
  await chat.send()
  assert.equal(chat.messages.length, 2)
  assert.equal(chat.sendNotice, '')
  assert.equal(mockDb.aiConversations.length, 1)
  assert.equal(mockDb.aiDailyModelUsage.get('u-student').count, 2)
  await sleep(600)
})

test('an error during the stream keeps the question, shows a fixed message and drops the text', async () => {
  const { chat, mockDb } = await setup()
  chat.draft = '请模拟故障'
  await chat.send()
  assert.equal(chat.draft, '请模拟故障')
  assert.equal(chat.sendError, 'AI 服务暂时不可用，请稍后重试')
  assert.deepEqual([chat.messages.length, chat.streamText, chat.sending], [0, '', false])
  assert.equal(mockDb.aiConversations.length, 0)
  assert.equal(mockDb.aiDailyModelUsage.get('u-student').count, 1)
  assert.deepEqual(globalThis.toasts, [])
})

test('a no-source mock request uses its initial account and returns direct JSON', async () => {
  const { mockDb, user } = await setup()
  const empty = mockDb.clubs.find(
    (club) => !mockDb.kbDocuments.some((document) => document.clubId === club.id)
  )
  assert.ok(empty, '需要一个没有知识库文档的社团')
  const studentToken = user.token
  await user.login({ account: 'admin', password: '123456' })
  const adminToken = user.token
  mocked.setToken(studentToken)

  const events = []
  const pending = mocked.dispatchMockStream(
    {
      method: 'POST',
      url: '/api/ai/chat/stream',
      data: { question: '火星基地气象', clubId: empty.id }
    },
    (event) => events.push(event)
  )
  mocked.setToken(adminToken)
  const envelope = await pending
  assert.equal(envelope.code, 0)
  assert.deepEqual(envelope.data.references, [])
  assert.match(envelope.data.answer, /没有找到相关内容/)
  assert.deepEqual(events, [])
  assert.equal(mockDb.aiConversations.length, 1) // 与后端一致：无来源的回答也保存
  assert.equal(mockDb.aiConversations[0].userId, 'u-student')
  assert.equal(mockDb.aiAuditLogs[0].userId, 'u-student')
})

test('aborting a no-source mock request during delay saves nothing', async () => {
  const { mockDb } = await setup()
  const empty = mockDb.clubs.find(
    (club) => !mockDb.kbDocuments.some((document) => document.clubId === club.id)
  )
  assert.ok(empty, '需要一个没有知识库文档的社团')
  const controller = new AbortController()
  const pending = mocked.dispatchMockStream(
    {
      method: 'POST',
      url: '/api/ai/chat/stream',
      data: { question: '火星基地气象', clubId: empty.id }
    },
    () => assert.fail('取消的请求不应产生事件'),
    controller.signal
  )
  controller.abort()
  await assert.rejects(pending, { name: 'AbortError' })
  assert.equal(mockDb.aiConversations.length, 0)
  assert.equal(mockDb.aiAuditLogs.length, 0)
})

test('switching accounts aborts a stream in flight and drops its result', async () => {
  const { chat, user, mockDb } = await setup()
  chat.draft = '例会什么时候举行'
  const pending = chat.send()
  await sleep(300)
  await user.logout()
  await pending
  assert.deepEqual(
    [
      chat.activeId,
      chat.messages.length,
      chat.draft,
      chat.sending,
      chat.streamText,
      chat.sendNotice
    ],
    ['', 0, '', false, '', '']
  )
  assert.equal(mockDb.aiConversations.length, 0)
})

test('stopping the stream before generation does not count toward quota', async () => {
  const { mockDb } = await setup()
  const controller = new AbortController()
  const events = []
  const pending = mocked.dispatchMockStream(
    { method: 'POST', url: '/api/ai/chat/stream', data: { question: '例会时间' } },
    (event, data) => {
      events.push(data.stage ?? event)
      if (data.stage === 'retrieved') controller.abort()
    },
    controller.signal
  )
  await assert.rejects(pending, { name: 'AbortError' })
  assert.deepEqual(events, ['retrieved'])
  assert.equal(mockDb.aiDailyModelUsage.size, 0)
  assert.equal(mockDb.aiConversations.length, 0)
})

test('an exhausted stream emits an error before generation and keeps the draft', async () => {
  const { mockDb, chat } = await setup()
  const day = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai' }).format(Date.now())
  mockDb.aiDailyModelUsage.set('u-student', { day, count: 20 })
  const question = '例会什么时候举行'
  const message = '今日个人 AI 提问额度已用完，请明天再试'
  const events = []
  const envelope = await mocked.dispatchMockStream(
    { method: 'POST', url: '/api/ai/chat/stream', data: { question } },
    (event, data) => events.push([event, data])
  )
  assert.equal(envelope, null)
  assert.deepEqual(events, [
    ['status', { stage: 'retrieved', docCount: 1, platformCount: 0 }],
    ['error', { code: 429, message }]
  ])

  chat.draft = question
  await chat.send()
  assert.equal(chat.sendError, message)
  assert.equal(chat.draft, question)
  assert.equal(mockDb.aiConversations.length, 0)
  assert.equal(mockDb.aiDailyModelUsage.get('u-student').count, 20)
})
