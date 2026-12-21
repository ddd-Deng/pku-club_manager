<script setup lang="ts">
import { refreshAiQuota } from '@/composables/aiQuota'
import { Icon } from '@iconify/vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { interpretActivities, findActivities } from '@/api/discovery'
import { chatErrorMessage } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import { ICONS } from '@/icons'
import type { ActivityFilters, FoundActivity, PageResult } from '@/types'
import { ACTIVITY_TYPES, CLUB_CATEGORIES } from '@/utils/constants'
import { getToken } from '@/utils/storage'
import { useUserStore } from '@/stores/user'

const route = useRoute()
const user = useUserStore()
const question = ref(typeof route.query.q === 'string' ? route.query.q : '')
const filters = ref<ActivityFilters>({})
const result = ref<PageResult<FoundActivity>>()
const busy = ref(false)
const notice = ref('')
const error = ref('')
const retryModel = ref(false)
const showAdvanced = ref(false)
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

/** 示例问法：点击直接填入并发起搜索，让用户一眼看懂怎么用 */
const EXAMPLES = [
  '这周末有哪些体育活动？',
  '有什么安静一点的讲座？',
  '下周有没有比赛可以看？',
  '最近的志愿活动有哪些？'
]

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

function useExample(text: string): void {
  question.value = text
  void search(true)
}

function reset() {
  filters.value = {}
  question.value = ''
  result.value = undefined
  notice.value = ''
  error.value = ''
  showAdvanced.value = false
}

onMounted(() => {
  if (question.value.trim()) void search(true)
})
</script>

<template>
  <div class="activity-search">
    <div class="activity-search__guide">
      <Icon :icon="ICONS.megaphone" class="activity-search__guide-icon" />
      <div class="activity-search__guide-main">
        <h3 class="activity-search__guide-title">说一句话，帮你找活动</h3>
        <p class="activity-search__guide-desc">
          用大白话描述你想找的活动（时间、类型、氛围都可以），AI 会理解你的意思并筛选出结果。
        </p>
      </div>
    </div>

    <el-form label-position="top" :disabled="busy" @submit.prevent="search(true)">
      <el-input
        v-model="question"
        class="activity-search__input"
        maxlength="500"
        size="large"
        placeholder="例如：这周末有哪些体育活动？"
      >
        <template #append>
          <el-button type="primary" native-type="submit" :loading="busy" :disabled="!question.trim()">
            AI 帮我找
          </el-button>
        </template>
      </el-input>

      <div class="activity-search__examples">
        <span class="activity-search__examples-label">不知道问什么？试试：</span>
        <button
          v-for="text in EXAMPLES"
          :key="text"
          type="button"
          class="activity-search__example"
          @click="useExample(text)"
        >
          {{ text }}
        </button>
      </div>

      <div v-if="notice" class="activity-search__notice" role="status">{{ notice }}</div>

      <div class="activity-search__actions">
        <button type="button" class="activity-search__toggle" @click="showAdvanced = !showAdvanced">
          {{ showAdvanced ? '收起手动筛选 ▴' : '不想用 AI？手动筛选条件 ▾' }}
        </button>
        <button v-if="result || question || notice" type="button" class="activity-search__toggle" @click="reset">
          清空重来
        </button>
      </div>

      <div v-if="showAdvanced" class="activity-search__filters">
        <el-form-item label="关键词">
          <el-input v-model="filters.keyword" clearable maxlength="100" />
        </el-form-item>
        <el-form-item label="社团分类">
          <el-select v-model="filters.category" clearable>
            <el-option v-for="c in CLUB_CATEGORIES" :key="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="活动类型">
          <el-select v-model="filters.activityType" clearable>
            <el-option v-for="t in ACTIVITY_TYPES" :key="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间从（北京时间）">
          <el-input v-model="filters.start" type="datetime-local" />
        </el-form-item>
        <el-form-item label="开始时间早于（北京时间）">
          <el-input v-model="filters.end" type="datetime-local" />
        </el-form-item>
        <el-button class="activity-search__filters-btn" @click="search(false)">按这些条件查询</el-button>
      </div>
    </el-form>

    <StateBlock
      :loading="busy"
      :error="error"
      :empty="result?.total === 0"
      empty-text="没有找到符合条件的活动，换个说法试试"
      @retry="search(retryModel, lastPage)"
    >
      <div v-if="result?.total" class="activity-search__result">
        <p class="activity-search__result-count">找到 {{ result.total }} 个活动</p>
        <ul class="activity-search__list">
          <li v-for="a in result.list" :key="a.id">
            <router-link
              class="activity-search__item"
              :to="{ name: 'activity-detail', params: { id: a.id }, query: { from: 'search' } }"
            >
              <span class="activity-search__item-icon">
                <Icon :icon="ICONS.calendar" />
              </span>
              <span class="activity-search__item-main">
                <span class="activity-search__item-title">{{ a.title }}</span>
                <span class="activity-search__item-club">{{ a.clubName }}</span>
              </span>
              <span class="activity-search__item-side">
                <span>{{ formatter.format(new Date(a.startTime)) }}（北京时间）</span>
                <span>{{ a.location }}</span>
              </span>
            </router-link>
          </li>
        </ul>
      </div>
      <el-pagination
        v-if="result && result.total > result.pageSize"
        layout="prev, pager, next"
        :current-page="result.page"
        :total="result.total"
        :page-size="result.pageSize"
        @current-change="(page: number) => search(false, page)"
      />
    </StateBlock>
  </div>
