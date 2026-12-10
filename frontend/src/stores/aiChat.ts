import { defineStore } from 'pinia'
import { refreshAiQuota } from '@/composables/aiQuota'
import { computed, ref, watch } from 'vue'

import * as aiApi from '@/api/ai'
import { useAiStream } from '@/composables/useAiStream'
import { useUserStore } from '@/stores/user'
import type { AiConversation, AiMessage, AiPlatformSource, KbDocument } from '@/types/ai'
import { AI_QUESTION_MAX_LENGTH } from '@/utils/constants'
import { getToken } from '@/utils/storage'

const PAGE_SIZE = 20

type ChatAttachment = Readonly<Pick<KbDocument, 'id' | 'clubId' | 'title'>>
type PlatformAttachment = Readonly<AiPlatformSource & Pick<ChatAttachment, 'clubId' | 'title'>>

/** 问答面板状态：浮窗与 /ai 页面共用 */
export const useAiChatStore = defineStore('aiChat', () => {
  const userStore = useUserStore()
  const widgetOpen = ref(false)

  const conversations = ref<AiConversation[]>([])
  const total = ref(0)
  const listLoading = ref(false)
  const listError = ref('')
  let listPage = 0

  const activeId = ref('')
  const selectedClubId = ref('')
  const clubId = computed(() => selectedClubId.value)
  const messages = ref<AiMessage[]>([])
  const messagesLoading = ref(false)
  const messagesError = ref('')
  let detailRequest = 0

  const draft = ref('')
  const attachedSource = ref<ChatAttachment | PlatformAttachment | null>(null)
  const attachment = computed(() => attachedSource.value)
  const pendingQuestion = ref('')
  const sending = ref(false)
  const sendError = ref('')
  /** 非错误的提示，例如“已停止生成” */
  const sendNotice = ref('')
  const stream = useAiStream()

  /** 登录身份变化时递增，用于丢弃上一个账号尚未返回的响应 */
  let session = 0

  function startNew(): void {
    if (sending.value) return
    detailRequest += 1
    activeId.value = ''
    selectedClubId.value = ''
    attachedSource.value = null
    messages.value = []
    messagesLoading.value = false
    messagesError.value = ''
    sendError.value = ''
    sendNotice.value = ''
  }

  function setClubId(id: string): void {
    if (activeId.value || sending.value) return
    selectedClubId.value = id
    if (id && attachedSource.value && attachedSource.value.clubId !== id) {
      attachedSource.value = null
    }
  }

  /** 请求层读取共享的登录 token。其他标签页换号时，旧问答状态不能用于新账号。 */
  function checkSession(): boolean {
    if (userStore.token && userStore.token === getToken()) return true
    reset()
    return false
  }

  function attachDocument(document: ChatAttachment): boolean {
    if (!checkSession() || sending.value || messagesLoading.value) return false
    if (selectedClubId.value && document.clubId !== selectedClubId.value) return false
    const { id, clubId, title } = document
    attachedSource.value = Object.freeze({ id, clubId, title })
    return true
  }

  function startWithPlatformSource(source: PlatformAttachment): boolean {
    if (!checkSession() || sending.value) return false
    startNew()
    const { type, id, clubId, title } = source
    selectedClubId.value = clubId
    attachedSource.value = Object.freeze({ type, id, clubId, title })
    return true
  }

  function removeAttachment(): void {
    if (!sending.value) attachedSource.value = null
  }

  function reset(): void {
    session += 1
    stream.stop()
    sending.value = false
    pendingQuestion.value = ''
    startNew()
    widgetOpen.value = false
    conversations.value = []
    total.value = 0
    listPage = 0
    listLoading.value = false
    listError.value = ''
    draft.value = ''
  }

  async function loadConversations(more = false): Promise<void> {
    const current = session
    const page = more ? listPage + 1 : 1
    listLoading.value = true
    listError.value = ''
    try {
      const result = await aiApi.getConversations({ page, pageSize: PAGE_SIZE })
      if (current !== session) return
      const known = new Set(more ? conversations.value.map((item) => item.id) : [])
      const fresh = result.list.filter((item) => !known.has(item.id))
      conversations.value = more ? [...conversations.value, ...fresh] : fresh
      total.value = result.total
      listPage = page
    } catch (error) {
      if (current !== session) return
      listError.value = error instanceof Error ? error.message : '加载失败'
    } finally {
      if (current === session) listLoading.value = false
    }
  }

  async function openConversation(id: string): Promise<void> {
    if (sending.value) return
    const request = ++detailRequest
    activeId.value = id
    selectedClubId.value = conversations.value.find((item) => item.id === id)?.clubId ?? ''
    attachedSource.value = null
    messages.value = []
    messagesError.value = ''
    sendError.value = ''
    messagesLoading.value = true
    // 快速切换时只采用当前所选对话的响应
    const stale = (): boolean => request !== detailRequest
    try {
      const detail = await aiApi.getConversation(id)
      if (!stale()) {
        selectedClubId.value = detail.clubId ?? ''
        messages.value = [...detail.messages]
      }
    } catch (error) {
      if (!stale()) messagesError.value = error instanceof Error ? error.message : '加载失败'
    } finally {
      if (!stale()) messagesLoading.value = false
    }
  }

  /** 发送当前问题；成功后只清空输入及单轮文档 */
  async function send(): Promise<void> {
    const question = draft.value.trim()
    if (!question || question.length > AI_QUESTION_MAX_LENGTH) return
    if (sending.value || messagesLoading.value || messagesError.value) return
    if (!checkSession()) return
    const current = session
    sending.value = true
    sendError.value = ''
    sendNotice.value = ''
    pendingQuestion.value = question
    const scope = activeId.value
      ? { conversationId: activeId.value }
      : { clubId: selectedClubId.value || undefined }
    const source = attachedSource.value
    const sourcePayload =
      source && 'type' in source
        ? { platformSource: { type: source.type, id: source.id } }
        : { documentId: source?.id }
    try {
      const outcome = await stream.start({
        question,
        ...scope,
        ...sourcePayload
      })
      if (current !== session || !checkSession()) return
      if (outcome.kind === 'stopped') {
        // 半截回答已丢弃，服务端也没有保存；问题保留在输入框
        sendNotice.value = '已停止生成，你的问题仍保留在输入框中。'
        return
      }
      const { result } = outcome
      const createdAt = new Date().toISOString()
      activeId.value = result.conversationId
      messages.value.push(
        { id: `local-q-${createdAt}`, role: 'user', content: question, references: [], createdAt },
        {
          id: `local-a-${createdAt}`,
          role: 'assistant',
          content: result.answer,
          references: result.references,
          createdAt,
          truncated: result.truncated || undefined
        }
      )
      draft.value = ''
      void loadConversations()
    } catch (error) {
      if (current === session && checkSession()) sendError.value = aiApi.chatErrorMessage(error)
    } finally {
      refreshAiQuota()
      if (current === session) {
        sending.value = false
        pendingQuestion.value = ''
      }
    }
  }

  /** 停止生成 */
  function stop(): void {
    stream.stop()
  }

  async function removeConversation(id: string): Promise<void> {
    if (sending.value) return
    const current = session
    await aiApi.deleteConversation(id)
    if (current !== session) return
    if (activeId.value === id) startNew()
    await loadConversations()
  }

  // 退出或切换账号后不得残留上一个账号的对话和输入
  watch(() => userStore.token, reset, { flush: 'sync' })

  return {
    widgetOpen,
    conversations,
    total,
    listLoading,
    listError,
    activeId,
    clubId,
    messages,
    messagesLoading,
    messagesError,
    draft,
    attachment,
    pendingQuestion,
    sending,
    sendError,
    sendNotice,
    streamText: stream.text,
    streamStatus: stream.status,
    reset,
    startNew,
    setClubId,
    attachDocument,
    startWithPlatformSource,
    removeAttachment,
    loadConversations,
    openConversation,
    send,
    stop,
    removeConversation
  }
})
