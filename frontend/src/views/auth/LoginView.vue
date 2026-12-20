<script setup lang="ts">
import { ElMessage, type FormInstance, type FormRules } from 'element-plus'
import { Icon } from '@iconify/vue'
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ICONS } from '@/icons'
import { isMockEnabled } from '@/mock'
import { DEMO_ACCOUNTS } from '@/mock/db'
import { useUserStore } from '@/stores/user'
import { getStoredTheme, toggleTheme, type ThemeMode } from '@/utils/theme'

interface Slide {
  id: number
  icon: (typeof ICONS)[keyof typeof ICONS]
  title: string
  desc: string
  gradient: string
}

/** 轮播页：先用高饱和标志性渐变 + 彩色图标当「海报」，后续可替换成真实活动 / 社团照片 */
const SLIDES: Slide[] = [
  {
    id: 1,
    icon: ICONS.camera,
    title: '用镜头记录校园',
    desc: '摄影社 · 每周外拍 · 作品展',
    gradient: 'linear-gradient(135deg, #f76707 0%, #ff922b 55%, #ffc078 100%)'
  },
  {
    id: 2,
    icon: ICONS.guitar,
    title: '让热爱发出声音',
    desc: '乐队排练 · 草坪音乐节 · 演出季',
    gradient: 'linear-gradient(135deg, #6741d9 0%, #8b7cf6 50%, #a5d8ff 100%)'
  },
  {
    id: 3,
    icon: ICONS.soccerBall,
    title: '汗水与呐喊',
    desc: '篮球 · 足球 · 夜跑 · 运动会',
    gradient: 'linear-gradient(135deg, #0c7040 0%, #16b364 50%, #4dcd8b 100%)'
  },
  {
    id: 4,
    icon: ICONS.handshake,
    title: '把善意变成行动',
    desc: '支教 · 环保 · 社区服务 · 公益',
    gradient: 'linear-gradient(135deg, #e03131 0%, #ff6b6b 50%, #ffd43b 100%)'
  }
]

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const activeTab = ref<'login' | 'register'>('login')
const currentSlide = ref(0)
let slideTimer: ReturnType<typeof setInterval> | undefined

const themeMode = ref<ThemeMode>(getStoredTheme())

const loginFormRef = ref<FormInstance>()
const registerFormRef = ref<FormInstance>()
const loginLoading = ref(false)
const registerLoading = ref(false)

const loginForm = reactive({ account: '', password: '', remember: true })
const registerForm = reactive({ name: '', studentNo: '', email: '', password: '' })

