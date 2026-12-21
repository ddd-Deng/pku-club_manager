<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onMounted, ref } from 'vue'

import { getReservations, reviewReservation } from '@/api/venue'
import StateBlock from '@/components/StateBlock.vue'
import type { ReservationStatus, ReviewReservationPayload, VenueReservation } from '@/types/venue'
import { formatDateTime } from '@/utils/format'

const PAGE_SIZE = 10
const STATUS_LABELS: Record<ReservationStatus, string> = {
  pending: '待审批',
  approved: '已通过',
  rejected: '已拒绝'
}
const STATUS_COLORS = {
  pending: 'warning',
  approved: 'success',
  rejected: 'danger'
} as const

const reservations = ref<VenueReservation[]>([])
const status = ref<ReservationStatus | ''>('pending')
const page = ref(1)
const total = ref(0)
const loading = ref(false)
const errorMessage = ref('')
const selected = ref<VenueReservation | null>(null)
const action = ref<ReviewReservationPayload['action']>('approve')
const comment = ref('')
const dialogVisible = ref(false)
const reviewing = ref(false)

async function loadData(): Promise<void> {
  if (loading.value) return
  loading.value = true
  errorMessage.value = ''
  try {
    const query = { status: status.value || undefined, pageSize: PAGE_SIZE }
    let result = await getReservations({ ...query, page: page.value })
    // 审批后当前页可能为空，移到最后一个有效页面。
    const lastPage = Math.max(1, Math.ceil(result.total / PAGE_SIZE))
    if (page.value > lastPage) {
      page.value = lastPage
      result = await getReservations({ ...query, page: lastPage })
    }
    reservations.value = result.list
    total.value = result.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function filter(): void {
  page.value = 1
  void loadData()
}

function openReview(
  reservation: VenueReservation,
  decision: ReviewReservationPayload['action']
): void {
  selected.value = reservation
  action.value = decision
  comment.value = ''
  dialogVisible.value = true
}

async function submitReview(): Promise<void> {
  if (reviewing.value || !selected.value) return
  reviewing.value = true
  try {
    await reviewReservation(selected.value.id, {
      action: action.value,
      comment: comment.value.trim()
    })
    ElMessage.success(action.value === 'approve' ? '预约已通过' : '预约已拒绝')
  } catch {
    // 请求层提示失败原因，刷新以获取其他管理员可能已提交的审批结果。
  } finally {
    dialogVisible.value = false
    await loadData()
    reviewing.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <el-card shadow="never" class="venue-approval">
    <h2 class="app-section-title">场地物资审批</h2>
    <p>查看各社团提交的场地和物资预约单，审批结果将通过站内通知反馈给申请人。</p>
    <div class="venue-approval__filters">
      <el-radio-group v-model="status" :disabled="loading || reviewing" @change="filter">
        <el-radio-button value="pending">待审批</el-radio-button>
        <el-radio-button value="approved">已通过</el-radio-button>
        <el-radio-button value="rejected">已拒绝</el-radio-button>
        <el-radio-button value="">全部</el-radio-button>
      </el-radio-group>
      <el-button :disabled="loading || reviewing" @click="loadData">刷新</el-button>
    </div>
    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="reservations.length === 0"
      empty-text="暂无符合条件的预约单"
      @retry="loadData"
    >
      <el-table :data="reservations" row-key="id">
        <el-table-column prop="clubName" label="申请社团" min-width="120" />
        <el-table-column prop="venueName" label="预约场地" min-width="160" />
        <el-table-column prop="date" label="预约日期" width="115" />
        <el-table-column prop="timeSlot" label="时段" width="120" />
        <el-table-column prop="purpose" label="用途" min-width="180" show-overflow-tooltip />
        <el-table-column label="物资" min-width="140">
          <template #default="{ row }">{{ row.items?.join('、') || '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <el-tag :type="STATUS_COLORS[row.status as ReservationStatus]">
              {{ STATUS_LABELS[row.status as ReservationStatus] }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="提交时间" width="160">
          <template #default="{ row }">{{ formatDateTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="审批意见" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.comment || '—' }}</template>
        </el-table-column>
        <el-table-column label="审批时间" width="160">
          <template #default="{ row }">
            {{ row.reviewedAt ? formatDateTime(row.reviewedAt) : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <template v-if="row.status === 'pending'">
              <el-button
                link
                type="success"
                :disabled="reviewing"
                @click="openReview(row, 'approve')"
                >通过</el-button
              >
              <el-button link type="danger" :disabled="reviewing" @click="openReview(row, 'reject')"
                >拒绝</el-button
              >
            </template>
            <span v-else>已处理</span>
          </template>
        </el-table-column>
      </el-table>
    </StateBlock>
    <el-pagination
      v-if="total > 0 && !errorMessage"
      v-model:current-page="page"
      :page-size="PAGE_SIZE"
      :total="total"
      :disabled="loading || reviewing"
      layout="prev, pager, next, total"
      @current-change="loadData"
    />
    <el-dialog
      v-model="dialogVisible"
      :title="action === 'approve' ? '通过预约' : '拒绝预约'"
      width="min(520px, 95vw)"
      :close-on-click-modal="!reviewing"
      :close-on-press-escape="!reviewing"
      :show-close="!reviewing"
    >
      <el-descriptions v-if="selected" :column="1" border>
        <el-descriptions-item label="申请社团">{{ selected.clubName }}</el-descriptions-item>
        <el-descriptions-item label="预约场地">{{ selected.venueName }}</el-descriptions-item>
        <el-descriptions-item label="预约时段"
          >{{ selected.date }} {{ selected.timeSlot }}</el-descriptions-item
        >
        <el-descriptions-item label="用途">{{ selected.purpose }}</el-descriptions-item>
        <el-descriptions-item label="物资">{{
          selected.items?.join('、') || '—'
        }}</el-descriptions-item>
      </el-descriptions>
      <el-form label-position="top" class="venue-approval__comment">
        <el-form-item label="审批意见（选填）">
          <el-input
            v-model="comment"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            :disabled="reviewing"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="reviewing" @click="dialogVisible = false">取消</el-button>
        <el-button
          :type="action === 'approve' ? 'primary' : 'danger'"
          :loading="reviewing"
          @click="submitReview"
        >
          {{ action === 'approve' ? '确认通过' : '确认拒绝' }}
        </el-button>
      </template>
    </el-dialog>
  </el-card>
</template>

<style scoped>
.venue-approval__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}
.venue-approval .el-pagination,
.venue-approval__comment {
  margin-top: 20px;
}
</style>
