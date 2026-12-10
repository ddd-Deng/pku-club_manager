import { ref } from 'vue'

// 请求结束后重新向服务端读取余额，失败或中途停止也可能已经扣次。
export const quotaRevision = ref(0)
export function refreshAiQuota() {
  quotaRevision.value++
}
