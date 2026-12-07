<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { searchDocuments } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import { useUserStore } from '@/stores/user'
import type { AiSearchQuery, KbDocument } from '@/types/ai'
import { KB_VISIBILITY_LABELS, TOKEN_STORAGE_KEY } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'
import { getToken } from '@/utils/storage'

import AiClubSelect from './AiClubSelect.vue'
import AiDocumentContentDialog from './AiDocumentContentDialog.vue'

const KEYWORD_MAX_LENGTH = 200
const user = useUserStore()
const keyword = ref('')
const clubId = ref('')
const loading = ref(false)
const errorMessage = ref('')
const documents = ref<KbDocument[]>([])
const lastQuery = ref<AiSearchQuery>()
const selectedDocument = ref<KbDocument>()
const sessionChanged = ref(false)
let latestRequest = 0

async function loadData(query: AiSearchQuery): Promise<void> {
  const request = ++latestRequest
  lastQuery.value = query
  selectedDocument.value = undefined
  loading.value = true
  errorMessage.value = ''
  documents.value = []
  try {
    const found = await searchDocuments(query)
    if (request === latestRequest && checkSession()) documents.value = found
  } catch (error) {
    if (request === latestRequest) {
      errorMessage.value = error instanceof Error ? error.message : '文档检索失败'
    }
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function submit(): void {
  const text = keyword.value.trim()
  if (!text || text.length > KEYWORD_MAX_LENGTH || loading.value) return
  if (checkSession()) void loadData({ keyword: text, clubId: clubId.value || undefined })
}

function retry(): void {
  if (lastQuery.value && checkSession()) void loadData(lastQuery.value)
}

function showContent(document: KbDocument): void {
  if (checkSession()) selectedDocument.value = document
}

function clear(): void {
  latestRequest += 1
  keyword.value = ''
  clubId.value = ''
  lastQuery.value = undefined
  selectedDocument.value = undefined
  documents.value = []
  loading.value = false
  errorMessage.value = ''
}

function checkSession(): boolean {
  sessionChanged.value = user.token !== getToken()
  if (sessionChanged.value) clear()
  return !sessionChanged.value
}

function handleStorageChange(event: StorageEvent): void {
  if (
    event.storageArea === localStorage &&
    (event.key === TOKEN_STORAGE_KEY || event.key === null)
  ) {
    checkSession()
  }
}

watch(
  () => user.token,
  () => {
    clear()
    sessionChanged.value = false
  },
  { flush: 'sync' }
)
onMounted(() => {
  window.addEventListener('storage', handleStorageChange)
  checkSession()
})
onBeforeUnmount(() => {
  window.removeEventListener('storage', handleStorageChange)
  clear()
})
</script>

<template>
  <section aria-label="文档检索">
    <el-alert
      v-if="sessionChanged"
      type="info"
      title="登录状态已在另一个标签页变更，请刷新页面后继续。"
      :closable="false"
      show-icon
    />
    <form v-else class="ai-search__form" @submit.prevent="submit">
      <el-input
        v-model="keyword"
        class="ai-search__keyword"
        :maxlength="KEYWORD_MAX_LENGTH"
        required
        aria-label="文档关键词"
        placeholder="输入标题或正文关键词"
      />
      <AiClubSelect v-model="clubId" class="ai-search__club" label="检索社团" />
      <el-button native-type="submit" type="primary" :disabled="!keyword.trim() || loading">
        检索文档
      </el-button>
      <el-button :disabled="!keyword && !clubId && !lastQuery" @click="clear">清空</el-button>
    </form>

    <div v-if="lastQuery" aria-live="polite" :aria-busy="loading">
      <StateBlock
        :loading="loading"
        :error="errorMessage"
        :empty="documents.length === 0"
        empty-text="未找到符合条件且你有权查看的文档"
        @retry="retry"
      >
        <ul class="ai-search__results" aria-label="检索结果">
          <li v-for="document in documents" :key="document.id" class="ai-search__result">
            <div class="ai-search__result-heading">
              <strong>{{ document.title }}</strong>
              <el-button
                link
                type="primary"
                :aria-label="`查看正文：${document.title}`"
                @click="showContent(document)"
              >
                查看正文
              </el-button>
            </div>
            <div class="ai-search__metadata">
              <span>{{ document.clubName }}</span>
              <span>上传于 {{ formatDateTime(document.uploadedAt) }}</span>
              <el-tag size="small" effect="plain">
                {{ KB_VISIBILITY_LABELS[document.visibility] }}
              </el-tag>
            </div>
          </li>
        </ul>
      </StateBlock>
    </div>
    <AiDocumentContentDialog :document="selectedDocument" @close="selectedDocument = undefined" />
  </section>
</template>

<style scoped>
.ai-search__form {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.ai-search__keyword {
  flex: 1 1 240px;
}

.ai-search__club {
  flex: 0 1 220px;
}

.ai-search__form .el-button {
  margin-left: 0;
}

.ai-search__results {
  margin: 16px 0 0;
  padding: 0;
  list-style: none;
}

.ai-search__result {
  padding: 12px 0;
  overflow-wrap: anywhere;
  border-bottom: 1px solid var(--app-color-border);
}

.ai-search__result-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  justify-content: space-between;
}

.ai-search__metadata {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  margin-top: 4px;
  color: var(--app-color-text-secondary);
}
</style>
