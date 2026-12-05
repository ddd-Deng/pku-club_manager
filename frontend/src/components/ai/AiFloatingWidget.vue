<script setup lang="ts">
import { ChatDotRound, Close, FullScreen } from '@element-plus/icons-vue'
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { useAiChatStore } from '@/stores/aiChat'
import { useUserStore } from '@/stores/user'

import AiChatPanel from './AiChatPanel.vue'

/** 右下角全局问答浮窗：未登录或已在 /ai 页面时不显示 */
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const chat = useAiChatStore()

const visible = computed(() => userStore.isLoggedIn && route.name !== 'ai-qa')

function openFullPage(): void {
  chat.widgetOpen = false
  void router.push('/ai')
}
</script>

<template>
  <div v-if="visible" class="ai-widget">
    <section v-if="chat.widgetOpen" class="ai-widget__window app-card" aria-label="AI 问答浮窗">
      <header class="ai-widget__header">
        <span class="ai-widget__title">AI 知识库问答</span>
        <el-button text :icon="FullScreen" aria-label="打开完整页面" @click="openFullPage" />
        <el-button text :icon="Close" aria-label="关闭浮窗" @click="chat.widgetOpen = false" />
      </header>
      <div class="ai-widget__body">
        <AiChatPanel compact />
      </div>
    </section>
    <el-button
      v-else
      class="ai-widget__toggle"
      type="primary"
      size="large"
      round
      :icon="ChatDotRound"
      @click="chat.widgetOpen = true"
    >
      AI 问答
    </el-button>
  </div>
</template>

<style scoped>
/* 低于顶部导航与 Element Plus 弹窗层级，删除确认框可以盖住浮窗 */
.ai-widget {
  position: fixed;
  right: 24px;
  bottom: 24px;
  z-index: 99;
}

.ai-widget__window {
  display: flex;
  flex-direction: column;
  width: min(400px, calc(100vw - 32px));
  height: min(560px, calc(100vh - var(--app-navbar-height) - 48px));
  border: 1px solid var(--app-color-border);
  box-shadow: var(--app-shadow-card-hover);
}

.ai-widget__header {
  display: flex;
  align-items: center;
  padding: 8px 8px 8px 16px;
  border-bottom: 1px solid var(--app-color-border);
}

.ai-widget__title {
  flex: 1;
  font-weight: 600;
}

.ai-widget__body {
  flex: 1;
  min-height: 0;
  padding: 8px 12px 12px;
}

.ai-widget__toggle {
  box-shadow: var(--app-shadow-card-hover);
}

@media (max-width: 992px) {
  .ai-widget {
    right: 16px;
    bottom: 16px;
  }
}
</style>
