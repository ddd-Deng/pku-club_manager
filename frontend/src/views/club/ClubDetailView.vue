<script setup lang="ts">
import { ArrowLeft, Document, User } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, reactive, ref, watch, type CSSProperties } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { getClubDetail, updateClub } from '@/api/club'
import { uploadImage } from '@/api/upload'
import ActivityCard from '@/components/ActivityCard.vue'
import StateBlock from '@/components/StateBlock.vue'
import { isMockEnabled } from '@/mock'
import { useUserStore } from '@/stores/user'
import type { ClubDetail } from '@/types/club'
import { categoryColor, CLUB_CATEGORIES } from '@/utils/constants'
import { formatDate } from '@/utils/format'
import { isImageUrl, resolveImageSrc } from '@/utils/media'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const clubId = computed(() => String(route.params.id))
// 同一详情页可能在请求途中切换社团，甚至切回原社团。只接受本次加载的结果。
let revision = 0

const loading = ref(false)
const errorMessage = ref('')
const club = ref<ClubDetail | null>(null)
const activitySort = ref<'time' | 'heat'>('time')

/* ---------- 管理者在主页直接编辑（所见即所得） ---------- */
const editing = ref(false)
const saving = ref(false)
const draft = reactive({
  name: '',
  category: '',
  logo: '',
  cover: '',
  description: '',
  introduction: '',
  tags: [] as string[]
})
const tagInput = ref('')
const imageEditorField = ref<'logo' | 'cover' | null>(null)
const imageUrlInput = ref('')
const fileInputRef = ref<HTMLInputElement>()

/** 当前用户是否可管理本社团：本社社长或系统管理员 */
const canManage = computed(() => {
  if (!club.value) return false
  if (userStore.role === 'admin') return true
  return userStore.role === 'clubAdmin' && userStore.userInfo?.clubId === club.value.id
})

/** 编辑中横幅 / 简介实时预览 draft，否则显示已保存的 club */
const viewClub = computed<ClubDetail | null>(() => {
  if (!club.value) return null
  return editing.value ? { ...club.value, ...draft } : club.value
})

/** 封面头图：有背景图用背景图，否则按分类色渐变 */
const bannerStyle = computed<CSSProperties>(() => {
  const view = viewClub.value
  const cover = view?.cover ?? ''
  if (cover && isImageUrl(cover)) {
    return {
      background: `linear-gradient(180deg, rgba(0, 0, 0, 0.15), rgba(0, 0, 0, 0.55)), url("${resolveImageSrc(cover)}") center / cover no-repeat`
    }
  }
  const catColor = view ? categoryColor(view.category) : 'var(--app-color-primary)'
  return {
    background: `radial-gradient(circle at 92% -20%, rgba(255, 255, 255, 0.25), transparent 55%), linear-gradient(135deg, ${catColor}, var(--app-color-primary))`
  }
})

function startEdit(): void {
  if (!club.value) return
  draft.name = club.value.name
  draft.category = club.value.category
  draft.logo = club.value.logo
  draft.cover = club.value.cover ?? ''
  draft.description = club.value.description
  draft.introduction = club.value.introduction
  draft.tags = [...club.value.tags]
  editing.value = true
}

function cancelEdit(): void {
  editing.value = false
  imageEditorField.value = null
}

/** data URL 只在本地 mock 直接存；连接真实服务器时先上传换成可访问链接 */
async function resolveImage(value: string, filename: string): Promise<string> {
  if (!value.startsWith('data:') || isMockEnabled()) return value
  const blob = await (await fetch(value)).blob()
  const { url } = await uploadImage(blob, filename)
  return url
}

