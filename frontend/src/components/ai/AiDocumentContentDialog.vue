<script setup lang="ts">
import { ref, watch } from 'vue'

import { getDocumentContent } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import { useUserStore } from '@/stores/user'
import type { KbDocument } from '@/types/ai'
import { getToken } from '@/utils/storage'

const props = defineProps<{ document: Pick<KbDocument, 'id' | 'title'> | undefined }>()
const emit = defineEmits<{ close: [] }>()
const user = useUserStore()

const content = ref('')
const loading = ref(false)
const errorMessage = ref('')
let latestRequest = 0

async function loadData(): Promise<void> {
  const request = ++latestRequest
  const document = props.document
  content.value = ''
  errorMessage.value = ''
  const token = user.token
  const isCurrent = () => request === latestRequest && token === user.token && token === getToken()
  loading.value = false
  if (!document || !isCurrent()) return
  loading.value = true
  try {
    const result = await getDocumentContent(document.id)
    if (isCurrent()) content.value = result.content
  } catch (error) {
    if (isCurrent()) {
      errorMessage.value = error instanceof Error ? error.message : '正文加载失败'
    }
  } finally {
    if (isCurrent()) loading.value = false
  }
}

watch(() => props.document, loadData, { immediate: true })
</script>

<template>
  <el-dialog
    :model-value="Boolean(document)"
    :title="document?.title ?? '文档正文'"
    width="min(720px, calc(100vw - 32px))"
    append-to-body
    @update:model-value="(visible: boolean) => !visible && emit('close')"
  >
    <StateBlock
      :loading="loading"
      :error="errorMessage"
      :empty="!content"
      empty-text="暂无可查看的正文"
      @retry="loadData"
    >
      <div class="ai-document-content__text" role="region" aria-label="文档正文" tabindex="0">
        {{ content }}
      </div>
    </StateBlock>
  </el-dialog>
</template>

<style scoped>
.ai-document-content__text {
  max-height: min(55vh, 560px);
  overflow: auto;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  line-height: 1.7;
  color: var(--app-color-text);
}
</style>
