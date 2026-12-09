<script setup lang="ts">
import { refreshAiQuota } from '@/composables/aiQuota'
import { ref } from 'vue'
import { recommendClubs } from '@/api/discovery'
import { chatErrorMessage } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import type { ClubSuggestions } from '@/types'
import { useUserStore } from '@/stores/user'
import { getToken } from '@/utils/storage'
import { formatDateTime } from '@/utils/format'

const question = ref('')
const suggestions = ref<ClubSuggestions>()
const busy = ref(false)
const error = ref('')
const user = useUserStore()

async function submit() {
  const text = question.value.trim()
  const token = user.token
  if (!text || busy.value || !token || token !== getToken()) return
  busy.value = true
  error.value = ''
  suggestions.value = undefined
  try {
    const result = await recommendClubs(text)
    if (token === user.token && token === getToken()) suggestions.value = result
  } catch (cause) {
    if (token === user.token && token === getToken()) error.value = chatErrorMessage(cause)
  } finally {
    refreshAiQuota()
    busy.value = false
  }
}
</script>

<template>
  <el-form label-position="top" @submit.prevent="submit">
    <el-form-item label="你对什么感兴趣？">
      <el-input
        v-model="question"
        :disabled="busy"
        maxlength="500"
        placeholder="例如：我喜欢摄影和户外，刚入门，想找最近有活动的社团"
      />
    </el-form-item>
    <el-button type="primary" native-type="submit" :loading="busy" :disabled="!question.trim()"
      >推荐社团</el-button
    >
  </el-form>
  <template v-if="suggestions">
    <p v-if="suggestions.preferences.interests.length">
      匹配兴趣：{{ suggestions.preferences.interests.join('、') }}
    </p>
    <p v-if="suggestions.preferences.avoid.length">
      排除关键词：{{ suggestions.preferences.avoid.join('、') }}
    </p>
    <p v-if="suggestions.preferences.upcoming">仅看未来 30 天有公开活动的社团</p>
    <p v-if="suggestions.preferences.questions.length">
      需要向社团核实：{{ suggestions.preferences.questions.join('、') }}
    </p>
  </template>
  <StateBlock
    :loading="busy"
    :error="error"
    :empty="suggestions?.clubs.length === 0"
    empty-text="公开资料中没有匹配的社团，可以调整兴趣再试"
    @retry="submit"
  >
    <article v-for="club in suggestions?.clubs" :key="club.id" class="club-suggestion">
      <h3>
        <router-link :to="{ name: 'club-detail', params: { id: club.id } }">{{
          club.name
        }}</router-link>
      </h3>
      <ul v-if="club.reasons.length">
        <li v-for="reason in club.reasons" :key="reason.interest">
          {{ reason.interest }} · {{ reason.field }}「{{ reason.quote }}」
        </li>
      </ul>
      <p v-if="club.activity">
        近期活动：<router-link
          :to="{ name: 'activity-detail', params: { id: club.activity.id } }"
          >{{ club.activity.title }}</router-link
        >
        · {{ formatDateTime(club.activity.startTime) }}
      </p>
      <router-link :to="{ name: 'ai-qa', query: { sourceType: 'club', sourceId: club.id } }"
        >问 AI 关于{{ club.name }}</router-link
      >
    </article>
  </StateBlock>
</template>

<style scoped>
.club-suggestion {
  padding: 12px 0;
  border-bottom: 1px solid var(--app-color-border);
}
</style>
