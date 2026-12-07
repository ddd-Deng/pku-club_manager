<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { getClubDetail, getClubs } from '@/api/club'
import type { Club } from '@/types/club'

defineProps<{ label: string; disabled?: boolean }>()
const clubId = defineModel<string>({ required: true })

const clubs = ref<Club[]>([])
const selectedClub = ref<Club>()
const loading = ref(false)
let latestRequest = 0

const options = computed(() => {
  const selected = selectedClub.value
  if (selected?.id === clubId.value && !clubs.value.some((club) => club.id === selected.id)) {
    return [selected, ...clubs.value]
  }
  return clubs.value
})

watch(
  clubId,
  async (id) => {
    selectedClub.value = clubs.value.find((club) => club.id === id)
    if (!id || selectedClub.value) return
    // 从历史对话恢复时，所选社团可能不在当前下拉列表中。
    try {
      const club = await getClubDetail(id)
      if (clubId.value === id) selectedClub.value = club
    } catch {
      // 请求层统一提示。
    }
  },
  { immediate: true }
)

async function searchClubs(keyword = ''): Promise<void> {
  const request = ++latestRequest
  loading.value = true
  try {
    const { list } = await getClubs({ page: 1, pageSize: 100, keyword: keyword.trim() })
    if (request === latestRequest) clubs.value = list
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
    <el-option v-for="club in options" :key="club.id" :label="club.name" :value="club.id" />
  </el-select>
</template>
