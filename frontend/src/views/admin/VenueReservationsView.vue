<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onMounted, ref } from 'vue'

import { ApiError } from '@/api/request'
import { getReservations, reviewReservation } from '@/api/venue'
import StateBlock from '@/components/StateBlock.vue'
import type { ReservationStatus, ReviewReservationPayload, VenueReservation } from '@/types/venue'
import { formatDateTime } from '@/utils/format'

const statuses = {
  pending: { label: '待审批', type: 'warning' },
  approved: { label: '已通过', type: 'success' },
  rejected: { label: '已拒绝', type: 'danger' }
} as const
const status = ref<ReservationStatus | ''>('pending')
const page = ref(1)
const pageSize = 10
const total = ref(0)
const reservations = ref<VenueReservation[]>([])
const loading = ref(false)
const errorMessage = ref('')
const selected = ref<VenueReservation | null>(null)
const action = ref<ReviewReservationPayload['action']>('approve')
const comment = ref('')
const saving = ref(false)

async function load(nextPage = page.value): Promise<void> {
  if (loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    const query = { status: status.value || undefined, pageSize }
    let result = await getReservations({ ...query, page: nextPage })
    // 审完末页最后一条待审批单后，返回仍有数据的最后一页。
    const lastPage = Math.max(1, Math.ceil(result.total / pageSize))
    if (nextPage > lastPage) {
      result = await getReservations({ ...query, page: lastPage })
    }
    page.value = result.page
    total.value = result.total
    reservations.value = result.list
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '预约单加载失败'
  } finally {
    loading.value = false
  }
}

function openReview(row: VenueReservation, decision: ReviewReservationPayload['action']): void {
  selected.value = row
  action.value = decision
  comment.value = ''
}

async function submitReview(): Promise<void> {
  if (!selected.value || saving.value) return
  saving.value = true
  try {
    await reviewReservation(selected.value.id, {
      action: action.value,
      comment: comment.value.trim() || undefined
    })
    ElMessage.success(action.value === 'approve' ? '预约已通过' : '预约已拒绝')
  } catch (error) {
    // 请求层已提示错误。预约已被其他管理员处理或已不存在时，同步列表。
    if (!(error instanceof ApiError && [1410, 1404].includes(error.code))) return
  } finally {
    saving.value = false
  }
  selected.value = null
  await load()
}

onMounted(() => load())
</script>

<template>
  <el-card shadow="never">
    <h2 class="app-section-title">场地预约审批</h2>
    <div class="reservation-filters">
      <el-radio-group
        v-model="status"
        aria-label="审批状态"
        :disabled="loading || saving"
        @change="load(1)"
      >
        <el-radio-button v-for="(item, key) in statuses" :key="key" :value="key">
          {{ item.label }}
        </el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <el-button :disabled="loading || saving" @click="load()">刷新</el-button>
    </div>

    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="!reservations.length"
      :empty-text="status === 'pending' ? '暂无待审批预约单' : '暂无符合条件的预约单'"
      @retry="load()"
    >
      <el-table :data="reservations" row-key="id">
        <el-table-column prop="clubName" label="申请社团" min-width="120" />
        <el-table-column prop="venueName" label="场地" min-width="150" />
        <el-table-column label="预约时间" width="135">
          <template #default="{ row }">{{ row.date }}<br />{{ row.timeSlot }}</template>
        </el-table-column>
        <el-table-column prop="purpose" label="用途" min-width="150" show-overflow-tooltip />
        <el-table-column label="物资" min-width="120" show-overflow-tooltip>
          <template #default="{ row }">{{ row.items.join('、') || '—' }}</template>
        </el-table-column>
        <el-table-column label="提交时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statuses[row.status as ReservationStatus].type">
              {{ statuses[row.status as ReservationStatus].label }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="status !== 'pending'" label="审批意见" min-width="160">
          <template #default="{ row }">
            {{ row.comment || '—' }}
            <div v-if="row.reviewedAt" class="review-time">
              {{ formatDateTime(row.reviewedAt) }}
            </div>
          </template>
        </el-table-column>
        <el-table-column
          v-if="!status || status === 'pending'"
          label="操作"
          fixed="right"
          width="130"
        >
          <template #default="{ row }">
            <template v-if="row.status === 'pending'">
              <el-button link type="primary" @click="openReview(row, 'approve')">通过</el-button>
              <el-button link type="danger" @click="openReview(row, 'reject')">拒绝</el-button>
            </template>
            <span v-else>—</span>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination
        v-if="total > pageSize"
        :current-page="page"
        :page-size="pageSize"
        :total="total"
        layout="total, prev, pager, next"
        @current-change="load"
      />
    </StateBlock>

    <el-dialog
      :model-value="Boolean(selected)"
      :title="action === 'approve' ? '通过预约' : '拒绝预约'"
      width="min(500px, 95vw)"
      :show-close="!saving"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      @close="selected = null"
    >
      <el-descriptions v-if="selected" :column="1" border>
        <el-descriptions-item label="申请社团">{{ selected.clubName }}</el-descriptions-item>
        <el-descriptions-item label="场地">{{ selected.venueName }}</el-descriptions-item>
        <el-descriptions-item label="预约时间"
          >{{ selected.date }} {{ selected.timeSlot }}</el-descriptions-item
        >
        <el-descriptions-item label="用途">{{ selected.purpose }}</el-descriptions-item>
        <el-descriptions-item label="物资">{{
          selected.items.join('、') || '无'
        }}</el-descriptions-item>
      </el-descriptions>
      <el-input
        v-model="comment"
        type="textarea"
        :rows="3"
        maxlength="500"
        show-word-limit
        aria-label="审批意见"
        placeholder="审批意见（选填，提交后社长可查看）"
        :disabled="saving"
      />
      <template #footer>
        <el-button :disabled="saving" @click="selected = null">取消</el-button>
        <el-button
          :type="action === 'approve' ? 'primary' : 'danger'"
          :loading="saving"
          @click="submitReview"
        >
          {{ action === 'approve' ? '确认通过' : '确认拒绝' }}
        </el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<style scoped>
.reservation-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  justify-content: space-between;
  margin: 16px 0;
}

.review-time {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}

.el-pagination,
.el-textarea {
  margin-top: 16px;
}
</style>