</template>

<style scoped>
.activity-search__guide {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 16px 18px;
  margin-bottom: 16px;
  background: var(--app-color-primary-bg);
  border-radius: var(--app-radius-md);
}

.activity-search__guide-icon {
  flex-shrink: 0;
  margin-top: 2px;
  font-size: 28px;
}

.activity-search__guide-title {
  margin: 0 0 4px;
  font-family: var(--app-font-display);
  font-size: 17px;
  font-style: italic;
  color: var(--app-color-primary-deep);
}

.activity-search__guide-desc {
  margin: 0;
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-text-secondary);
}

.activity-search__input {
  font-size: 15px;
}

.activity-search__examples {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin: 12px 0 4px;
}

.activity-search__examples-label {
  font-size: 13px;
  color: var(--app-color-text-secondary);
}

.activity-search__example {
  padding: 6px 14px;
  font-size: 13px;
  color: var(--app-color-text-secondary);
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: 999px;
  cursor: pointer;
  transition:
    color 0.2s,
    border-color 0.2s,
    transform 0.2s;
}

.activity-search__example:hover {
  color: var(--app-color-primary);
  border-color: var(--app-color-primary);
  transform: translateY(-1px);
}

.activity-search__notice {
  padding: 10px 14px;
  margin: 12px 0 0;
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-primary-dark);
  background: var(--app-color-primary-bg);
  border-left: 3px solid var(--app-color-primary);
  border-radius: var(--app-radius-sm);
}

.activity-search__actions {
  display: flex;
  gap: 16px;
  margin-top: 10px;
}

.activity-search__toggle {
  padding: 0;
  font-size: 13px;
  color: var(--app-color-primary);
  background: transparent;
  border: none;
  cursor: pointer;
}

.activity-search__toggle:hover {
  color: var(--app-color-primary-dark);
}

.activity-search__filters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  padding: 16px;
  margin-top: 12px;
  background: var(--app-color-bg);
  border-radius: var(--app-radius-md);
}

.activity-search__filters-btn {
  grid-column: 1 / -1;
  justify-self: start;
}

.activity-search__result-count {
  margin: 18px 0 10px;
  font-size: 13px;
  color: var(--app-color-text-secondary);
}

.activity-search__list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.activity-search__item {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px 14px;
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: var(--app-radius-md);
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.activity-search__item:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-2px);
}

.activity-search__item-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  font-size: 20px;
  background: var(--app-color-primary-bg);
  border-radius: var(--app-radius-sm);
}

.activity-search__item-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.activity-search__item-title {
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--app-color-text);
}

.activity-search__item-club {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.activity-search__item-side {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  align-items: flex-end;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}
</style>
