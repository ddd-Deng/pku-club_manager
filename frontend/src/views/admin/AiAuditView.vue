<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import { getAuditLogs } from '@/api/audit'
import StateBlock from '@/components/StateBlock.vue'
import type { AiAuditAction, AiAuditLog, AiAuditStatus } from '@/types/ai'
import { AI_AUDIT_ACTION_LABELS, AI_AUDIT_STATUS_LABELS } from '@/utils/constants'
import { formatAuditErrorCode, formatDateTime } from '@/utils/format'

/** AI 调用审计（仅系统管理员）：只展示接口返回的元数据，没有任何内容文本，也不能修改 */
const actionOptions = Object.entries(AI_AUDIT_ACTION_LABELS) as [AiAuditAction, string][]
const statusOptions = Object.entries(AI_AUDIT_STATUS_LABELS) as [AiAuditStatus, string][]
const STATUS_TYPES: Record<AiAuditStatus, 'success' | 'info' | 'warning' | 'danger'> = {
  ok: 'success',
  no_hit: 'info',
  denied: 'warning',
  error: 'danger'
}

const loading = ref(false)
const errorMessage = ref('')
const logs = ref<AiAuditLog[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(10)
const filters = reactive<{
  userId: string
  clubId: string
  action: AiAuditAction | ''
  status: AiAuditStatus | ''
  range: [Date, Date] | null
}>({ userId: '', clubId: '', action: '', status: '', range: null })

let latestLoad = 0

async function loadData(): Promise<void> {
  const current = ++latestLoad
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await getAuditLogs({
      userId: filters.userId.trim() || undefined,
      clubId: filters.clubId.trim() || undefined,
      action: filters.action || undefined,
      status: filters.status || undefined,
      from: filters.range?.[0].toISOString(),
      to: filters.range?.[1].toISOString(),
      page: page.value,
      pageSize: pageSize.value
    })
    if (current !== latestLoad) return
    logs.value = result.list
    total.value = result.total
  } catch (error) {
    if (current !== latestLoad) return
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  } finally {
    if (current === latestLoad) loading.value = false
  }
}

function search(): void {
  page.value = 1
  void loadData()
}

function resetFilters(): void {
  Object.assign(filters, { userId: '', clubId: '', action: '', status: '', range: null })
  search()
}

function orDash(value: string | number | null): string | number {
  return value ?? '—'
}

onMounted(loadData)
</script>

<template>
  <el-card class="audit-view" shadow="never">
    <h2 class="app-section-title">AI 审计</h2>
    <p class="audit-view__intro">
      只记录元数据：不包含问题、回答、资料内容或密钥。记录只能查看，不能修改或删除。
    </p>

    <div class="audit-view__filters">
      <el-input
        v-model="filters.userId"
        class="audit-view__id"
        placeholder="用户 ID"
        aria-label="用户 ID"
        maxlength="36"
        clearable
        @keyup.enter="search"
      />
      <el-input
        v-model="filters.clubId"
        class="audit-view__id"
        placeholder="社团 ID"
        aria-label="社团 ID"
        maxlength="36"
        clearable
        @keyup.enter="search"
      />
      <el-select
        v-model="filters.action"
        class="audit-view__select audit-view__action"
        aria-label="操作类型"
        placeholder="全部操作"
      >
        <el-option label="全部操作" value="" />
        <el-option v-for="[key, label] in actionOptions" :key="key" :label="label" :value="key" />
      </el-select>
      <el-select
        v-model="filters.status"
        class="audit-view__select audit-view__status"
        aria-label="结果"
        placeholder="全部结果"
      >
        <el-option label="全部结果" value="" />
        <el-option v-for="[key, label] in statusOptions" :key="key" :label="label" :value="key" />
      </el-select>
      <el-date-picker
        v-model="filters.range"
        class="audit-view__range"
        type="datetimerange"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
        range-separator="至"
      />
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </div>

    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="logs.length === 0"
      empty-text="没有符合条件的记录"
      @retry="loadData"
    >
      <el-table :data="logs" row-key="id">
        <el-table-column label="时间" width="150">
          <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="90">
          <template #default="{ row }">
            {{ AI_AUDIT_ACTION_LABELS[row.action as AiAuditAction] }}
          </template>
        </el-table-column>
        <el-table-column label="结果" width="90">
          <template #default="{ row }">
            <el-tag :type="STATUS_TYPES[row.status as AiAuditStatus]" disable-transitions>
              {{ AI_AUDIT_STATUS_LABELS[row.status as AiAuditStatus] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="userId" label="用户 ID" min-width="120" show-overflow-tooltip />
        <el-table-column label="社团 ID" min-width="90" show-overflow-tooltip>
          <template #default="{ row }">{{ orDash(row.clubId) }}</template>
        </el-table-column>
        <el-table-column label="对话 ID" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ orDash(row.conversationId) }}</template>
        </el-table-column>
        <el-table-column label="错误码" width="80">
          <template #default="{ row }">{{ formatAuditErrorCode(row.errorCode) }}</template>
        </el-table-column>
        <el-table-column prop="hitCount" label="送入来源数" width="100" />
        <el-table-column label="引用文档 ID" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.refDocIds.join('、') || '—' }}</template>
        </el-table-column>
        <el-table-column prop="questionLength" label="问题字数" width="90" />
        <el-table-column label="模型" min-width="110" show-overflow-tooltip>
          <template #default="{ row }">{{ orDash(row.model) }}</template>
        </el-table-column>
        <el-table-column label="耗时(ms)" width="95">
          <template #default="{ row }">{{ row.latencyMs }}</template>
        </el-table-column>
        <el-table-column label="Token（输入/输出）" width="150">
          <template #default="{ row }">
            {{ orDash(row.promptTokens) }} / {{ orDash(row.completionTokens) }}
          </template>
        </el-table-column>
      </el-table>
    </StateBlock>

    <el-pagination
      v-if="total > 0"
      v-model:current-page="page"
      v-model:page-size="pageSize"
      class="audit-view__pagination"
      :page-sizes="[10, 20, 50, 100]"
      :total="total"
      layout="total, sizes, prev, pager, next"
      @current-change="loadData"
      @size-change="search"
    />
  </el-card>
</template>

<style scoped>
.audit-view__intro {
  margin: 0 0 12px;
  color: var(--app-color-text-secondary);
}

.audit-view__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.audit-view__id {
  width: 160px;
}

.audit-view__select {
  width: 130px;
}

.audit-view__filters :deep(.audit-view__range) {
  flex: 0 1 360px;
}

.audit-view__pagination {
  flex-wrap: wrap;
  margin-top: 12px;
}
</style>
