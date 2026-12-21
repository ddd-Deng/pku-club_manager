<script setup lang="ts">
import { Bell, Search } from '@element-plus/icons-vue'
import { Icon } from '@iconify/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AiFloatingWidget from '@/components/ai/AiFloatingWidget.vue'
import { ICONS } from '@/icons'
import { useNotificationStore } from '@/stores/notifications'
import { useUserStore } from '@/stores/user'
import { ROLE_LABELS } from '@/utils/constants'
import { getStoredTheme, toggleTheme, type ThemeMode } from '@/utils/theme'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()

const notifications = useNotificationStore()
const searchKeyword = ref('')
const themeMode = ref<ThemeMode>(getStoredTheme())

const navItems = [
  { path: '/', label: '首页' },
  { path: '/clubs', label: '社团广场' },
  { path: '/ai', label: 'AI 问答' }
]

const activePath = computed(() => (route.path.startsWith('/clubs') ? '/clubs' : route.path))
const roleLabel = computed(() => (userStore.role ? ROLE_LABELS[userStore.role] : ''))

function submitSearch(): void {
  const keyword = searchKeyword.value.trim()
  void router.push({ path: '/search', query: keyword ? { keyword } : {} })
}

function goNotifications(): void {
  void router.push('/notifications')
}

function switchTheme(): void {
  themeMode.value = toggleTheme(themeMode.value)
}

function handleCommand(command: string): void {
  if (command === 'logout') {
    void handleLogout()
    return
  }
  void router.push(`/${command}`)
}

async function handleLogout(): Promise<void> {
  await userStore.logout()
  void router.push('/login')
}

onMounted(() => notifications.refresh())
watch(() => userStore.token, () => void notifications.refresh())
watch(() => route.path, () => void notifications.refresh())
</script>

<template>
  <div class="front-layout">
    <header class="front-navbar">
      <div class="front-navbar__inner">
        <router-link class="front-navbar__logo" to="/">
          <Icon :icon="ICONS.seedling" class="front-navbar__logo-icon" />
          <span class="front-navbar__logo-text">校园社团</span>
        </router-link>

        <nav class="front-navbar__nav">
          <router-link
            v-for="item in navItems"
            :key="item.path"
            :to="item.path"
            class="front-navbar__link"
            :class="{ 'is-active': activePath === item.path }"
          >
            {{ item.label }}
          </router-link>
        </nav>

        <div class="front-navbar__actions">
          <form class="front-navbar__search" role="search" @submit.prevent="submitSearch">
            <el-input
              v-model="searchKeyword"
              placeholder="搜索社团 / 活动"
              :prefix-icon="Search"
              clearable
            />
          </form>

          <el-tooltip :content="themeMode === 'light' ? '切换深色' : '切换浅色'" placement="bottom">
            <el-button circle :aria-label="themeMode === 'light' ? '切换深色' : '切换浅色'" @click="switchTheme">
              <el-icon>
                <Moon v-if="themeMode === 'light'" />
                <Sunny v-else />
              </el-icon>
            </el-button>
          </el-tooltip>

          <el-badge :value="notifications.unreadCount" :hidden="notifications.unreadCount === 0">
            <el-button :icon="Bell" circle aria-label="消息通知" @click="goNotifications" />
          </el-badge>

          <el-dropdown v-if="userStore.isLoggedIn" @command="handleCommand">
            <span class="front-navbar__user" :aria-label="userStore.userInfo?.name || '个人菜单'">
              <span class="front-navbar__avatar">{{ userStore.userInfo?.avatar }}</span>
              <span class="front-navbar__name">{{ userStore.userInfo?.name }}</span>
              <el-tag size="small" type="info" effect="plain">{{ roleLabel }}</el-tag>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item v-if="userStore.role === 'clubAdmin'" command="admin">
                  管理后台
                </el-dropdown-item>
                <el-dropdown-item v-if="userStore.role === 'admin'" command="admin/accounts">
                  管理后台
                </el-dropdown-item>
                <el-dropdown-item command="account/password">修改密码</el-dropdown-item>
                <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>

          <el-button v-else type="primary" round @click="router.push('/login')">
            登录 / 注册
          </el-button>
        </div>
      </div>
    </header>

    <main class="front-main">
      <router-view />
    </main>

    <footer class="front-footer">校园社团管理系统（基础 V1.0）· 软件工程课程项目</footer>

    <AiFloatingWidget />
  </div>
</template>

<style scoped>
.front-layout {
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.front-navbar {
  position: sticky;
  top: 0;
  z-index: 100;
  height: var(--app-navbar-height);
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(12px);
  border-bottom: 1px solid var(--app-color-border);
  box-shadow: 0 1px 8px rgba(31, 45, 61, 0.06);
}

html.dark .front-navbar {
  background: rgba(14, 19, 16, 0.86);
}

.front-navbar__inner {
  display: flex;
  align-items: center;
  gap: 24px;
  max-width: var(--app-container-width);
  height: 100%;
  margin: 0 auto;
  padding: 0 16px;
}

.front-navbar__logo {
  display: flex;
  gap: 8px;
  align-items: center;
}

.front-navbar__logo-icon {
  font-size: 26px;
}

.front-navbar__logo-text {
  font-family: var(--app-font-display);
  font-size: 20px;
  font-style: italic;
  letter-spacing: 0.04em;
  color: var(--app-color-primary-deep);
}

.front-navbar__nav {
  display: flex;
  flex: 1;
  gap: 4px;
}

.front-navbar__link {
  padding: 6px 14px;
  color: var(--app-color-text-secondary);
  border-radius: 999px;
  transition:
    color 0.2s,
    background 0.2s;
}

.front-navbar__link:hover {
  color: var(--app-color-primary);
}

.front-navbar__link.is-active {
  font-weight: 600;
  color: var(--app-color-primary);
  background: var(--app-color-primary-bg);
}

.front-navbar__actions {
  display: flex;
  gap: 12px;
  align-items: center;
}

.front-navbar__search {
  width: 220px;
}

.front-navbar__user {
  display: flex;
  gap: 8px;
  align-items: center;
  color: var(--app-color-text);
  cursor: pointer;
  outline: none;
}

.front-navbar__avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  font-size: 18px;
  background: var(--app-color-primary-bg);
  border-radius: 50%;
}

.front-navbar__name {
  font-size: 14px;
}

.front-main {
  flex: 1;
}

.front-footer {
  padding: 16px;
  font-size: 12px;
  color: var(--app-color-text-secondary);
  text-align: center;
}

@media (max-width: 768px) {
  .front-navbar {
    height: auto;
  }

  .front-navbar__inner {
    flex-wrap: wrap;
    gap: 8px;
    padding: 8px 12px;
  }

  .front-navbar__logo {
    flex-shrink: 0;
  }

  .front-navbar__nav {
    order: 1;
    flex: 1 0 100%;
    justify-content: space-around;
  }

  .front-navbar__link {
    padding: 6px 10px;
    white-space: nowrap;
  }

  .front-navbar__actions {
    gap: 6px;
    margin-left: auto;
  }

  .front-navbar__search,
  .front-navbar__name,
  .front-navbar__user .el-tag {
    display: none;
  }

  .front-navbar__actions :deep(.el-button + .el-button) {
    margin-left: 0;
  }
}
</style>