async function saveEdit(): Promise<void> {
  if (!editing.value || saving.value || club.value?.id !== clubId.value) return
  const id = club.value.id
  const version = revision
  if (!draft.name.trim()) {
    ElMessage.warning('社团名称不能为空')
    return
  }
  saving.value = true
  try {
    const [logo, cover] = await Promise.all([
      resolveImage(draft.logo, 'avatar.png'),
      resolveImage(draft.cover, 'cover.png')
    ])
    if (version !== revision) return
    const updated = await updateClub(id, {
      name: draft.name.trim(),
      category: draft.category,
      logo,
      cover,
      description: draft.description,
      introduction: draft.introduction,
      tags: [...draft.tags]
    })
    if (version !== revision) return
    club.value = updated
    cancelEdit()
    ElMessage.success('社团资料已保存')
  } catch {
    // 请求层已统一提示错误
  } finally {
    if (version === revision) saving.value = false
  }
}

/* ---------- 头像 / 背景图设置 ---------- */
function openImageEditor(field: 'logo' | 'cover'): void {
  imageEditorField.value = field
  imageUrlInput.value = draft[field].startsWith('data:') ? '' : draft[field]
}

function applyImageUrl(): void {
  if (imageEditorField.value) {
    draft[imageEditorField.value] = imageUrlInput.value.trim()
  }
  imageEditorField.value = null
}

function clearCover(): void {
  draft.cover = ''
}

function triggerUpload(): void {
  fileInputRef.value?.click()
}

function handleFileChange(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !imageEditorField.value) return
  if (!file.type.startsWith('image/')) {
    ElMessage.warning('请选择图片文件')
    return
  }
  if (file.size > 2 * 1024 * 1024) {
    ElMessage.warning('图片不能超过 2MB')
    return
  }
  const version = revision
  const reader = new FileReader()
  reader.onload = () => {
    if (version === revision && imageEditorField.value) {
      draft[imageEditorField.value] = String(reader.result)
      imageEditorField.value = null
    }
  }
  reader.readAsDataURL(file)
}

/* ---------- 标签编辑 ---------- */
function addTag(): void {
  const value = tagInput.value.trim()
  if (!value) return
  if (draft.tags.length >= 5) {
    ElMessage.warning('标签最多 5 个')
    return
  }
  if (!draft.tags.includes(value)) draft.tags.push(value)
  tagInput.value = ''
}

function removeTag(tag: string): void {
  draft.tags = draft.tags.filter((item) => item !== tag)
}

/* ---------- 数据加载与既有逻辑 ---------- */
/** 数据加载：统一三态，失败交给 StateBlock 展示并提供重试 */
async function loadClub(): Promise<void> {
  const version = ++revision
  if (route.name !== 'club-detail') return
  cancelEdit()
  saving.value = false
  tagInput.value = ''
  imageUrlInput.value = ''
  activitySort.value = 'time'
  club.value = null
  loading.value = true
  errorMessage.value = ''
  try {
    const detail = await getClubDetail(clubId.value, true)
    if (version !== revision) return
    club.value = detail
    // 关系状态改成一次性轻提示，不再常驻页面顶部
    const tip = relationTip.value
    if (tip) {
      ElMessage({ type: tip.type, message: tip.title, showClose: true, duration: 3000 })
    }
  } catch (error) {
    if (version === revision) {
      errorMessage.value = error instanceof Error ? error.message : '加载失败'
    }
  } finally {
    if (version === revision) loading.value = false
  }
}

watch(clubId, loadClub, { immediate: true })
onBeforeUnmount(() => {
  revision++
})

function goBack(): void {
  void router.push('/clubs')
}

function goApply(): void {
  if (club.value?.id !== clubId.value) return
  void router.push({ name: 'club-apply', params: { id: club.value.id } })
}

function goProfile(): void {
  void router.push('/profile')
}

/** 近期活动排序：默认按开始时间，可切换为近 72 小时综合热度 */
const sortedActivities = computed(() => {
  const list = [...(club.value?.recentActivities ?? [])]
  if (activitySort.value === 'heat') {
    return list.sort(
      (a, b) =>
        b.heatScore - a.heatScore ||
        Date.parse(a.startTime) - Date.parse(b.startTime) ||
        a.id.localeCompare(b.id)
    )
  }
  return list.sort((a, b) => new Date(a.startTime).getTime() - new Date(b.startTime).getTime())
})

