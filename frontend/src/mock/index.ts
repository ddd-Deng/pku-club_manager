import type { ApiResponse } from '@/types/common'
import { getToken } from '@/utils/storage'

import {
  findRoute,
  isMockStreamPlan,
  MockError,
  ok,
  type MockContext,
  type MockRequest
} from './registry'

// 注册各模块 mock 路由（副作用导入）
import './handlers/auth'
import './handlers/user'
import './handlers/club'
import './handlers/activity'
import './handlers/misc'
import './handlers/admin'
import './handlers/ai'
import './handlers/discovery'
import './handlers/notification'

/** 是否启用本地 mock：由环境变量 VITE_USE_MOCK 控制 */
export function isMockEnabled(): boolean {
  return import.meta.env.VITE_USE_MOCK === 'true'
}

const MIN_DELAY = 200
const MAX_DELAY = 500

/** 模拟网络延迟，方便演示加载态 */
function delay(signal?: AbortSignal): Promise<void> {
  const ms = MIN_DELAY + Math.random() * (MAX_DELAY - MIN_DELAY)
  return pause(ms, signal)
}

/**
 * mock 请求分发：匹配路由 -> 执行 handler -> 包装成与真实后端一致的
 * { code, message, data } 信封返回。
 */
export async function dispatchMock<T>(options: MockRequest): Promise<ApiResponse<T>> {
  const token = getToken()
  await delay()
  const matched = findRoute(options.method, options.url)
  if (!matched) {
    return {
      code: -1,
      message: `[mock] 接口未实现：${options.method.toUpperCase()} ${options.url}（契约见 docs/api.md）`,
      data: null as T
    }
  }
  const ctx = buildContext(options, matched.pathParams, token)
  try {
    const data = await matched.handler(ctx)
    return ok(data as T)
  } catch (error) {
    if (error instanceof MockError) {
      return { code: error.code, message: error.message, data: null as T }
    }
    throw error
  }
}

function buildContext(
  options: MockRequest,
  pathParams: Record<string, string>,
  token: string
): MockContext {
  return {
    method: options.method.toUpperCase(),
    url: options.url,
    params: options.params ?? {},
    data: (options.data ?? {}) as Record<string, unknown>,
    pathParams,
    headers: token ? { Authorization: `Bearer ${token}` } : {}
  }
}

/** 每段文字的间隔与字数：整段回答约 1 秒，便于手工检查进度提示和“停止生成” */
const STREAM_STEP_MS = 100
const STREAM_PIECE_CHARS = 3

/** 可被 AbortSignal 打断的等待 */
function pause(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('The operation was aborted.', 'AbortError'))
      return
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    function onAbort(): void {
      clearTimeout(timer)
      reject(new DOMException('The operation was aborted.', 'AbortError'))
    }
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

/**
 * 流式 mock：与真实后端一样，要么返回 JSON 信封（校验失败、无来源的直接回答），
 * 要么按 status → delta… → done / error 的顺序产出事件并返回 null。
 * 中途被 signal 打断时抛 AbortError，并丢弃回答。
 */
export async function dispatchMockStream(
  options: MockRequest,
  onEvent: (event: string, data: unknown) => void,
  signal?: AbortSignal
): Promise<ApiResponse<unknown> | null> {
  const matched = findRoute(options.method, options.url)
  const ctx = buildContext(options, matched?.pathParams ?? {}, getToken())
  await delay(signal)
  if (!matched) {
    return {
      code: -1,
      message: `[mock] 接口未实现：${options.method.toUpperCase()} ${options.url}（契约见 docs/api.md）`,
      data: null
    }
  }
  let result: unknown
  try {
    result = await matched.handler(ctx)
  } catch (error) {
    if (error instanceof MockError) return { code: error.code, message: error.message, data: null }
    throw error
  }
  if (!isMockStreamPlan(result)) return ok(result)

  onEvent('status', {
    stage: 'retrieved',
    docCount: result.docCount,
    platformCount: result.platformCount
  })
  signal?.throwIfAborted()
  try {
    result.start()
  } catch (error) {
    if (!(error instanceof MockError)) throw error
    onEvent('error', { code: error.code, message: error.message })
    return null
  }
  onEvent('status', { stage: 'generating' })
  const pieces: string[] = []
  for (let index = 0; index < result.text.length; index += STREAM_PIECE_CHARS) {
    pieces.push(result.text.slice(index, index + STREAM_PIECE_CHARS))
  }
  for (const [index, piece] of pieces.entries()) {
    await pause(STREAM_STEP_MS, signal)
    onEvent('delta', { text: piece })
    if (result.failure && index === 0) {
      await pause(STREAM_STEP_MS, signal)
      result.failure.record()
      onEvent('error', { code: result.failure.code, message: result.failure.message })
      return null
    }
  }
  await pause(STREAM_STEP_MS, signal)
  onEvent('done', { ...(result.commit() as Record<string, unknown>), truncated: false })
  return null
}
