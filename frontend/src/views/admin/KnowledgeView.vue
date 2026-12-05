<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { getAdminClubs } from '@/api/admin'
import StateBlock from '@/components/StateBlock.vue'
import type { AdminClub } from '@/types/admin'

import KnowledgeBasePanel from './components/KnowledgeBasePanel.vue'

/** 系统管理员的知识库管理：可选择社团上传、查看全部文档元数据并删除 */
const loading = ref(false)
const errorMessage = ref('')
const clubs = ref<AdminClub[]>([])
const clubId = ref('')
const searching = ref(false)

async function loadData(): Promise<void> {
  loading.value = true
  errorMessage.value = ''
  try {
    clubs.value = (await getAdminClubs({ page: 1, pageSize: 100 })).list
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '加载失败'
  } finally {
    loading.value = false
  }
}

/** 社团超过 100 个时按名称远程搜索 */
async function searchClubs(keyword: string): Promise<void> {
  searching.value = true
  try {
    const selected = clubs.value.find((item) => item.id === clubId.value)
    const found = (await getAdminClubs({ page: 1, pageSize: 100, keyword })).list
    clubs.value =
      selected && !found.some((item) => item.id === selected.id) ? [selected, ...found] : found
  } catch {
    /* 请求层统一提示 */
  } finally {
    searching.value = false
  }
}

onMounted(loadData)
</script>

<template>
  <el-card class="knowledge-view" shadow="never">
    <h2 class="app-section-title">知识库管理</h2>
    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="clubs.length === 0 && !searching"
      empty-text="还没有社团"
      @retry="loadData"
    >
      <div class="knowledge-view__club">
        <span>社团</span>
        <el-select
          v-model="clubId"
          class="knowledge-view__select"
          filterable
          remote
          clearable
          :remote-method="searchClubs"
          :loading="searching"
          placeholder="全部社团（选择后可上传）"
          aria-label="社团"
        >
          <el-option v-for="club in clubs" :key="club.id" :label="club.name" :value="club.id" />
        </el-select>
      </div>
      <KnowledgeBasePanel :club-id="clubId ?? ''" show-club />
    </StateBlock>
  </el-card>
</template>

<style scoped>
.knowledge-view__club {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 20px;
}

.knowledge-view__select {
  width: 260px;
}
</style>
