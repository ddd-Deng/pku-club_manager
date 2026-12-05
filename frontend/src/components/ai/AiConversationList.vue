<script setup lang="ts">
import { Delete, Plus } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import StateBlock from '@/components/StateBlock.vue'
import { useAiChatStore } from '@/stores/aiChat'
import type { AiConversation } from '@/types/ai'
import { formatDateTime } from '@/utils/format'

const emit = defineEmits<{ selected: [] }>()

const chat = useAiChatStore()

function createNew(): void {
  chat.startNew()
  emit('selected')
}

function select(item: AiConversation): void {
  if (chat.sending) return
  void chat.openConversation(item.id)
  emit('selected')
}

async function remove(item: AiConversation): Promise<void> {
  try {
    await ElMessageBox.confirm(`删除对话“${item.title}”？删除后无法恢复。`, '删除对话', {
      type: 'warning'
    })
  } catch {
    return
  }
  try {
    await chat.removeConversation(item.id)
    ElMessage.success('对话已删除')
  } catch {
    /* 请求层统一提示 */
  }
}
</script>

<template>
  <div class="ai-list">
    <el-button
      class="ai-list__new"
      type="primary"
      plain
      :icon="Plus"
      :disabled="chat.sending"
      @click="createNew"
    >
      新建对话
    </el-button>

    <div class="ai-list__body">
      <StateBlock
        :loading="chat.listLoading && chat.conversations.length === 0"
        :error="chat.listError"
        :empty="chat.conversations.length === 0"
        empty-text="还没有历史对话"
        @retry="chat.loadConversations()"
      >
        <ul class="ai-list__items">
          <li
            v-for="item in chat.conversations"
            :key="item.id"
            class="ai-list__item"
            :class="{ 'is-active': item.id === chat.activeId }"
          >
            <button
              type="button"
              class="ai-list__open"
              :disabled="chat.sending"
              @click="select(item)"
            >
              <span class="ai-list__title">{{ item.title }}</span>
              <span class="ai-list__time">{{ formatDateTime(item.updatedAt) }}</span>
            </button>
            <el-button
              text
              :icon="Delete"
              :disabled="chat.sending"
              :aria-label="`删除对话 ${item.title}`"
              @click="remove(item)"
            />
          </li>
        </ul>
        <el-button
          v-if="chat.conversations.length < chat.total"
          class="ai-list__more"
          text
          :loading="chat.listLoading"
          @click="chat.loadConversations(true)"
        >
          加载更多
        </el-button>
      </StateBlock>
    </div>
  </div>
</template>

<style scoped>
.ai-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  height: 100%;
  min-height: 0;
}

.ai-list__new {
  flex: none;
}

.ai-list__body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

/* 列表区域较矮，缩小空状态插图 */
.ai-list__body :deep(.el-empty) {
  --el-empty-padding: 0;
  --el-empty-image-width: 56px;
}

.ai-list__body :deep(.state-block) {
  padding: 12px 0;
}

.ai-list__items {
  margin: 0;
  padding: 0;
  list-style: none;
}

.ai-list__item {
  display: flex;
  align-items: center;
  border-radius: var(--app-radius-sm);
}

.ai-list__item.is-active {
  background: var(--app-color-primary-bg);
}

.ai-list__open {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: 8px;
  font: inherit;
  color: var(--app-color-text);
  text-align: left;
  cursor: pointer;
  background: none;
  border: none;
}

.ai-list__open:disabled {
  cursor: not-allowed;
}

.ai-list__title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-list__time {
  font-size: 12px;
  color: var(--app-color-text-placeholder);
}

.ai-list__more {
  width: 100%;
}
</style>
