<script setup lang="ts">
import { Icon } from '@iconify/vue'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { getActivities, getTrendingActivities } from '@/api/activity'
import { getClubs } from '@/api/club'
import ActivityCard from '@/components/ActivityCard.vue'
import CardScroller from '@/components/CardScroller.vue'
import ClubCard from '@/components/ClubCard.vue'
import StateBlock from '@/components/StateBlock.vue'
import { ICONS } from '@/icons'
import type { Activity, TrendingActivity } from '@/types/activity'
import type { Club } from '@/types/club'

/** 心情关键词：点击后带一句自然语言进入 AI 找活动，由 AI 解析并匹配 */
const MOODS = [
  { key: 'quiet', label: '安静治愈', icon: ICONS.herb, query: '推荐一些安静、治愈的活动' },
  { key: 'lively', label: '热闹狂欢', icon: ICONS.partyPopper, query: '推荐一些热闹、有现场感的活动' },
  { key: 'active', label: '热血运动', icon: ICONS.fire, query: '推荐一些运动、竞技类的活动' },
  { key: 'art', label: '文艺浪漫', icon: ICONS.artistPalette, query: '推荐一些文艺、演出类的活动' },
  { key: 'grow', label: '成长实践', icon: ICONS.seedling, query: '推荐一些实践、志愿、成长类的活动' }
]

const router = useRouter()

const clubs = ref<Club[]>([])
const activities = ref<Activity[]>([])
const trendingList = ref<TrendingActivity[]>([])
const rankingFailed = ref(false)
const rankingLoading = ref(true)
const clubsTotal = ref(0)
const activitiesTotal = ref(0)
const loading = ref(true)
const errorMessage = ref('')

async function loadRanking(): Promise<void> {
  rankingLoading.value = true
  rankingFailed.value = false
  try {
    trendingList.value = await getTrendingActivities()
  } catch {
    rankingFailed.value = true
  } finally {
    rankingLoading.value = false
  }
}

