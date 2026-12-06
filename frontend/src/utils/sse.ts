/** Server-Sent Events 解析与读取：不依赖 axios、Element Plus，便于单独测试 */

export interface SseEvent {
  event: string
  data: string
}

/**
 * 增量解析器：按任意切分喂入文本，返回已经完整的事件。
 * 支持 \n、\r\n、\r 三种换行（包括 \r 与 \n 被切到两块里）、多行 data、以冒号开头的注释行（心跳）。
 */
export class SseParser {
  private buffer = ''
  private event = ''
  private data: string[] = []
  private skipLineFeed = false

  push(chunk: string): SseEvent[] {
    if (this.skipLineFeed && chunk) {
      this.skipLineFeed = false
      if (chunk.startsWith('\n')) chunk = chunk.slice(1)
    }
    this.buffer += chunk
    const lines = this.buffer.split(/\r\n|\n|\r/)
    // 以 \r 结尾的数据块：下一块可能以 \n 开头，那是同一个换行
    if (this.buffer.endsWith('\r')) this.skipLineFeed = true
    this.buffer = lines.pop() ?? ''
    const events: SseEvent[] = []
    for (const line of lines) {
      if (line === '') {
        if (this.data.length > 0) {
          events.push({ event: this.event || 'message', data: this.data.join('\n') })
        }
        this.event = ''
        this.data = []
      } else if (!line.startsWith(':')) {
        const colon = line.indexOf(':')
        const field = colon < 0 ? line : line.slice(0, colon)
        const value = colon < 0 ? '' : line.slice(colon + 1).replace(/^ /, '')
        if (field === 'event') this.event = value
        else if (field === 'data') this.data.push(value)
      }
    }
    return events
  }
}

/** 一段时间内没有收到任何数据（含心跳注释行） */
export class StreamIdleError extends Error {
  constructor() {
    super('stream idle')
    this.name = 'StreamIdleError'
  }
}

function abortError(): DOMException {
  return new DOMException('The operation was aborted.', 'AbortError')
}

export function isAbortError(error: unknown): boolean {
  return error instanceof Error && error.name === 'AbortError'
}

export interface ReadOptions {
  /** 连续这么久没有收到任何字节（包括心跳）就判定超时 */
  idleMs: number
  signal?: AbortSignal
}

/** 读取事件流直到结束；每收到一个字节块就重新计时，所以心跳也能让连接保持 */
export async function readEvents(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: SseEvent) => void,
  options: ReadOptions
): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const parser = new SseParser()
  const cancel = (): void => {
    reader.cancel().catch(() => undefined)
  }
  options.signal?.addEventListener('abort', cancel)
  try {
    for (;;) {
      let timer: ReturnType<typeof setTimeout> | undefined
      const idle = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new StreamIdleError()), options.idleMs)
      })
      let result: ReadableStreamReadResult<Uint8Array>
      try {
        result = await Promise.race([reader.read(), idle])
      } finally {
        clearTimeout(timer)
      }
      if (result.done) break
      for (const event of parser.push(decoder.decode(result.value, { stream: true }))) {
        onEvent(event)
      }
    }
    if (options.signal?.aborted) throw abortError()
  } catch (error) {
    cancel()
    throw error
  } finally {
    options.signal?.removeEventListener('abort', cancel)
  }
}
