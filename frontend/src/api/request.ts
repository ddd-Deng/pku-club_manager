import axios, { type AxiosError, type Method } from 'axios'
import { ElMessage } from 'element-plus'

import { dispatchMock, dispatchMockStream, isMockEnabled } from '@/mock'
import type { ApiResponse } from '@/types/common'
import { isAbortError, readEvents, StreamIdleError } from '@/utils/sse'
import { clearToken, getToken } from '@/utils/storage'

/** 请求配置：页面 / api 模块统一使用，mock 与真实模式共用 */
export interface RequestOptions {
  method: Method
  /** 以 /api 开头的接口路径，例如 /api/clubs */
  url: string
  params?: Record<string, unknown>
  data?: unknown
  /** 为 true 时业务失败不自动弹提示，由页面自行展示失败态 */
  silent?: boolean
  /** 单次请求超时（毫秒），省略时使用默认值 */
  timeout?: number
}

/** 业务 / 网络错误统一类型 */
export class ApiError extends Error {
  code: number

  constructor(code: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.code = code
  }
}

const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 10000
})

// 请求拦截：统一注入 token
service.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// 401 时的跳转回调，由 router 层注册，避免 api 层反向依赖 router
let unauthorizedHandler: () => void = () => undefined

export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedHandler = handler
}

// 响应拦截：HTTP 层 401 清理登录态
service.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      clearToken()
      unauthorizedHandler()
    }
    return Promise.reject(error)
  }
)

/** 校验统一响应结构 { code, message, data }，非 0 抛 ApiError */
function unwrap<T>(body: ApiResponse<T>): T {
  if (body.code === 401) {
    clearToken()
    unauthorizedHandler()
  }
  if (body.code !== 0) {
    throw new ApiError(body.code, body.message || '请求失败')
  }
  return body.data
}

async function requestReal<T>(options: RequestOptions): Promise<ApiResponse<T>> {
  const response = await service.request<ApiResponse<T>>({
    method: options.method,
    url: options.url,
    params: options.params,
    data: options.data,
    timeout: options.timeout
  })
  return response.data
}

/**
 * 统一请求入口：VITE_USE_MOCK=true 走本地 mock，否则走 axios 真实请求。
 * 两种模式返回的信封结构完全一致，页面代码零改动。
 */
export async function request<T>(options: RequestOptions): Promise<T> {
  try {
    const body = isMockEnabled() ? await dispatchMock<T>(options) : await requestReal<T>(options)
    return unwrap<T>(body)
  } catch (error) {
    const apiError = normalizeError(error)
    if (!options.silent) {
      ElMessage.error(apiError.message)
    }
    throw apiError
  }
}

function normalizeError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error
  }
  if (axios.isAxiosError(error)) {
    const status = error.response?.status
    const body = error.response?.data as ApiResponse | undefined
    const serverMessage = body?.message
    if (status === 401) {
      return new ApiError(401, serverMessage ?? '登录已失效，请重新登录')
    }
    if (serverMessage) {
      // 非 2xx 响应仍带统一信封时，保留业务错误码（如 HTTP 503 + 5000）
      return new ApiError(body?.code ?? status ?? -1, serverMessage)
    }
    if (error.code === 'ECONNABORTED') {
      return new ApiError(-1, '请求超时，请稍后重试')
    }
    return new ApiError(-1, '网络异常，请检查后端服务是否启动')
  }
  if (error instanceof Error) {
    return new ApiError(-1, error.message)
  }
  return new ApiError(-1, '未知错误')
}

/** 流式响应连续这么久没有任何数据（含服务端每 15 秒一次的心跳）就判定超时 */
export const STREAM_IDLE_TIMEOUT_MS = 45000

function streamUrl(path: string): string {
  const base = String(import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
  return `${base}${path}`
}

/** 读取 JSON 信封（流开始前的失败，或无来源时的直接回答）；HTTP 状态不影响业务码的解读 */
async function readEnvelope<T>(response: Response): Promise<ApiResponse<T>> {
  let body: ApiResponse<T> | undefined
  try {
    body = (await response.json()) as ApiResponse<T>
  } catch {
    body = undefined
  }
  if (!body || typeof body.code !== 'number') {
    if (response.status === 401) {
      clearToken()
      unauthorizedHandler()
      throw new ApiError(401, '登录已失效，请重新登录')
    }
    throw new ApiError(-1, '网络异常，请检查后端服务是否启动')
  }
  // HTTP 401 即使信封缺失业务码也要清登录态；unwrap 会处理 code === 401
  if (response.status === 401 && body.code !== 401) {
    clearToken()
    unauthorizedHandler()
  }
  return body
}

/**
 * 流式请求入口（POST + text/event-stream）。
 *
 * - 响应为 JSON（流开始前的校验、权限、AI 未启用，HTTP 200 或 503；或无来源时的直接回答）时，
 *   按统一信封解开：成功返回 data，失败抛 ApiError，401 与普通请求一样清登录态；
 * - 响应为事件流时，逐个事件交给 onEvent，结束后返回 undefined；
 * - signal 中止时抛 AbortError（不弹提示）；超过 idleMs 没有任何数据抛 ApiError(-1)。
 * mock 模式下由 mock 层模拟同样的两种响应。
 */
export async function requestStream<T = never>(
  options: RequestOptions,
  onEvent: (event: string, data: unknown) => void,
  signal?: AbortSignal,
  idleMs: number = STREAM_IDLE_TIMEOUT_MS
): Promise<T | undefined> {
  try {
    if (isMockEnabled()) {
      const envelope = await dispatchMockStream(options, onEvent, signal)
      return envelope ? unwrap<T>(envelope as ApiResponse<T>) : undefined
    }
    const token = getToken()
    let response: Response
    try {
      response = await fetch(streamUrl(options.url), {
        method: options.method,
        headers: {
          'Content-Type': 'application/json',
          Accept: 'text/event-stream, application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {})
        },
        body: JSON.stringify(options.data ?? {}),
        signal
      })
    } catch (error) {
      if (isAbortError(error)) throw error
      throw new ApiError(-1, '网络异常，请检查后端服务是否启动')
    }
    const type = response.headers.get('content-type') ?? ''
    if (!type.includes('text/event-stream') || !response.ok || !response.body) {
      return unwrap<T>(await readEnvelope<T>(response))
    }
    try {
      await readEvents(
        response.body,
        (item) => {
          let data: unknown
          try {
            data = JSON.parse(item.data)
          } catch {
            return
          }
          onEvent(item.event, data)
        },
        { idleMs, signal }
      )
    } catch (error) {
      if (error instanceof StreamIdleError) {
        throw new ApiError(-1, '响应超时，请稍后重试')
      }
      if (isAbortError(error)) throw error
      if (error instanceof ApiError) throw error
      throw new ApiError(-1, '网络异常，连接已中断')
    }
    return undefined
  } catch (error) {
    if (isAbortError(error)) throw error
    const apiError = normalizeError(error)
    if (!options.silent) {
      ElMessage.error(apiError.message)
    }
    throw apiError
  }
}
