<script setup lang="ts">
import { ref } from 'vue'

import { getClubs } from '@/api/club'
import type { Club } from '@/types/club'

defineProps<{ label: string; disabled?: boolean }>()
const clubId = defineModel<string>({ required: true })

const clubs = ref<Club[]>([])
const loading = ref(false)
let latestRequest = 0

async function searchClubs(keyword = ''): Promise<void> {
  const request = ++latestRequest
  loading.value = true
  try {
    const { list } = await getClubs({ page: 1, pageSize: 100, keyword: keyword.trim() })
    if (request !== latestRequest) return
    const selected = clubs.value.find((club) => club.id === clubId.value)
    clubs.value =
      selected && !list.some((club) => club.id === selected.id) ? [selected, ...list] : list
  } catch {
    // 请求层统一提示，重新展开可重试。
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

function onVisibleChange(visible: boolean): void {
  if (visible) void searchClubs()
}
</script>

<template>
  <el-select
    v-model="clubId"
    filterable
    remote
    clearable
    value-on-clear=""
    placeholder="全部社团"
    :aria-label="label"
    :disabled="disabled"
    :remote-method="searchClubs"
    :loading="loading"
    @visible-change="onVisibleChange"
  >
    <el-option v-for="club in clubs" :key="club.id" :label="club.name" :value="club.id" />
  </el-select>
</template>
