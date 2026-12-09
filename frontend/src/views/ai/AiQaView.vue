<script setup lang="ts">
import AiQuotaBalance from '@/components/ai/AiQuotaBalance.vue'
import { ElMessage } from 'element-plus'
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { getActivityDetail } from '@/api/activity'
import { getClubDetail } from '@/api/club'
import { ApiError } from '@/api/request'
import AiClubRecommendations from '@/components/ai/AiClubRecommendations.vue'
import AiActivitySearch from '@/components/ai/AiActivitySearch.vue'
import AiChatPanel from '@/components/ai/AiChatPanel.vue'
import AiDocumentSearch from '@/components/ai/AiDocumentSearch.vue'
import StateBlock from '@/components/StateBlock.vue'
import { useAiChatStore } from '@/stores/aiChat'
import { useUserStore } from '@/stores/user'
import { PUBLIC_ACTIVITY_STATUSES } from '@/utils/constants'
import { getToken } from '@/utils/storage'

const route = useRoute()
const router = useRouter()
const user = useUserStore()
const chat = useAiChatStore()
const activeTab = ref('chat')
const sourceLoading = ref(false)
const sessionChanged = ref(false)
function checkDiscoverySession() {
  sessionChanged.value = user.token !== getToken()
}
onMounted(() => window.addEventListener('storage', checkDiscoverySession))
onBeforeUnmount(() => window.removeEventListener('storage', checkDiscoverySession))
watch(() => user.token, checkDiscoverySession, { immediate: true })

watch(
  () => route.query.tab,
  (tab) => {
    if (tab === 'activities' || tab === 'recommend') activeTab.value = tab
  },
  { immediate: true }
)

watch(
  () => [route.name, route.query.sourceType, route.query.sourceId] as const,
  async ([name, type, id], _, onCleanup) => {
    if (name !== 'ai-qa' || (type === undefined && id === undefined)) return
    const token = user.token
    let cancelled = false
    onCleanup(() => {
      cancelled = true
      sourceLoading.value = false
    })
    const isCurrent = () => !cancelled && token === user.token && token === getToken()
    if (!isCurrent()) return
    try {
      if (
        (type !== 'club' && type !== 'activity') ||
        typeof id !== 'string' ||
        !/^[\w-]{1,36}$/.test(id)
      ) {
        ElMessage.warning('找不到所选资料，请返回搜索结果重试')
        return
      }
      if (chat.sending) {
        ElMessage.warning('请在当前回答结束后再选择资料')
        return
      }
      sourceLoading.value = true
      const source =
        type === 'club' ? await getClubDetail(id, true) : await getActivityDetail(id, true)
      if (!isCurrent()) return
      if ('status' in source && !PUBLIC_ACTIVITY_STATUSES.includes(source.status)) {
        ElMessage.warning('这条资料已不存在或不再公开')
        return
      }
      if (
        chat.startWithPlatformSource({
          type,
          id: source.id,
          title: 'name' in source ? source.name : source.title,
          clubId: 'clubId' in source ? source.clubId : source.id
        })
      ) {
        activeTab.value = 'chat'
      } else {
        ElMessage.warning('请在当前回答结束后再选择资料')
      }
    } catch (error) {
      if (isCurrent()) {
        ElMessage.warning(
          error instanceof ApiError && error.code === 1404
            ? '这条资料已不存在或不再公开'
            : '无法加载资料，请返回搜索结果重试'
        )
      }
    } finally {
      if (!cancelled) {
        sourceLoading.value = false
        const query = { ...route.query }
        delete query.sourceType
        delete query.sourceId
        await router.replace({ name: 'ai-qa', query })
      }
    }
  },
  { immediate: true }
)
</script>

<template>
  <div class="app-container">
    <el-card class="ai-view" shadow="never">
      <h2 class="app-section-title">AI 知识库问答</h2>
      <AiQuotaBalance />
      <el-alert
        v-if="sessionChanged"
        title="登录状态已在其他页面更改，请刷新后继续。"
        :closable="false"
      />
      <StateBlock v-else-if="sourceLoading" loading />
      <el-tabs v-else v-model="activeTab">
        <el-tab-pane name="chat" label="问答">
          <div class="ai-view__panel">
            <AiChatPanel />
          </div>
        </el-tab-pane>
        <el-tab-pane name="documents" label="文档检索" lazy>
          <AiDocumentSearch @attached="activeTab = 'chat'" />
        </el-tab-pane>
        <el-tab-pane name="activities" label="AI 找活动" lazy
          ><AiActivitySearch :key="user.token"
        /></el-tab-pane>
        <el-tab-pane name="recommend" label="帮我选社团" lazy
          ><AiClubRecommendations :key="user.token"
        /></el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<style scoped>
.ai-view__panel {
  height: max(520px, calc(100vh - 300px));
}

@media (max-width: 992px) {
  .ai-view__panel {
    height: max(640px, calc(100vh - 240px));
  }
}
</style>
