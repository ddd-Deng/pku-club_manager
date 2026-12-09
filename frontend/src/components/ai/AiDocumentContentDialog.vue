<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'

import { getDocumentContent } from '@/api/ai'
import StateBlock from '@/components/StateBlock.vue'
import { useUserStore } from '@/stores/user'
import type { KbDocument } from '@/types/ai'
import { getToken } from '@/utils/storage'

const props = defineProps<{
  document: (Pick<KbDocument, 'id' | 'title'> & { chunkIndex?: number }) | undefined
}>()
const emit = defineEmits<{ close: [] }>()
const user = useUserStore()

const content = ref('')
const highlight = ref<{ start: number; end: number }>()
const mark = ref<HTMLElement>()
function locate() {
  mark.value?.scrollIntoView({ block: 'center' })
}
const loading = ref(false)
const errorMessage = ref('')
let latestRequest = 0

async function loadData(): Promise<void> {
  const request = ++latestRequest
  const document = props.document
  highlight.value = undefined
  content.value = ''
  errorMessage.value = ''
  const token = user.token
  const isCurrent = () => request === latestRequest && token === user.token && token === getToken()
  loading.value = false
  if (!document || !isCurrent()) return
  loading.value = true
  try {
    const result = await getDocumentContent(document.id, document.chunkIndex)
    if (isCurrent()) {
      content.value = result.content
      highlight.value = result.highlight
    }
  } catch (error) {
    if (isCurrent()) {
      errorMessage.value = error instanceof Error ? error.message : '正文加载失败'
    }
  } finally {
    if (isCurrent()) {
      loading.value = false
      await nextTick()
      if (isCurrent()) locate()
    }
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
    @opened="locate"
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
        <template v-if="highlight"
          >{{ content.slice(0, highlight.start)
          }}<mark ref="mark">{{ content.slice(highlight.start, highlight.end) }}</mark
          >{{ content.slice(highlight.end) }}</template
        ><template v-else>{{ content }}</template>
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