/** 我与该社团的关系：驱动状态提示与申请按钮，解决"提交后看不到进度"的问题 */
const myStatus = computed(() => club.value?.myStatus ?? null)
const isMember = computed(() => myStatus.value === 'member')
const canApply = computed(() => !isMember.value && myStatus.value !== 'pending')

const applyButtonText = computed(() => {
  if (isMember.value) return '已是成员'
  if (myStatus.value === 'pending') return '申请审核中'
  if (myStatus.value === 'rejected' || myStatus.value === 'approved') return '重新申请'
  return '申请加入'
})

/** 关系提示内容：仅登录后且与该社团已有关系时提示 */
const relationTip = computed(() => {
  switch (myStatus.value) {
    case 'member':
      return {
        type: 'success' as const,
        title: `你已加入${club.value?.name ?? '该社团'}`,
        description: '可在个人中心查看我的入社申请与活动报名记录。'
      }
    case 'approved':
      return {
        type: 'info' as const,
        title: '曾通过入社审核，目前不在成员名单',
        description: '你可以重新提交申请，等待社长审核。'
      }
    case 'pending':
      return {
        type: 'info' as const,
        title: '入社申请审核中',
        description: '社长审核后会通过站内通知告知结果，进度可在个人中心「我的入社申请」查看。'
      }
    case 'rejected':
      return {
        type: 'warning' as const,
        title: '上次入社申请未通过',
        description: '你可以补充申请理由后重新提交。'
      }
    default:
      return null
  }
})
</script>

