<script setup lang="ts">
import { User } from '@element-plus/icons-vue'
import { computed, type CSSProperties } from 'vue'
import { useRouter } from 'vue-router'

import type { Club } from '@/types/club'
import { categoryColor } from '@/utils/constants'
import { isImageUrl, resolveImageSrc } from '@/utils/media'

const props = defineProps<{ club: Club; index?: number }>()

const router = useRouter()

const cardStyle = computed<CSSProperties>(() => ({
  '--cat-color': categoryColor(props.club.category),
  animationDelay: `${Math.min(props.index ?? 0, 8) * 60}ms`
}))

function goDetail(): void {
  void router.push(`/clubs/${props.club.id}`)
}
</script>

<template>
  <el-card class="club-card" shadow="never" :style="cardStyle" @click="goDetail">
    <div class="club-card__cover">
      <span class="club-card__logo">
        <img
          v-if="isImageUrl(club.logo)"
          class="club-card__logo-img"
          :src="resolveImageSrc(club.logo)"
          alt=""
        />
        <template v-else>{{ club.logo }}</template>
      </span>
    </div>

    <div class="club-card__body">
      <h3 class="club-card__name">{{ club.name }}</h3>
      <div class="club-card__meta">
        <span class="club-card__members">
          <el-icon><User /></el-icon>
          {{ club.memberCount }} 人
        </span>
        <el-tag size="small" effect="plain" :color="'color-mix(in srgb, var(--cat-color) 14%, white)'">
          {{ club.category }}
        </el-tag>
      </div>
      <p class="club-card__desc app-ellipsis-2">{{ club.description }}</p>
      <el-button class="club-card__btn" type="primary" round @click.stop="goDetail">
        进入社团主页
      </el-button>
    </div>
  </el-card>
</template>

<style scoped>
.club-card {
  height: 100%;
  overflow: hidden;
  cursor: pointer;
  animation: club-card-in 0.45s ease both;
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.club-card:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-4px);
}

.club-card__cover {
  position: relative;
  height: 72px;
  margin: -20px -20px 0;
  background: linear-gradient(135deg, var(--cat-color) 0%, var(--app-color-primary-light) 140%);
}

.club-card__logo {
  position: absolute;
  bottom: -24px;
  left: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  overflow: hidden;
  font-size: 28px;
  background: var(--app-color-surface);
  border: 3px solid var(--app-color-surface);
  border-radius: 50%;
  box-shadow: var(--app-shadow-card);
}

.club-card__logo-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.club-card__body {
  padding-top: 26px;
}

.club-card__name {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 700;
}

.club-card__meta {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--app-color-text-secondary);
}

.club-card__members {
  display: flex;
  gap: 4px;
  align-items: center;
}

.club-card__desc {
  min-height: 40px;
  margin: 0 0 14px;
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-text-secondary);
}

.club-card__btn {
  width: 100%;
}

@keyframes club-card-in {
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
