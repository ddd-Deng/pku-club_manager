<script setup lang="ts">
import AiChatPanel from '@/components/ai/AiChatPanel.vue'
import AiDocumentSearch from '@/components/ai/AiDocumentSearch.vue'
</script>

<template>
  <div class="app-container">
    <el-card class="ai-view" shadow="never">
      <h2 class="app-section-title">AI 知识库问答</h2>
      <el-tabs>
        <el-tab-pane label="问答">
          <div class="ai-view__panel">
            <AiChatPanel />
          </div>
        </el-tab-pane>
        <el-tab-pane label="文档检索" lazy>
          <AiDocumentSearch />
        </el-tab-pane>
      </el-tabs>
    </el-card>
  </div>
</template>

<style scoped>
.ai-view__panel {
  height: max(520px, calc(100vh - 300px));
}

@media (max-width: 992px) {
  .ai-view__panel {
    height: max(640px, calc(100vh - 240px));
  }
}
</style>
