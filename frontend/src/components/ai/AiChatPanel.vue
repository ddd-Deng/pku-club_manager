<script setup lang="ts">
import AiQuotaBalance from '@/components/ai/AiQuotaBalance.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import StateBlock from '@/components/StateBlock.vue'
import { useAiChatStore } from '@/stores/aiChat'
import { useUserStore } from '@/stores/user'
import type { AiReference } from '@/types/ai'
import { AI_REFERENCE_TAG_TYPES, referenceRoute, referenceText } from '@/utils/aiReference'
import { AI_QUESTION_MAX_LENGTH, TOKEN_STORAGE_KEY } from '@/utils/constants'
import { getToken } from '@/utils/storage'

import AiClubSelect from './AiClubSelect.vue'
import AiDocumentContentDialog from './AiDocumentContentDialog.vue'
import AiConversationList from './AiConversationList.vue'

/** 问答面板：/ai 页面与全局浮窗共用，状态在 aiChat store 中 */
const props = withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })

const chat = useAiChatStore()
const user = useUserStore()
const router = useRouter()
const showHistory = ref(false)
const scroller = ref<HTMLElement>()
const preview = ref<Pick<AiReference, 'id' | 'title' | 'chunkIndex'>>()

const canSend = computed(
  () => Boolean(chat.draft.trim()) && !chat.sending && !chat.messagesLoading && !chat.messagesError
)

const attachmentText = computed(() => {
  const source = chat.attachment
  if (!source) return ''
  return 'type' in source ? referenceText(source) : source.title
})

/** 进度提示：只说明阶段和数量，不展示资料标题，也没有模型的思考过程 */
const progressText = computed(() => {
  const status = chat.streamStatus
  if (!status) return '正在检索资料…'
  const count = (status.docCount ?? 0) + (status.platformCount ?? 0)
  return count > 0 ? `已找到 ${count} 条相关资料，正在生成回答…` : '正在生成回答…'
})

function openReference(reference: AiReference): void {
  if (reference.type === 'document') {
    if (user.token && user.token === getToken()) {
      preview.value = {
        id: reference.docId ?? reference.id,
        title: reference.title,
        chunkIndex: reference.chunkIndex
      }
    }
    return
  }
  const target = referenceRoute(reference)
  if (target) void router.push(target)
}

function onKeydown(event: Event): void {
  // 中文输入法选词时的回车不发送（Safari 此时 isComposing 可能为 false，但 keyCode 为 229）；
  // Shift+Enter 换行
  if (!(event instanceof KeyboardEvent) || event.shiftKey) return
  if (event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  void chat.send()
}

async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
}

function handleStorageChange(event: StorageEvent): void {
  if (
    event.storageArea === localStorage &&
    (event.key === TOKEN_STORAGE_KEY || event.key === null) &&
    user.token !== getToken()
  ) {
    preview.value = undefined
    chat.reset()
  }
}

watch(
  () => [chat.messages.length, chat.pendingQuestion, chat.streamText, showHistory.value],
  scrollToBottom
)

watch(
  [() => user.token, () => chat.activeId],
  () => {
    preview.value = undefined
  },
  { flush: 'sync' }
)

onMounted(() => {
  window.addEventListener('storage', handleStorageChange)
  void chat.loadConversations()
  void scrollToBottom()
})
onBeforeUnmount(() => window.removeEventListener('storage', handleStorageChange))
</script>

