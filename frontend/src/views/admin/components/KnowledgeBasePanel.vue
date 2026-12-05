<script setup lang="ts">
import { Upload } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import { computed, onMounted, ref, watch } from 'vue'

import { deleteDocument, getDocuments, uploadDocument } from '@/api/kb'
import StateBlock from '@/components/StateBlock.vue'
import type { KbDocument, KbVisibility } from '@/types/ai'
import { KB_EXTENSIONS, KB_PRIVACY_NOTICE, KB_VISIBILITY_LABELS } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'
import { checkKbFile } from '@/utils/kbFile'

/**
 * 知识库管理：社长在管理后台使用（clubId 为本社团）；
 * admin 在 /admin/knowledge 使用，未选社团时列出全部文档且不能上传。
 */
const props = withDefaults(defineProps<{ clubId: string; showClub?: boolean }>(), {
  showClub: false
})

const PAGE_SIZE = 10
const visibilityOptions = Object.entries(KB_VISIBILITY_LABELS) as [KbVisibility, string][]

const loading = ref(false)
const errorMessage = ref('')
const documents = ref<KbDocument[]>([])
const total = ref(0)
const page = ref(1)
const deletingId = ref('')

const uploadRef = ref<UploadInstance>()
const file = ref<File | null>(null)
const fileError = ref('')
const visibility = ref<KbVisibility | ''>('')
const uploading = ref(false)

const missing = computed(() => {
  if (!props.clubId) return '请先选择社团'
  if (!file.value) return '请选择文件'
  if (!visibility.value) return '请选择可见级别'
  return ''
})

let latestLoad = 0

async function loadData(): Promise<void> {
  const current = ++latestLoad
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await getDocuments({
      clubId: props.clubId || undefined,
      page: page.value,
      pageSize: PAGE_SIZE
    })
    if (current !== latestLoad) return
    documents.value = result.list
    total.value = result.total
  } catch (error) {
    if (current !== latestLoad) return
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  } finally {
    if (current === latestLoad) loading.value = false
  }
}

function clearSelection(): void {
  file.value = null
  fileError.value = ''
  uploadRef.value?.clearFiles()
}

/** 选择文件时立即检查类型和大小，不合规的文件不会被提交 */
function pick(selected: UploadFile): void {
  const raw = selected.raw
  uploadRef.value?.clearFiles()
  if (!raw) return
  fileError.value = checkKbFile(raw)
  file.value = fileError.value ? null : raw
  if (fileError.value) ElMessage.error(fileError.value)
}

async function submit(): Promise<void> {
  if (missing.value || uploading.value || !file.value || !visibility.value) return
  fileError.value = checkKbFile(file.value)
  if (fileError.value) return
  uploading.value = true
  try {
    await uploadDocument({ file: file.value, visibility: visibility.value, clubId: props.clubId })
    ElMessage.success('文档已上传')
    clearSelection()
    // 每次上传都要重新选择可见级别，避免沿用上一次的选择
    visibility.value = ''
    page.value = 1
    await loadData()
  } catch {
    /* 请求层统一提示；保留已选文件便于重试 */
  } finally {
    uploading.value = false
  }
}

async function remove(item: KbDocument): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `删除“${item.title}”？删除后问答和检索不再使用该文档。`,
      '删除文档',
      { type: 'warning' }
    )
  } catch {
    return
  }
  deletingId.value = item.id
  try {
    await deleteDocument(item.id)
    ElMessage.success('文档已删除')
    if (documents.value.length === 1 && page.value > 1) page.value -= 1
    await loadData()
  } catch {
    /* 请求层统一提示 */
  } finally {
    deletingId.value = ''
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

watch(
  () => props.clubId,
  () => {
    page.value = 1
    visibility.value = ''
    clearSelection()
    void loadData()
  }
)

onMounted(loadData)
</script>

<template>
  <div class="kb-panel">
    <section class="kb-panel__upload">
      <h3 class="app-section-title">上传文档</h3>
      <el-alert
        class="kb-panel__notice"
        type="warning"
        show-icon
        :closable="false"
        :title="KB_PRIVACY_NOTICE"
      />
      <div class="kb-panel__form">
        <el-upload
          ref="uploadRef"
          :auto-upload="false"
          :show-file-list="false"
          :accept="KB_EXTENSIONS.join(',')"
          :disabled="uploading || !props.clubId"
          :on-change="pick"
        >
          <el-button :icon="Upload" :disabled="uploading || !props.clubId">选择文件</el-button>
        </el-upload>
        <el-select
          v-model="visibility"
          class="kb-panel__visibility"
          placeholder="可见级别（必选）"
          aria-label="可见级别"
          :disabled="uploading || !props.clubId"
        >
          <el-option
            v-for="[key, label] in visibilityOptions"
            :key="key"
            :label="label"
            :value="key"
          />
        </el-select>
        <el-button type="primary" :loading="uploading" :disabled="Boolean(missing)" @click="submit">
          上传
        </el-button>
      </div>
      <p v-if="fileError" class="kb-panel__error" role="alert">{{ fileError }}</p>
      <p v-else-if="file" class="kb-panel__hint">
        已选择：{{ file.name }}（{{ formatSize(file.size) }}）
      </p>
      <p class="kb-panel__hint">
        支持 pdf、docx、md、txt，不超过 10 MB。<span v-if="missing">{{ missing }}。</span>
      </p>
    </section>

    <section>
      <h3 class="app-section-title">文档列表</h3>
      <StateBlock
        :loading="loading"
        :error="errorMessage"
        :empty="documents.length === 0"
        empty-text="还没有知识库文档"
        @retry="loadData"
      >
        <el-table :data="documents" row-key="id">
          <el-table-column prop="title" label="文档名称" min-width="200" />
          <el-table-column v-if="props.showClub" prop="clubName" label="社团" min-width="110" />
          <el-table-column label="可见级别" min-width="140">
            <template #default="{ row }">
              <el-tag effect="plain">{{
                KB_VISIBILITY_LABELS[row.visibility as KbVisibility]
              }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="大小" width="100">
            <template #default="{ row }">{{ formatSize(row.size) }}</template>
          </el-table-column>
          <el-table-column prop="uploadedBy" label="上传人" width="110" />
          <el-table-column label="上传时间" width="160">
            <template #default="{ row }">{{ formatDateTime(row.uploadedAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-button
                link
                type="danger"
                :loading="deletingId === row.id"
                :disabled="deletingId !== ''"
                @click="remove(row)"
              >
                删除
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </StateBlock>
      <el-pagination
        v-if="total > PAGE_SIZE"
        v-model:current-page="page"
        class="kb-panel__pagination"
        :page-size="PAGE_SIZE"
        :total="total"
        layout="prev, pager, next, total"
        @current-change="loadData"
      />
    </section>
  </div>
</template>

<style scoped>
.kb-panel {
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.kb-panel__notice {
  margin-bottom: 12px;
}

.kb-panel__form {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.kb-panel__visibility {
  width: 220px;
}

.kb-panel__hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.kb-panel__error {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--app-color-danger);
}

.kb-panel__pagination {
  margin-top: 12px;
}
</style>
