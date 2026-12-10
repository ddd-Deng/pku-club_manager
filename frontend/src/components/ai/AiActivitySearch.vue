<script setup lang="ts">
import { refreshAiQuota } from '@/composables/aiQuota'
import { computed, ref } from 'vue'
import { interpretActivities, findActivities } from '@/api/discovery'
import { chatErrorMessage } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import type { ActivityFilters, FoundActivity, PageResult } from '@/types'
import { ACTIVITY_TYPES, CLUB_CATEGORIES } from '@/utils/constants'
import { getToken } from '@/utils/storage'
import { useUserStore } from '@/stores/user'

const user = useUserStore()
const question = ref('')
const filters = ref<ActivityFilters>({})
const result = ref<PageResult<FoundActivity>>()
const busy = ref(false)
const notice = ref('')
const error = ref('')
const retryModel = ref(false)
const formatter = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: 'numeric',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false
})
const lastPage = ref(1)
const selected = computed(() =>
  Object.fromEntries(Object.entries(filters.value).filter(([, v]) => v))
)

async function search(parse: boolean, page = 1) {
  if (busy.value || (parse && !question.value.trim())) return
  const token = user.token
  if (!token || token !== getToken()) return
  const current = () => token === user.token && token === getToken()
  busy.value = true
  error.value = ''
  retryModel.value = parse
  lastPage.value = page
  result.value = undefined
  try {
    if (parse) {
      const intent = await interpretActivities(question.value.trim(), selected.value)
      if (!current()) return
      filters.value = intent.filters
      notice.value = intent.notice
      question.value = ''
      retryModel.value = false
    }
    const found = await findActivities(selected.value, page)
    if (current()) result.value = found
  } catch (cause) {
    if (current()) error.value = chatErrorMessage(cause)
  } finally {
    if (parse) refreshAiQuota()
    busy.value = false
  }
}
function reset() {
  filters.value = {}
  question.value = ''
  result.value = undefined
  notice.value = ''
  error.value = ''
}
</script>

<template>
  <el-form label-position="top" :disabled="busy" @submit.prevent="search(true)">
    <el-form-item label="想找什么活动？">
      <el-input
        v-model="question"
        maxlength="500"
        placeholder="例如：这周末有哪些体育活动？也可以继续说「只看比赛」"
      />
    </el-form-item>
    <el-button type="primary" native-type="submit" :disabled="!question.trim()"
      >AI 解析并搜索</el-button
    >
    <el-button @click="reset">重新开始</el-button>
    <p v-if="notice" role="status">{{ notice }}</p>
    <div class="activity-search__filters">
      <el-form-item label="关键词"
        ><el-input v-model="filters.keyword" clearable maxlength="100"
      /></el-form-item>
      <el-form-item label="社团分类"
        ><el-select v-model="filters.category" clearable
          ><el-option v-for="c in CLUB_CATEGORIES" :key="c" :value="c" /></el-select
      ></el-form-item>
      <el-form-item label="活动类型"
        ><el-select v-model="filters.activityType" clearable
          ><el-option v-for="t in ACTIVITY_TYPES" :key="t" :value="t" /></el-select
      ></el-form-item>
      <el-form-item label="开始时间从（北京时间）"
        ><el-input v-model="filters.start" type="datetime-local"
      /></el-form-item>
      <el-form-item label="开始时间早于（北京时间）"
        ><el-input v-model="filters.end" type="datetime-local"
      /></el-form-item>
    </div>
    <el-button @click="search(false)">按这些条件查询</el-button>
  </el-form>
  <StateBlock
    :loading="busy"
    :error="error"
    :empty="result?.total === 0"
    empty-text="没有符合条件的公开活动"
    @retry="search(retryModel, lastPage)"
  >
    <ul v-if="result?.total">
      <li v-for="a in result.list" :key="a.id">
        <router-link :to="{ name: 'activity-detail', params: { id: a.id } }">{{
          a.title
        }}</router-link>
        · {{ a.clubName }} · {{ formatter.format(new Date(a.startTime)) }}（北京时间） ·
        {{ a.location }}
      </li>
    </ul>
    <el-pagination
      v-if="result && result.total > result.pageSize"
      layout="prev, pager, next"
      :current-page="result.page"
      :total="result.total"
      :page-size="result.pageSize"
      @current-change="(page: number) => search(false, page)"
    />
  </StateBlock>
</template>

<style scoped>
.activity-search__filters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin-top: 16px;
}
li {
  margin: 12px 0;
}
</style>