<template>
  <div class="ai-panel" :class="{ 'ai-panel--compact': props.compact }">
    <div v-if="props.compact" class="ai-panel__toolbar">
      <el-button text @click="showHistory = !showHistory">
        {{ showHistory ? '返回对话' : '历史对话' }}
      </el-button>
      <el-button v-if="!showHistory" text :disabled="chat.sending" @click="chat.startNew()">
        新建对话
      </el-button>
    </div>

    <aside v-if="!props.compact || showHistory" class="ai-panel__history">
      <AiConversationList @selected="showHistory = false" />
    </aside>

    <section v-if="!props.compact || !showHistory" class="ai-panel__chat">
      <div ref="scroller" class="ai-panel__messages">
        <StateBlock
          :loading="chat.messagesLoading"
          :error="chat.messagesError"
          :empty="chat.messages.length === 0 && !chat.pendingQuestion"
          empty-text="向 AI 提问，了解社团、活动和你有权查看的知识库资料"
          @retry="chat.openConversation(chat.activeId)"
        >
          <div
            v-for="message in chat.messages"
            :key="message.id"
            class="ai-panel__message"
            :class="`ai-panel__message--${message.role}`"
          >
            <div class="ai-panel__bubble">{{ message.content }}</div>
            <div v-if="message.truncated" class="ai-panel__truncated">回答可能不完整</div>
            <div v-if="message.references.length > 0" class="ai-panel__references">
              <span>引用来源：</span>
              <button
                v-for="reference in message.references"
                :key="`${reference.type}:${reference.id}`"
                type="button"
                class="ai-panel__reference"
                :disabled="reference.type !== 'document' && !referenceRoute(reference)"
                @click="openReference(reference)"
              >
                <el-tag
                  :type="AI_REFERENCE_TAG_TYPES[reference.type]"
                  size="small"
                  effect="plain"
                  disable-transitions
                >
                  {{ referenceText(reference) }}
                </el-tag>
              </button>
            </div>
          </div>
          <template v-if="chat.pendingQuestion">
            <div class="ai-panel__message ai-panel__message--user">
              <div class="ai-panel__bubble">{{ chat.pendingQuestion }}</div>
            </div>
            <div v-if="chat.streamText" class="ai-panel__message">
              <div class="ai-panel__bubble">{{ chat.streamText }}</div>
            </div>
            <div class="ai-panel__thinking" role="status">{{ progressText }}</div>
          </template>
        </StateBlock>
      </div>

      <el-alert
        v-if="chat.sendError"
        class="ai-panel__error"
        type="warning"
        show-icon
        :closable="false"
        :title="chat.sendError"
        description="你的问题已保留在输入框中，可以稍后重新发送。"
      />

      <el-alert
        v-if="chat.sendNotice"
        class="ai-panel__error"
        type="info"
        show-icon
        :closable="false"
        :title="chat.sendNotice"
      />

      <div class="ai-panel__scope">
        <span>问答范围</span>
        <AiClubSelect
          class="ai-panel__scope-select"
          label="问答检索社团"
          :model-value="chat.clubId"
          :disabled="chat.sending || Boolean(chat.activeId)"
          @update:model-value="chat.setClubId"
        />
        <span v-if="chat.activeId">新建对话可切换范围</span>
      </div>

      <div v-if="chat.attachment" class="ai-panel__attachment">
        <span>问答来源</span>
        <strong>{{ attachmentText }}</strong>
        <el-button
          link
          type="primary"
          :aria-label="`移除资料：${attachmentText}`"
          :disabled="chat.sending"
          @click="chat.removeAttachment()"
        >
          移除
        </el-button>
      </div>

      <AiQuotaBalance v-if="props.compact" />
      <div class="ai-panel__composer">
        <el-input
          v-model="chat.draft"
          type="textarea"
          :rows="props.compact ? 2 : 3"
          resize="none"
          :maxlength="AI_QUESTION_MAX_LENGTH"
          show-word-limit
          :disabled="chat.sending"
          placeholder="输入问题，回车发送，Shift+回车换行"
          aria-label="问题"
          @keydown.enter="onKeydown"
        />
        <el-button v-if="chat.sending" type="danger" plain @click="chat.stop()">停止生成</el-button>
        <el-button v-else type="primary" :disabled="!canSend" @click="chat.send()">发送</el-button>
      </div>
    </section>
    <AiDocumentContentDialog :document="preview" @close="preview = undefined" />
  </div>
</template>

<style scoped>
.ai-panel {
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr);
  gap: 16px;
  height: 100%;
  min-height: 0;
}

.ai-panel--compact {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ai-panel__toolbar {
  display: flex;
  flex: none;
  justify-content: space-between;
}

.ai-panel__history {
  min-height: 0;
  padding-right: 12px;
  border-right: 1px solid var(--app-color-border);
}

.ai-panel--compact .ai-panel__history {
  flex: 1;
  padding-right: 0;
  border-right: none;
}

.ai-panel__chat {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
}

.ai-panel__messages {
  flex: 1;
  min-height: 0;
  padding: 4px;
  overflow-y: auto;
}

.ai-panel__message {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  margin-bottom: 12px;
}

.ai-panel__message--user {
  align-items: flex-end;
}

.ai-panel__bubble {
  max-width: 85%;
  padding: 8px 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  background: var(--app-color-bg);
  border-radius: var(--app-radius-md);
}

.ai-panel__message--user .ai-panel__bubble {
  background: var(--app-color-primary-bg);
}

.ai-panel__references {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.ai-panel__reference {
  padding: 0;
  background: transparent;
  border: 0;
}

.ai-panel__reference:enabled {
  cursor: pointer;
}

.ai-panel__truncated {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.ai-panel__thinking {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.ai-panel__error {
  flex: none;
}

.ai-panel__scope {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.ai-panel__scope-select {
  flex: 1 1 120px;
  max-width: 220px;
}

.ai-panel__attachment {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
  padding: 4px 8px;
  overflow-wrap: anywhere;
  font-size: 12px;
  background: var(--app-color-bg);
  border-radius: var(--app-radius-sm);
}

.ai-panel__composer {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: flex-end;
}

@media (max-width: 992px) {
  .ai-panel:not(.ai-panel--compact) {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: 180px minmax(0, 1fr);
  }

  .ai-panel:not(.ai-panel--compact) .ai-panel__history {
    padding-right: 0;
    border-right: none;
    border-bottom: 1px solid var(--app-color-border);
  }
}
</style>
