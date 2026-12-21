import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

import { getUnreadCount } from '@/api/notification'
import { useUserStore } from '@/stores/user'

export const useNotificationStore = defineStore('notifications', () => {
  const userStore = useUserStore()
  const unreadCount = ref(0)
  let revision = 0

  async function refresh(): Promise<void> {
    const token = userStore.token
    const current = ++revision
    if (!token) {
      unreadCount.value = 0
      return
    }
    try {
      const count = await getUnreadCount()
      if (current === revision && userStore.token === token) unreadCount.value = count
    } catch {
      // 保留最近一次成功读取的数量，避免网络错误误报为已读。
    }
  }

  function reset(): void {
    revision++
    unreadCount.value = 0
  }

  watch(() => userStore.token, reset, { flush: 'sync' })

  return { unreadCount, refresh }
})
