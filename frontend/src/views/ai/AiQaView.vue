<script setup lang="ts">
import AiChatPanel from '@/components/ai/AiChatPanel.vue'
</script>

<template>
  <div class="app-container">
    <el-card class="ai-view" shadow="never">
      <h2 class="app-section-title">AI 知识库问答</h2>
      <div class="ai-view__panel">
        <AiChatPanel />
      </div>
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