<template>
  <div class="app-container">
    <el-button class="club-detail__back" text @click="goBack">
      <el-icon><ArrowLeft /></el-icon>
      返回社团广场
    </el-button>

    <StateBlock :loading="loading" :error="errorMessage" @retry="loadClub">
      <template v-if="viewClub">
        <div class="club-detail__banner" :class="{ 'is-editing': editing }" :style="bannerStyle">
          <div class="club-detail__banner-tools">
            <button
              v-if="!editing && canManage"
              type="button"
              class="club-detail__tool"
              @click="startEdit"
            >
              编辑资料
            </button>
            <template v-if="editing">
              <button type="button" class="club-detail__tool" @click="openImageEditor('cover')">
                更换背景
              </button>
              <button
                v-if="viewClub.cover"
                type="button"
                class="club-detail__tool"
                @click="clearCover"
              >
                移除背景
              </button>
            </template>
          </div>

          <div v-if="imageEditorField" class="club-detail__image-editor">
            <p class="club-detail__image-editor-title">
              {{ imageEditorField === 'logo' ? '设置头像（emoji 或图片链接）' : '设置背景图' }}
            </p>
            <el-input
              v-model="imageUrlInput"
              size="small"
              :placeholder="imageEditorField === 'logo' ? '例如 📷 或 https://...' : 'https://...'"
              @keyup.enter="applyImageUrl"
            />
            <div class="club-detail__image-editor-actions">
              <el-button size="small" type="primary" @click="applyImageUrl">应用</el-button>
              <el-button size="small" @click="triggerUpload">上传图片</el-button>
              <el-button size="small" text @click="imageEditorField = null">取消</el-button>
            </div>
            <p class="club-detail__image-editor-tip">
              支持本地上传（jpg / png / webp / gif，不超过 2MB），也可以直接粘贴图片链接
            </p>
          </div>

          <div class="club-detail__banner-main">
            <span class="club-detail__logo-wrap">
              <span
                class="club-detail__logo"
                :class="{ 'is-editable': editing }"
                @click="editing && openImageEditor('logo')"
              >
                <img
                  v-if="isImageUrl(viewClub.logo)"
                  class="club-detail__logo-img"
                  :src="resolveImageSrc(viewClub.logo)"
                  alt=""
                />
                <template v-else>{{ viewClub.logo }}</template>
              </span>
              <span
                v-if="editing"
                class="club-detail__logo-edit"
                @click="openImageEditor('logo')"
                >换</span
              >
            </span>

            <div class="club-detail__title">
              <el-input
                v-if="editing"
                v-model="draft.name"
                class="club-detail__name-input"
                maxlength="30"
              />
              <h2 v-else class="club-detail__name">{{ viewClub.name }}</h2>
              <div class="club-detail__meta">
                <el-select
                  v-if="editing"
                  v-model="draft.category"
                  size="small"
                  class="club-detail__category-select"
                >
                  <el-option v-for="c in CLUB_CATEGORIES" :key="c" :value="c" :label="c" />
                </el-select>
                <span v-else class="club-detail__meta-pill">{{ viewClub.category }}</span>
                <span class="club-detail__meta-item">
                  <el-icon><User /></el-icon>{{ viewClub.memberCount }} 人
                </span>
                <span class="club-detail__meta-item"
                  >成立于 {{ formatDate(viewClub.foundedAt) }}</span
                >
              </div>
            </div>

            <el-button
              v-if="!editing"
              class="club-detail__apply"
              round
              :disabled="!canApply"
              @click="goApply"
            >
              {{ applyButtonText }}
            </el-button>
          </div>
        </div>

        <el-card class="club-detail__intro-card" shadow="never">
          <el-form v-if="editing" label-position="top" @submit.prevent>
            <el-form-item label="一句话简介（卡片展示）">
              <el-input v-model="draft.description" maxlength="60" show-word-limit />
            </el-form-item>
            <el-form-item label="详细介绍">
              <el-input v-model="draft.introduction" type="textarea" :rows="4" />
            </el-form-item>
            <el-form-item label="标签（最多 5 个，回车添加）">
              <div class="club-detail__tag-editor">
                <el-tag
                  v-for="tag in draft.tags"
                  :key="tag"
                  closable
                  effect="plain"
                  @close="removeTag(tag)"
                >
                  {{ tag }}
                </el-tag>
                <el-input
                  v-if="draft.tags.length < 5"
                  v-model="tagInput"
                  class="club-detail__tag-input"
                  placeholder="输入后回车添加"
                  @keyup.enter="addTag"
                />
              </div>
            </el-form-item>
          </el-form>
          <template v-else>
            <div v-if="viewClub.tags.length" class="club-detail__tags">
              <el-tag
                v-for="tag in viewClub.tags"
                :key="tag"
                class="club-detail__tag"
                effect="plain"
                round
                type="info"
              >
                {{ tag }}
              </el-tag>
            </div>
            <p class="club-detail__desc">{{ viewClub.description }}</p>
            <div class="club-detail__intro">{{ viewClub.introduction }}</div>
          </template>
        </el-card>

        <div class="club-detail__grid">
          <div class="club-detail__column">
            <el-card v-if="viewClub.notices.length" shadow="never">
              <h3 class="app-section-title">社团公告</h3>
              <div v-for="notice in viewClub.notices" :key="notice.id" class="club-detail__notice">
                <div class="club-detail__notice-head">
                  <el-icon><Document /></el-icon>
                  <strong>{{ notice.title }}</strong>
                  <span>{{ formatDate(notice.publishedAt) }}</span>
                </div>
                <p>{{ notice.content }}</p>
              </div>
            </el-card>

            <el-card shadow="never">
              <div class="club-detail__activities-head">
                <h3 class="app-section-title">近期活动</h3>
                <div class="club-detail__sort" role="group" aria-label="活动排序">
                  <button
                    type="button"
                    :class="{ 'is-active': activitySort === 'time' }"
                    @click="activitySort = 'time'"
                  >
                    按时间
                  </button>
                  <button
                    type="button"
                    :class="{ 'is-active': activitySort === 'heat' }"
                    @click="activitySort = 'heat'"
                  >
                    按热度
                  </button>
                </div>
              </div>
              <el-empty v-if="!sortedActivities.length" description="暂无活动" :image-size="80" />
              <div
                v-for="activity in sortedActivities"
                :key="activity.id"
                class="club-detail__activity"
              >
                <ActivityCard :activity="activity" />
              </div>
            </el-card>
          </div>

          <el-card shadow="never" class="club-detail__apply-card">
            <h3 class="app-section-title">加入社团</h3>
            <p class="club-detail__apply-tip">
              对{{ viewClub.name }}感兴趣？登录学生账号提交入社申请，等待社长审核。
            </p>
            <el-button round type="primary" :disabled="!canApply" @click="goApply">
              {{ applyButtonText }}
            </el-button>
            <el-button
              v-if="myStatus && myStatus !== 'none'"
              class="club-detail__profile-link"
              text
              type="primary"
              @click="goProfile"
            >
              查看我的申请进度
            </el-button>
          </el-card>
        </div>
      </template>
    </StateBlock>

    <div v-if="editing" class="club-detail__edit-bar">
      <span class="club-detail__edit-hint">编辑预览中，改动实时可见</span>
      <el-button @click="cancelEdit">取消</el-button>
      <el-button type="primary" :loading="saving" @click="saveEdit">保存修改</el-button>
    </div>

    <input
      ref="fileInputRef"
      type="file"
      accept="image/*"
      class="club-detail__file-input"
      @change="handleFileChange"
    />
  </div>