const loginRules: FormRules = {
  account: [{ required: true, message: '请输入学号 / 邮箱', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
}

const registerRules: FormRules = {
  name: [{ required: true, message: '请输入姓名', trigger: 'blur' }],
  studentNo: [{ required: true, message: '请输入学号', trigger: 'blur' }],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' }
  ],
  password: [{ required: true, min: 6, message: '密码至少 6 位', trigger: 'blur' }]
}

function nextSlide(): void {
  currentSlide.value = (currentSlide.value + 1) % SLIDES.length
}

function goSlide(index: number): void {
  currentSlide.value = index
}

function switchTheme(): void {
  themeMode.value = toggleTheme(themeMode.value)
}

onMounted(() => {
  slideTimer = setInterval(nextSlide, 5000)
})

onBeforeUnmount(() => {
  if (slideTimer) clearInterval(slideTimer)
})

function redirectAfterLogin(): void {
  const redirect = route.query.redirect
  void router.push(typeof redirect === 'string' && redirect ? redirect : '/')
}

async function handleLogin(): Promise<void> {
  const form = loginFormRef.value
  if (!form) {
    return
  }
  const valid = await form.validate().catch(() => false)
  if (!valid) {
    return
  }
  loginLoading.value = true
  try {
    const user = await userStore.login({
      account: loginForm.account,
      password: loginForm.password,
      remember: loginForm.remember
    })
    ElMessage.success(`欢迎回来，${user.name}`)
    redirectAfterLogin()
  } catch {
    // 错误提示由请求层统一处理
  } finally {
    loginLoading.value = false
  }
}

async function handleRegister(): Promise<void> {
  const form = registerFormRef.value
  if (!form) {
    return
  }
  const valid = await form.validate().catch(() => false)
  if (!valid) {
    return
  }
  registerLoading.value = true
  try {
    const user = await userStore.register({ ...registerForm })
    ElMessage.success(`注册成功，欢迎你，${user.name}`)
    redirectAfterLogin()
  } catch {
    // 请求层已统一提示错误
  } finally {
    registerLoading.value = false
  }
}

function fillDemo(account: string, password: string): void {
  loginForm.account = account
  loginForm.password = password
}

function handleForgot(): void {
  ElMessage.info('密码找回将在后续迭代开放；演示阶段可直接使用下方演示账号')
}
</script>

<template>
  <div class="login-view">
    <div class="login-view__slides" aria-hidden="true">
      <div
        v-for="(slide, index) in SLIDES"
        :key="slide.id"
        class="login-view__slide"
        :class="{ 'is-active': index === currentSlide }"
        :style="{ background: slide.gradient }"
      >
        <div class="login-view__slide-copy">
          <Icon :icon="slide.icon" class="login-view__slide-icon" />
          <h2>{{ slide.title }}</h2>
          <p>{{ slide.desc }}</p>
        </div>
      </div>
    </div>

    <button class="login-view__theme" type="button" @click="switchTheme">
      <el-icon>
        <Moon v-if="themeMode === 'light'" />
        <Sunny v-else />
      </el-icon>
      <span>{{ themeMode === 'light' ? '深色' : '浅色' }}</span>
    </button>

    <div class="login-view__panel">
      <div class="login-view__brand">
        <Icon :icon="ICONS.seedling" class="login-view__brand-icon" />
        <span class="login-view__brand-name">校园社团</span>
        <span class="login-view__brand-tag">Campus Clubs</span>
      </div>

      <el-tabs v-model="activeTab" class="login-view__tabs" stretch>
        <el-tab-pane label="登录" name="login">
          <el-form
            ref="loginFormRef"
            :model="loginForm"
            :rules="loginRules"
            label-position="top"
            @submit.prevent="handleLogin"
          >
            <el-form-item prop="account">
              <el-input v-model="loginForm.account" placeholder="学号 / 邮箱" size="large" />
            </el-form-item>
            <el-form-item prop="password">
              <el-input
                v-model="loginForm.password"
                placeholder="密码"
                type="password"
                size="large"
                show-password
                @keyup.enter="handleLogin"
              />
            </el-form-item>
            <el-form-item>
              <el-checkbox v-model="loginForm.remember">记住登录状态</el-checkbox>
            </el-form-item>
            <el-button type="primary" size="large" :loading="loginLoading" @click="handleLogin">
              登录
            </el-button>
            <div class="login-view__links">
              <el-link type="primary" underline="never" @click="handleForgot">忘记密码</el-link>
              <el-link type="primary" underline="never" @click="activeTab = 'register'">
                注册新账号
              </el-link>
            </div>
          </el-form>

          <div v-if="isMockEnabled()" class="login-view__demo">
            <span class="login-view__demo-label">演示账号一键填充：</span>
            <el-button
              v-for="account in DEMO_ACCOUNTS"
              :key="account.role"
              size="small"
              round
              @click="fillDemo(account.account, account.password)"
            >
              {{ account.label }} {{ account.account }}
            </el-button>
          </div>
        </el-tab-pane>

        <el-tab-pane label="注册" name="register">
          <el-form
            ref="registerFormRef"
            :model="registerForm"
            :rules="registerRules"
            label-position="top"
            @submit.prevent="handleRegister"
          >
            <div class="login-view__grid">
              <el-form-item label="姓名" prop="name">
                <el-input v-model="registerForm.name" placeholder="姓名" />
              </el-form-item>
              <el-form-item label="学号" prop="studentNo">
                <el-input v-model="registerForm.studentNo" placeholder="学号" />
              </el-form-item>
              <el-form-item label="邮箱" prop="email">
                <el-input v-model="registerForm.email" placeholder="邮箱" />
              </el-form-item>
              <el-form-item label="设置密码" prop="password">
                <el-input
                  v-model="registerForm.password"
                  placeholder="设置密码"
                  type="password"
                  show-password
                />
              </el-form-item>
            </div>
            <el-button
              type="primary"
              size="large"
              :loading="registerLoading"
              @click="handleRegister"
            >
              立即注册
            </el-button>
            <div class="login-view__links">
              <el-link type="primary" underline="never" @click="activeTab = 'login'">
                已有账号，去登录
              </el-link>
            </div>
          </el-form>
        </el-tab-pane>
      </el-tabs>
    </div>

    <div class="login-view__dots">
      <button
        v-for="(slide, index) in SLIDES"
        :key="slide.id"
        type="button"
        class="login-view__dot"
        :class="{ 'is-active': index === currentSlide }"
        :aria-label="`切换到第 ${index + 1} 张`"
        @click="goSlide(index)"
      />
    </div>
  </div>
</template>

<style scoped>
.login-view {
  position: relative;
  display: flex;
  min-height: calc(100vh - var(--app-navbar-height));
  padding: 40px 16px;
  overflow: hidden;
  align-items: center;
  justify-content: center;
  background: var(--app-color-bg);
}

.login-view__slides,
.login-view__slide {
  position: absolute;
  inset: 0;
}

.login-view__slide {
  opacity: 0;
  transition:
    opacity 0.9s ease,
    filter 0.3s ease;
}

.login-view__slide.is-active {
  opacity: 1;
}

/* 深色模式：压暗轮播，避免亮色背景与深色界面反差刺眼 */
html.dark .login-view__slide {
  filter: brightness(0.55) saturate(0.9);
}

.login-view__slide-copy {
  position: absolute;
  bottom: 14%;
  left: 8%;
  max-width: 480px;
  color: #fff;
  text-shadow: 0 2px 20px rgba(0, 0, 0, 0.25);
}

.login-view__slide-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 64px;
  height: 64px;
  margin-bottom: 16px;
  font-size: 32px;
  background: rgba(255, 255, 255, 0.2);
  border: 1px solid rgba(255, 255, 255, 0.35);
  border-radius: 18px;
  backdrop-filter: blur(6px);
}

