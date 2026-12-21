<script setup lang="ts">
import { Calendar, OfficeBuilding, User } from '@element-plus/icons-vue'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  getNotifications,
  markAllNotificationsRead,
  markNotificationRead
} from '@/api/notification'
import StateBlock from '@/components/StateBlock.vue'
import { useNotificationStore } from '@/stores/notifications'
import type { NotificationItem, NotificationType } from '@/types/notification'
import type { PageResult } from '@/types/common'
import { NOTIFICATION_TYPE_LABELS } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'

type TypeFilter = 'all' | NotificationType

const router = useRouter()
const notifications = useNotificationStore()

const loading = ref(false)
const errorMessage = ref('')
const result = ref<PageResult<NotificationItem> | null>(null)
const marking = ref(false)
let loadRevision = 0

const typeFilter = ref<TypeFilter>('all')
const onlyUnread = ref(false)
const page = ref(1)
const pageSize = 8

const typeOptions: Array<{ value: TypeFilter; label: string }> = [
  { value: 'all', label: '全部通知' },
  { value: 'application', label: NOTIFICATION_TYPE_LABELS.application },
  { value: 'activity', label: NOTIFICATION_TYPE_LABELS.activity },
  { value: 'venue', label: NOTIFICATION_TYPE_LABELS.venue }
]

const typeIcon = {
  application: User,
  activity: Calendar,
  venue: OfficeBuilding
}

async function loadData(): Promise<void> {
  const revision = ++loadRevision
  loading.value = true
  errorMessage.value = ''
  try {
    const query = {
      type: typeFilter.value === 'all' ? undefined : typeFilter.value,
      read: onlyUnread.value ? false : undefined,
      page: page.value,
      pageSize
    }
    let list = await getNotifications(query)
    if (revision !== loadRevision) return
    const lastPage = Math.max(1, Math.ceil(list.total / pageSize))
    if (page.value > lastPage) {
      page.value = lastPage
      list = await getNotifications({ ...query, page: lastPage })
    }
    if (revision === loadRevision) result.value = list
  } catch (error) {
    if (revision === loadRevision) {
      errorMessage.value = error instanceof Error ? error.message : '加载失败'
    }
  } finally {
    if (revision === loadRevision) loading.value = false
  }
}

/** el-tabs 的切换事件是 tab-change，不是 change；参数为选中的页签名 */
function handleTypeChange(name: string | number): void {
  typeFilter.value = String(name) as TypeFilter
  page.value = 1
  void loadData()
}

/** 「仅看未读」由 v-model 直接翻转 onlyUnread，这里只负责重置分页并重新加载，不能再翻转一次 */
function handleUnreadChange(): void {
  page.value = 1
  void loadData()
}

function handlePageChange(next: number): void {
  page.value = next
  void loadData()
}

async function handleClick(item: NotificationItem): Promise<void> {
  if (marking.value) return
  marking.value = true
  try {
    if (!item.read) {
      await markNotificationRead(item.id)
      await Promise.all([loadData(), notifications.refresh()])
    }
    if (item.link) void router.push(item.link)
  } catch {
    // 请求层已提示失败，保留原通知以便重试。
  } finally {
    marking.value = false
  }
}

async function markAllRead(): Promise<void> {
  if (marking.value) return
  marking.value = true
  try {
    await markAllNotificationsRead()
    await Promise.all([loadData(), notifications.refresh()])
  } catch {
    // 请求层已提示失败，保留原通知以便重试。
  } finally {
    marking.value = false
  }
}

onMounted(() => {
  void loadData()
  void notifications.refresh()
})
</script>

<template>
  <div class="app-container notification-view">
    <div class="notification-view__head">
      <div class="notification-view__title">
        <h2 class="notification-view__heading">消息通知</h2>
        <el-badge v-if="notifications.unreadCount > 0" :value="notifications.unreadCount" type="danger" />
      </div>
      <el-button text type="primary" :disabled="notifications.unreadCount === 0 || marking" @click="markAllRead">
        全部标为已读
      </el-button>
    </div>

    <div class="notification-view__filters">
      <el-tabs :model-value="typeFilter" class="notification-view__tabs" @tab-change="handleTypeChange">
        <el-tab-pane v-for="option in typeOptions" :key="option.value" :name="option.value" :label="option.label" />
      </el-tabs>
      <el-checkbox v-model="onlyUnread" @change="handleUnreadChange">仅看未读</el-checkbox>
    </div>

    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="(result?.list.length ?? 0) === 0"
      empty-text="暂无相关通知"
      @retry="loadData"
    >
      <ul class="notification-list">
        <li
          v-for="item in result?.list ?? []"
          :key="item.id"
          class="notification-list__item"
          :class="{ 'is-unread': !item.read }"
          @click="handleClick(item)"
        >
          <span class="notification-list__icon">
            <el-icon><component :is="typeIcon[item.type]" /></el-icon>
          </span>
          <div class="notification-list__main">
            <div class="notification-list__title-row">
              <span class="notification-list__title">{{ item.title }}</span>
              <span v-if="!item.read" class="notification-list__dot" />
            </div>
            <p class="notification-list__content">{{ item.content }}</p>
          </div>
          <span class="notification-list__time">{{ formatDateTime(item.createdAt) }}</span>
        </li>
      </ul>

      <el-pagination
        v-if="(result?.total ?? 0) > pageSize"
        class="notification-view__pagination"
        :current-page="page"
        :page-size="pageSize"
        :total="result?.total ?? 0"
        layout="total, prev, pager, next"
        background
        @current-change="handlePageChange"
      />
    </StateBlock>
  </div>
</template>

<style scoped>
.notification-view__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.notification-view__title {
  display: flex;
  gap: 10px;
  align-items: center;
}

.notification-view__heading {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
}

.notification-view__filters {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.notification-view__tabs {
  flex: 1;
  min-width: 0;
}

.notification-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.notification-list__item {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 16px;
  background: var(--app-color-surface);
  border-radius: var(--app-radius-md);
  box-shadow: var(--app-shadow-card);
  cursor: pointer;
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.notification-list__item:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-2px);
}

.notification-list__item.is-unread {
  border-left: 3px solid var(--app-color-primary);
}

.notification-list__icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  font-size: 18px;
  color: var(--app-color-primary);
  background: var(--app-color-primary-bg);
  border-radius: var(--app-radius-sm);
}

.notification-list__main {
  flex: 1;
  min-width: 0;
}

.notification-list__title-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.notification-list__title {
  font-size: 15px;
  font-weight: 600;
}

.notification-list__item.is-unread .notification-list__title {
  color: var(--app-color-text);
}

.notification-list__dot {
  width: 8px;
  height: 8px;
  background: var(--app-color-danger);
  border-radius: 50%;
}

.notification-list__content {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-text-secondary);
}

.notification-list__time {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--app-color-text-placeholder);
}

.notification-view__pagination {
  justify-content: center;
  margin-top: 24px;
}
@media (max-width: 540px) {
  .notification-view__tabs {
    flex-basis: 100%;
  }

  .notification-list__item {
    flex-wrap: wrap;
    gap: 8px;
    padding: 12px;
  }

  .notification-list__time {
    flex-basis: 100%;
    text-align: right;
  }

  .notification-list__content {
    overflow-wrap: anywhere;
  }
}
</style>
