import { ref } from 'vue'

import { chatStream } from '@/api/ai'
import type { AiChatPayload, AiStreamDone, AiStreamStatus } from '@/types/ai'
import { isAbortError } from '@/utils/sse'

/** 一次流式问答的结局：正常结束，或被用户停止（半截文字已丢弃，服务端也没有保存） */
export type AiStreamOutcome = { kind: 'done'; result: AiStreamDone } | { kind: 'stopped' }

/**
 * 流式问答的进度与文字增量：/ai 页面与右下角浮窗共用（经 aiChat store）。
 * 增量按纯文本显示；最终回答与引用以 done 事件为准。不展示也不接收模型的思考过程。
 */
export function useAiStream() {
  const active = ref(false)
  const text = ref('')
  const status = ref<AiStreamStatus | null>(null)
  let controller: AbortController | null = null

  function clear(): void {
    text.value = ''
    status.value = null
  }

  /** 失败（含 error 事件、超时、断流）抛 ApiError，由调用方决定怎么提示 */
  async function start(payload: AiChatPayload): Promise<AiStreamOutcome> {
    stop()
    const own = new AbortController()
    controller = own
    clear()
    active.value = true
    const current = (): boolean => controller === own
    try {
      const result = await chatStream(
        payload,
        {
          // generating 事件不带数量：保留 retrieved 阶段的数量
          onStatus: (next) => {
            if (current()) status.value = { ...status.value, ...next }
          },
          onDelta: (piece) => {
            if (current()) text.value += piece
          }
        },
        own.signal
      )
      return own.signal.aborted ? { kind: 'stopped' } : { kind: 'done', result }
    } catch (error) {
      if (own.signal.aborted || isAbortError(error)) return { kind: 'stopped' }
      throw error
    } finally {
      if (current()) {
        controller = null
        active.value = false
        clear()
      }
    }
  }

  /** 停止生成：中止请求，丢弃已显示的半截文字 */
  function stop(): void {
    controller?.abort()
  }

  return { active, text, status, start, stop }
}