.login-view__slide-copy h2 {
  margin: 0 0 10px;
  font-family: var(--app-font-display);
  font-size: 34px;
  font-style: italic;
  font-weight: 400;
  letter-spacing: 1px;
}

.login-view__slide-copy p {
  margin: 0;
  font-size: 15px;
  color: rgba(255, 255, 255, 0.9);
}

.login-view__theme {
  position: absolute;
  top: 16px;
  right: 20px;
  z-index: 3;
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 8px 14px;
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

.login-view__theme:hover {
  box-shadow: var(--app-shadow-card-hover);
  transform: translateY(-1px);
}

.login-view__panel {
  position: relative;
  z-index: 2;
  width: 100%;
  max-width: 424px;
  padding: 24px 28px 18px;
  background: var(--app-color-surface);
  border-radius: var(--app-radius-lg);
  box-shadow: 0 24px 64px rgba(0, 0, 0, 0.24);
}

.login-view__brand {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.login-view__brand-icon {
  font-size: 26px;
}

.login-view__brand-name {
  font-family: var(--app-font-display);
  font-size: 20px;
  font-style: italic;
  letter-spacing: 0.04em;
  color: var(--app-color-primary-deep);
}

.login-view__brand-tag {
  margin-left: auto;
  font-size: 12px;
  color: var(--app-color-text-placeholder);
}

.login-view__links {
  display: flex;
  justify-content: flex-end;
  gap: 16px;
  margin-top: 12px;
}

.login-view__grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.login-view__demo {
  padding-top: 12px;
  margin-top: 4px;
  border-top: 1px dashed var(--app-color-border);
}

.login-view__demo-label {
  margin-right: 8px;
  font-size: 12px;
  color: var(--app-color-text-secondary);
}

.login-view__dots {
  position: absolute;
  bottom: 18px;
  left: 50%;
  z-index: 2;
  display: flex;
  gap: 8px;
  transform: translateX(-50%);
}

.login-view__dot {
  width: 8px;
  height: 8px;
  padding: 0;
  background: rgba(255, 255, 255, 0.45);
  border: none;
  border-radius: 999px;
  cursor: pointer;
  transition:
    width 0.2s,
    background 0.2s;
}

.login-view__dot.is-active {
  width: 22px;
  background: #fff;
}

@media (max-width: 720px) {
  .login-view__slide-copy {
    display: none;
  }
}
</style>