async function loadData(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  void loadRanking()
  try {
    const [clubPage, activityFeed] = await Promise.all([
      getClubs({ page: 1, pageSize: 12 }),
      getActivities({ page: 1, pageSize: 30 })
    ])
    clubs.value = clubPage.list
    clubsTotal.value = clubPage.total
    activitiesTotal.value = activityFeed.total
    // 近期活动：未来的按开始时间从近到远，最多取 12 条供滑动浏览
    const now = Date.now()
    const upcoming = activityFeed.list.filter((item) => new Date(item.startTime).getTime() >= now)
    const source = upcoming.length > 0 ? upcoming : activityFeed.list
    activities.value = [...source]
      .sort((a, b) => new Date(a.startTime).getTime() - new Date(b.startTime).getTime())
      .slice(0, 12)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function pickMood(mood: (typeof MOODS)[number]): void {
  void router.push({ name: 'ai-qa', query: { tab: 'activities', q: mood.query } })
}

function goActivity(id: string): void {
  void router.push(`/activities/${id}`)
}

onMounted(loadData)
</script>

<template>
  <div class="home-view">
    <section class="home-hero">
      <div class="home-hero__inner">
        <div class="home-hero__main">
          <span class="home-hero__badge">
            <Icon :icon="ICONS.seedling" class="home-hero__badge-icon" />
            校园社团一站式平台
          </span>
          <h1 class="home-hero__title">一个账号，发现全校社团与活动</h1>
          <p class="home-hero__subtitle">发现兴趣社团 · 报名校园活动 · 管理社团事务</p>

          <div class="home-hero__moods">
            <span class="home-hero__moods-label">今天心情怎么样？</span>
            <button
              v-for="mood in MOODS"
              :key="mood.key"
              type="button"
              class="home-mood"
              @click="pickMood(mood)"
            >
              <Icon :icon="mood.icon" class="home-mood__icon" />
              {{ mood.label }}
            </button>
          </div>

          <div class="home-hero__stats">
            <div class="home-stat">
              <strong>{{ clubsTotal }}</strong>
              <span>社团总数</span>
            </div>
            <div class="home-stat">
              <strong>{{ activitiesTotal }}</strong>
              <span>活动总数</span>
            </div>
            <div class="home-stat">
              <strong>{{ trendingList[0]?.heatScore ?? '—' }}</strong>
              <span>榜首热度</span>
            </div>
          </div>
        </div>

        <aside class="home-hero__ranking">
          <div class="home-ranking">
            <div class="home-ranking__head">
              <h3>
                <Icon :icon="ICONS.fire" class="home-ranking__fire" />
                活动热度榜
              </h3>
              <span title="有效报名 × 10 + 访问 × 1 + 搜索进入 × 2">近 72 小时</span>
            </div>
            <ol v-if="trendingList.length" class="home-ranking__list">
              <li
                v-for="(item, index) in trendingList"
                :key="item.id"
                class="home-ranking__item"
                @click="goActivity(item.id)"
              >
                <span class="home-ranking__rank" :class="{ 'is-top': index < 3 }">
                  {{ index + 1 }}
                </span>
                <div class="home-ranking__body">
                  <span class="home-ranking__title">{{ item.title }}</span>
                  <span class="home-ranking__meta">
                    {{ item.clubName }}
                  </span>
                </div>
                <strong class="home-ranking__score">{{ item.heatScore }} 热度</strong>
              </li>
            </ol>
            <div v-else-if="rankingLoading" class="home-ranking__empty">加载中…</div>
            <el-button v-else-if="rankingFailed" text @click="loadRanking"
              >加载失败，点击重试</el-button
            >
            <div v-else class="home-ranking__empty">暂无上榜活动</div>
          </div>
        </aside>
      </div>
    </section>

    <div class="app-container">
      <StateBlock
        :loading="loading"
        :error="errorMessage"
        :empty="clubs.length === 0 && activities.length === 0"
        @retry="loadData"
      >
        <section class="home-section">
          <div class="home-section__head">
            <h2 class="app-section-title">社团推荐</h2>
            <div class="home-section__links">
              <router-link class="home-section__more" :to="{ name: 'ai-qa', query: { tab: 'recommend' } }">
                按我的兴趣选社团
              </router-link>
              <router-link class="home-section__more" to="/clubs">查看全部 →</router-link>
            </div>
          </div>
          <CardScroller>
            <ClubCard
              v-for="(club, index) in clubs"
              :key="club.id"
              :club="club"
              :index="index"
              class="home-section__club-card"
            />
          </CardScroller>
        </section>

        <section class="home-section">
          <div class="home-section__head">
            <h2 class="app-section-title">近期活动</h2>
            <router-link class="home-section__more" to="/search">查看全部 →</router-link>
          </div>
          <CardScroller>
            <ActivityCard
              v-for="(activity, index) in activities"
              :key="activity.id"
              :activity="activity"
              :index="index"
              class="home-section__activity-card"
            />
          </CardScroller>
        </section>
      </StateBlock>
    </div>
  </div>
</template>

<style scoped>
.home-hero {
  position: relative;
  overflow: hidden;
  padding: 56px 16px 48px;
  background: var(--app-gradient-hero);
  border-bottom: 1px solid var(--app-color-border);
}

.home-hero::before,
.home-hero::after {
  position: absolute;
  border-radius: 50%;
  content: '';
  pointer-events: none;
}

.home-hero::before {
  top: -140px;
  right: -90px;
  width: 380px;
  height: 380px;
  background: radial-gradient(circle, rgba(22, 179, 100, 0.1) 0%, transparent 70%);
}

.home-hero::after {
  bottom: -180px;
  left: -110px;
  width: 340px;
  height: 340px;
  background: radial-gradient(circle, rgba(77, 205, 139, 0.12) 0%, transparent 70%);
}

.home-hero__inner {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 380px;
  gap: 48px;
  align-items: center;
  max-width: var(--app-container-width);
  margin: 0 auto;
}

.home-hero__badge {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 6px 14px;
  margin-bottom: 18px;
  font-size: 13px;
  color: var(--app-color-primary-dark);
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: 999px;
  box-shadow: var(--app-shadow-card);
}

.home-hero__badge-icon {
  font-size: 15px;
}

.home-hero__title {
  margin: 0 0 14px;
  font-family: var(--app-font-display);
  font-size: var(--app-font-hero);
  font-style: italic;
  font-weight: 400;
  line-height: 1.25;
  color: var(--app-color-primary-deep);
  letter-spacing: 0.02em;
}

.home-hero__subtitle {
  margin: 0;
  font-size: var(--app-font-subtitle);
  color: var(--app-color-text-secondary);
}

.home-hero__moods {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin: 22px 0 28px;
}

.home-hero__moods-label {
  margin-right: 4px;
  font-size: 14px;
  color: var(--app-color-text-secondary);
}

.home-mood {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 8px 16px;
  font-size: 14px;
  color: var(--app-color-text);
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: 999px;
  box-shadow: var(--app-shadow-card);
  cursor: pointer;
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.home-mood:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-2px);
}

.home-mood__icon {
  font-size: 16px;
}

.home-hero__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
}

