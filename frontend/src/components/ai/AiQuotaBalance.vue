<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getAiQuota } from '@/api/ai'
import { quotaRevision } from '@/composables/aiQuota'
import { useUserStore } from '@/stores/user'
import type { AiQuota } from '@/types/ai'
import { getToken } from '@/utils/storage'

const user = useUserStore()
const balance = ref<AiQuota>()
const failed = ref(false)
let sequence = 0
let timer: ReturnType<typeof setTimeout>
async function load() {
  const seq = ++sequence
  clearTimeout(timer)
  const token = user.token
  if (!token || token !== getToken()) {
    balance.value = undefined
    return
  }
  const current = () => seq === sequence && token === user.token && token === getToken()
  try {
    const value = await getAiQuota()
    if (!current()) return
    balance.value = value
    failed.value = false
    timer = setTimeout(load, Math.max(1000, Date.parse(value.resetsAt) - Date.now() + 250))
  } catch {
    if (current()) {
      balance.value = undefined
      failed.value = true
    }
  }
}
watch(
  [() => user.token, quotaRevision],
  () => {
    balance.value = undefined
    void load()
  },
  { immediate: true }
)
onMounted(() => {
  window.addEventListener('focus', load)
  window.addEventListener('storage', load)
})
onBeforeUnmount(() => {
  sequence++
  clearTimeout(timer)
  window.removeEventListener('focus', load)
  window.removeEventListener('storage', load)
})
</script>
<template>
  <p v-if="balance" class="ai-quota">
    今日 AI 剩余 {{ balance.remaining }} / {{ balance.limit }} 次 · 北京时间零点重置
  </p>
  <el-button v-else-if="failed" link @click="load">重新读取 AI 余额</el-button>
</template>
<style scoped>
.ai-quota {
  font-size: 13px;
  color: var(--app-color-text-secondary);
  margin: 6px 0;
}
</style>
