<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { getReadableDocuments, searchDocuments } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import { useAiChatStore } from '@/stores/aiChat'
import { useUserStore } from '@/stores/user'
import type { AiSearchQuery, KbDocument } from '@/types/ai'
import { KB_VISIBILITY_LABELS, TOKEN_STORAGE_KEY } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'
import { getToken } from '@/utils/storage'

import AiClubSelect from './AiClubSelect.vue'
import AiDocumentContentDialog from './AiDocumentContentDialog.vue'

const KEYWORD_MAX_LENGTH = 200
const PAGE_SIZE = 10
const emit = defineEmits<{ attached: [] }>()

type DocumentRequest =
  | { kind: 'browse'; params: { clubId?: string; page: number; pageSize: number } }
  | { kind: 'search'; params: AiSearchQuery }

const user = useUserStore()
const chat = useAiChatStore()
const keyword = ref('')
const clubId = ref('')
const loading = ref(false)
const errorMessage = ref('')
const documents = ref<KbDocument[]>([])
const total = ref(0)
const lastQuery = ref<DocumentRequest>()
const selectedDocument = ref<KbDocument>()
const sessionChanged = ref(false)
const searching = computed(() => loading.value && lastQuery.value?.kind === 'search')
const attachmentAction = computed(() => (chat.attachment ? '替换资料' : '加入问答'))
let latestRequest = 0

async function loadData(query: DocumentRequest): Promise<void> {
  if (!checkSession()) return
  const request = ++latestRequest
  lastQuery.value = query
  selectedDocument.value = undefined
  loading.value = true
  errorMessage.value = ''
  documents.value = []
  total.value = 0
  try {
    const result =
      query.kind === 'browse'
        ? await getReadableDocuments(query.params)
        : { list: await searchDocuments(query.params), total: 0 }
    if (request === latestRequest && checkSession()) {
      const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE))
      if (query.kind === 'browse' && query.params.page > lastPage) {
        browse(lastPage)
        return
      }
      documents.value = result.list
      total.value = result.total
    }
  } catch (error) {
    if (request === latestRequest) {
      errorMessage.value = error instanceof Error ? error.message : '文档加载失败'
    }
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function browse(page = 1): void {
  void loadData({
    kind: 'browse',
    params: { clubId: clubId.value || undefined, page, pageSize: PAGE_SIZE }
  })
}

function changeClub(id: string): void {
  clubId.value = id
  const previous = lastQuery.value
  if (previous?.kind === 'search') {
    void loadData({ kind: 'search', params: { ...previous.params, clubId: id || undefined } })
  } else {
    browse()
  }
}

function submit(): void {
  const text = keyword.value.trim()
  if (!text || text.length > KEYWORD_MAX_LENGTH || searching.value) return
  void loadData({ kind: 'search', params: { keyword: text, clubId: clubId.value || undefined } })
}

function retry(): void {
  if (lastQuery.value) void loadData(lastQuery.value)
}

function showContent(document: KbDocument): void {
  if (checkSession()) selectedDocument.value = document
}

function addToChat(document: KbDocument): void {
  if (!checkSession()) return
  if (chat.clubId && chat.clubId !== document.clubId) {
    ElMessage.warning('这份文档不属于当前问答的社团。可新建对话后选择该社团。')
    return
  }
  if (chat.attachDocument(document)) emit('attached')
}

function clear(): void {
  latestRequest += 1
  keyword.value = ''
  clubId.value = ''
  lastQuery.value = undefined
  selectedDocument.value = undefined
  documents.value = []
  total.value = 0
  loading.value = false
  errorMessage.value = ''
}

function showReadableDocuments(): void {
  keyword.value = ''
  browse()
}

function resetFilters(): void {
  clubId.value = ''
  showReadableDocuments()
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
  browse()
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
      <AiClubSelect
        :model-value="clubId"
        class="ai-search__club"
        label="检索社团"
        @update:model-value="changeClub"
      />
      <el-button native-type="submit" type="primary" :disabled="!keyword.trim() || searching">
        检索文档
      </el-button>
      <el-button v-if="lastQuery?.kind === 'search'" @click="showReadableDocuments">
        浏览文档
      </el-button>
      <el-button
        :disabled="!keyword && !clubId && lastQuery?.kind !== 'search'"
        @click="resetFilters"
      >
        清空
      </el-button>
    </form>

    <div v-if="lastQuery" aria-live="polite" :aria-busy="loading">
      <h3 class="ai-search__results-title">
        {{ lastQuery.kind === 'browse' ? '可读文档' : '检索结果' }}
      </h3>
      <StateBlock
        :loading="loading"
        :error="errorMessage"
        :empty="documents.length === 0"
        :empty-text="
          lastQuery.kind === 'browse' ? '暂无可查看的文档' : '未找到符合条件且你有权查看的文档'
        "
        @retry="retry"
      >
        <ul
          class="ai-search__results"
          :aria-label="lastQuery.kind === 'browse' ? '可读文档' : '检索结果'"
        >
          <li v-for="document in documents" :key="document.id" class="ai-search__result">
            <div class="ai-search__result-heading">
              <strong>{{ document.title }}</strong>
              <div class="ai-search__result-actions">
                <el-button
                  link
                  type="primary"
                  :aria-label="`查看正文：${document.title}`"
                  @click="showContent(document)"
                >
                  查看正文
                </el-button>
                <el-button
                  link
                  type="primary"
                  :aria-label="`${attachmentAction}：${document.title}`"
                  :disabled="chat.sending || chat.messagesLoading || Boolean(chat.messagesError)"
                  @click="addToChat(document)"
                >
                  {{ attachmentAction }}
                </el-button>
              </div>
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
        <el-pagination
          v-if="lastQuery.kind === 'browse' && total > PAGE_SIZE"
          class="ai-search__pagination"
          :current-page="lastQuery.params.page"
          :page-size="PAGE_SIZE"
          :total="total"
          layout="prev, pager, next"
          :pager-count="5"
          @current-change="browse"
        />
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

.ai-search__results-title {
  margin: 16px 0 0;
  font-size: 16px;
}

.ai-search__results {
  margin: 0;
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

.ai-search__result-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}

.ai-search__result-actions .el-button {
  margin-left: 0;
}

.ai-search__metadata {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  margin-top: 4px;
  color: var(--app-color-text-secondary);
}

.ai-search__pagination {
  margin-top: 12px;
}
</style>