.home-stat {
  min-width: 128px;
  padding: 14px 22px;
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-card);
}

.home-stat strong {
  display: block;
  font-family: var(--app-font-display);
  font-size: 28px;
  font-style: italic;
  color: var(--app-color-primary);
  font-variant-numeric: tabular-nums;
}

.home-stat span {
  font-size: 13px;
  color: var(--app-color-text-secondary);
}

.home-ranking {
  padding: 20px;
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-card);
}

.home-ranking__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.home-ranking__head h3 {
  display: flex;
  gap: 6px;
  align-items: center;
  margin: 0;
  font-family: var(--app-font-display);
  font-size: 16px;
  font-style: italic;
}

.home-ranking__fire {
  font-size: 18px;
}

.home-ranking__head span {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.home-ranking__list {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: 0;
  list-style: none;
}

.home-ranking__item {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 0;
  cursor: pointer;
  border-bottom: 1px solid var(--app-color-border);
}

.home-ranking__item:last-child {
  border-bottom: none;
}

.home-ranking__rank {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 13px;
  font-weight: 700;
  color: var(--app-color-text-secondary);
  background: var(--app-color-bg);
  border-radius: 6px;
}

.home-ranking__rank.is-top {
  color: #fff;
  background: linear-gradient(135deg, #f76707, #ffd43b);
}

.home-ranking__body {
  min-width: 0;
}

.home-ranking__score {
  flex-shrink: 0;
  margin-left: auto;
  font-size: 13px;
  color: var(--app-color-primary);
  font-variant-numeric: tabular-nums;
}

.home-ranking__title {
  display: block;
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.home-ranking__meta {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.home-ranking__empty {
  padding: 12px 0;
  font-size: 13px;
  color: var(--app-color-text-secondary);
  text-align: center;
}

.home-section {
  margin-bottom: 32px;
}

.home-section__head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.home-section__head .app-section-title {
  margin-bottom: 0;
}

.home-section__links {
  display: flex;
  gap: 16px;
}

.home-section__more {
  font-size: 13px;
  color: var(--app-color-primary);
}

/* 滑动行里的卡片：固定宽度，随内容多少决定能否滑动 */
.home-section__club-card {
  flex: 0 0 auto;
  width: 264px;
  scroll-snap-align: start;
}

.home-section__activity-card {
  flex: 0 0 auto;
  width: min(340px, 100%);
  scroll-snap-align: start;
}

@media (max-width: 992px) {
  .home-hero__inner {
    grid-template-columns: minmax(0, 1fr);
  }

  .home-hero__title {
    font-size: 28px;
  }
}
</style>
