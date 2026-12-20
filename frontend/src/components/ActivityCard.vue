<script setup lang="ts">
import { Location, Timer } from '@element-plus/icons-vue'
import { computed, type CSSProperties } from 'vue'
import { useRouter } from 'vue-router'

import type { Activity } from '@/types/activity'
import { ACTIVITY_STATUS_LABELS, activityTypeColor } from '@/utils/constants'
import { formatDateTime } from '@/utils/format'
import { isImageUrl, resolveImageSrc } from '@/utils/media'

const props = defineProps<{ activity: Activity; index?: number }>()

const router = useRouter()

const percent = computed(() =>
  Math.min(100, Math.round((props.activity.registeredCount / props.activity.capacity) * 100))
)

const cardStyle = computed<CSSProperties>(() => ({
  '--cat-color': activityTypeColor(props.activity.type),
  animationDelay: `${Math.min(props.index ?? 0, 8) * 60}ms`
}))

function goDetail(): void {
  void router.push(`/activities/${props.activity.id}`)
}
</script>

<template>
  <el-card class="activity-card" shadow="never" :style="cardStyle" @click="goDetail">
    <div class="activity-card__head">
      <span class="activity-card__cover">
        <img
          v-if="isImageUrl(activity.cover)"
          class="activity-card__cover-img"
          :src="resolveImageSrc(activity.cover)"
          alt=""
        />
        <template v-else>{{ activity.cover }}</template>
      </span>
      <div class="activity-card__head-main">
        <h4 class="activity-card__title app-ellipsis-2">{{ activity.title }}</h4>
        <span class="activity-card__club">{{ activity.clubName }} · {{ activity.type }}</span>
      </div>
      <el-tag :type="activity.status === 'published' ? 'primary' : 'info'" effect="light">
        {{ ACTIVITY_STATUS_LABELS[activity.status] }}
      </el-tag>
    </div>

    <div class="activity-card__meta">
      <span><el-icon><Timer /></el-icon>{{ formatDateTime(activity.startTime) }}</span>
      <span><el-icon><Location /></el-icon>{{ activity.location }}</span>
    </div>

    <div class="activity-card__foot">
      <el-progress
        :percentage="percent"
        :stroke-width="6"
        :show-text="false"
        :color="activityTypeColor(activity.type)"
      />
      <span class="activity-card__count">
        已报名 {{ activity.registeredCount }} / {{ activity.capacity }}
      </span>
    </div>
  </el-card>
</template>

<style scoped>
.activity-card {
  height: 100%;
  cursor: pointer;
  animation: activity-card-in 0.45s ease both;
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.activity-card:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-4px);
}

.activity-card__head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.activity-card__cover {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  overflow: hidden;
  font-size: 24px;
  color: #fff;
  background: linear-gradient(135deg, var(--cat-color), var(--app-color-primary-light));
  border-radius: var(--app-radius-md);
}

.activity-card__cover-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.activity-card__head-main {
  flex: 1;
  min-width: 0;
}

.activity-card__title {
  margin: 0 0 4px;
  font-size: 15px;
  font-weight: 600;
}

.activity-card__club {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.activity-card__meta {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 14px 0;
  font-size: 13px;
  color: var(--app-color-text-secondary);
}

.activity-card__meta span {
  display: flex;
  gap: 4px;
  align-items: center;
}

.activity-card__foot {
  display: flex;
  gap: 10px;
  align-items: center;
}

.activity-card__foot .el-progress {
  flex: 1;
}

.activity-card__count {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

@keyframes activity-card-in {
  from {
    opacity: 0;
    transform: translateY(14px);
  }

  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