</template>

<style scoped>
.club-detail__back {
  margin-bottom: 8px;
  padding-left: 0;
}

.club-detail__banner {
  position: relative;
  overflow: hidden;
  padding: 28px;
  margin-bottom: 16px;
  color: #fff;
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-hero);
}

.club-detail__banner.is-editing {
  outline: 2px dashed rgba(255, 255, 255, 0.55);
  outline-offset: -10px;
}

.club-detail__banner-tools {
  position: absolute;
  top: 16px;
  right: 16px;
  z-index: 2;
  display: flex;
  gap: 8px;
}

.club-detail__tool {
  padding: 6px 14px;
  font-size: 13px;
  color: #fff;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.4);
  border-radius: 999px;
  cursor: pointer;
  backdrop-filter: blur(6px);
  transition: background 0.2s;
}

.club-detail__tool:hover {
  background: rgba(255, 255, 255, 0.34);
}

.club-detail__image-editor {
  position: absolute;
  top: 60px;
  right: 16px;
  z-index: 3;
  width: min(300px, calc(100% - 32px));
  padding: 14px;
  color: var(--app-color-text);
  background: var(--app-color-surface);
  border-radius: var(--app-radius-md);
  box-shadow: var(--app-shadow-card-hover);
}

.club-detail__image-editor-title {
  margin: 0 0 8px;
  font-size: 13px;
  font-weight: 600;
}

.club-detail__image-editor-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 10px;
}

.club-detail__image-editor-tip {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 18px;
  color: var(--app-color-text-placeholder);
}

.club-detail__banner-main {
  display: flex;
  gap: 20px;
  align-items: center;
}

.club-detail__logo-wrap {
  position: relative;
  flex-shrink: 0;
}

.club-detail__logo {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 72px;
  height: 72px;
  overflow: hidden;
  font-size: 36px;
  background: var(--app-color-surface);
  border: 3px solid rgba(255, 255, 255, 0.7);
  border-radius: 50%;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.2);
}

.club-detail__logo.is-editable {
  cursor: pointer;
}

.club-detail__logo-edit {
  position: absolute;
  right: -4px;
  bottom: -4px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 12px;
  color: #fff;
  background: var(--app-color-primary);
  border: 2px solid #fff;
  border-radius: 50%;
  box-shadow: var(--app-shadow-card);
  cursor: pointer;
}

.club-detail__logo-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.club-detail__title {
  flex: 1;
  min-width: 0;
}

.club-detail__name {
  margin: 0 0 10px;
  font-family: var(--app-font-display);
  font-size: 24px;
  font-style: italic;
  font-weight: 400;
  letter-spacing: 0.02em;
}

.club-detail__name-input {
  max-width: 320px;
  margin-bottom: 10px;
}

.club-detail__category-select {
  width: 140px;
}

.club-detail__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: center;
  font-size: 13px;
}

.club-detail__meta-pill {
  padding: 3px 12px;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 999px;
}

.club-detail__meta-item {
  display: flex;
  gap: 4px;
  align-items: center;
  color: rgba(255, 255, 255, 0.9);
}

.club-detail__apply {
  flex-shrink: 0;
  color: var(--app-color-primary-dark);
  background: #fff;
  border: none;
}

.club-detail__apply:hover {
  color: var(--app-color-primary-dark);
  background: rgba(255, 255, 255, 0.92);
}

.club-detail__intro-card {
  margin-bottom: 16px;
}

.club-detail__tags {
  margin-bottom: 6px;
}

.club-detail__tag {
  margin: 0 8px 8px 0;
}

.club-detail__tag-editor {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.club-detail__tag-input {
  width: 160px;
}

.club-detail__desc {
  margin: 4px 0 10px;
  color: var(--app-color-text-secondary);
}

.club-detail__intro {
  font-size: 13px;
  line-height: 22px;
  color: var(--app-color-text-secondary);
  white-space: pre-line;
}

.club-detail__grid {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.club-detail__column {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.club-detail__activities-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.club-detail__activities-head .app-section-title {
  margin-bottom: 0;
}

.club-detail__sort {
  display: flex;
  gap: 4px;
  padding: 3px;
  background: var(--app-color-bg);
  border-radius: 999px;
}

.club-detail__sort button {
  padding: 5px 14px;
  font-size: 13px;
  color: var(--app-color-text-secondary);
  background: transparent;
  border: none;
  border-radius: 999px;
  cursor: pointer;
  transition:
    color 0.2s,
    background 0.2s;
}

.club-detail__sort button.is-active {
  font-weight: 600;
  color: var(--app-color-primary);
  background: var(--app-color-surface);
  box-shadow: var(--app-shadow-card);
}

.club-detail__notice {
  padding: 12px 0;
  border-bottom: 1px solid var(--app-color-border);
}

.club-detail__notice:last-child {
  border-bottom: none;
}

.club-detail__notice-head {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 14px;
}

.club-detail__notice-head span {
  margin-left: auto;
  font-size: 12px;
  color: var(--app-color-text-placeholder);
}

.club-detail__notice p {
  margin: 8px 0 0;
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-text-secondary);
}

.club-detail__activity + .club-detail__activity {
  margin-top: 12px;
}

.club-detail__apply-card {
  position: sticky;
  top: 80px;
}

.club-detail__apply-tip {
  font-size: 13px;
  line-height: 20px;
  color: var(--app-color-text-secondary);
}

.club-detail__profile-link {
  margin-top: 4px;
  padding-left: 0;
}

/* 编辑时的浮动操作条 */
.club-detail__edit-bar {
  position: fixed;
  right: 24px;
  bottom: 84px;
  z-index: 101;
  max-width: calc(100% - 48px);
  flex-wrap: wrap;
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px 16px;
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-card-hover);
}

.club-detail__edit-hint {
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.club-detail__file-input {
  display: none;
}

@media (max-width: 992px) {
  .club-detail__grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .club-detail__banner-main {
    flex-wrap: wrap;
  }
}
@media (max-width: 540px) {
  .club-detail__banner {
    padding: 20px 16px;
  }

  .club-detail__banner-tools {
    position: static;
    flex-wrap: wrap;
    justify-content: flex-end;
    margin-bottom: 12px;
  }

  .club-detail__banner-main {
    gap: 12px;
  }

  .club-detail__edit-bar {
    right: 16px;
    max-width: calc(100% - 32px);
  }

  .club-detail__edit-hint {
    flex-basis: 100%;
  }
}
</style>
