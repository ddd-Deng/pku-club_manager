<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

/**
 * 横向滑动卡片行：支持触控 / 鼠标拖拽滑动，两侧圆形箭头按页滚动，
 * 箭头与两侧渐隐边缘随滚动位置自动显隐。用法：
 * <CardScroller><SomeCard class="固定宽度" v-for=... /></CardScroller>
 * 卡片宽度由使用方在自己的 CSS 里指定（width + flex: 0 0 auto + scroll-snap-align）。
 */
const trackRef = ref<HTMLElement>()
const canPrev = ref(false)
const canNext = ref(false)

let mutationObserver: MutationObserver | undefined

function updateArrows(): void {
  const el = trackRef.value
  if (!el) return
  canPrev.value = el.scrollLeft > 4
  canNext.value = el.scrollLeft + el.clientWidth < el.scrollWidth - 4
}

function scrollPage(direction: 1 | -1): void {
  const el = trackRef.value
  if (!el) return
  el.scrollBy({ left: direction * el.clientWidth * 0.85, behavior: 'smooth' })
}

onMounted(() => {
  const el = trackRef.value
  if (el) {
    // 卡片是异步渲染的，内容进来后要重新判断箭头显隐
    mutationObserver = new MutationObserver(updateArrows)
    mutationObserver.observe(el, { childList: true })
  }
  window.addEventListener('resize', updateArrows)
  updateArrows()
})

onBeforeUnmount(() => {
  mutationObserver?.disconnect()
  window.removeEventListener('resize', updateArrows)
})
</script>

<template>
  <div class="card-scroller" :class="{ 'is-can-prev': canPrev, 'is-can-next': canNext }">
    <button
      v-show="canPrev"
      type="button"
      class="card-scroller__arrow is-prev"
      aria-label="向左滑动"
      @click="scrollPage(-1)"
    >
      <el-icon><ArrowLeft /></el-icon>
    </button>

    <div ref="trackRef" class="card-scroller__track" @scroll.passive="updateArrows">
      <slot />
    </div>

    <button
      v-show="canNext"
      type="button"
      class="card-scroller__arrow is-next"
      aria-label="向右滑动"
      @click="scrollPage(1)"
    >
      <el-icon><ArrowRight /></el-icon>
    </button>
  </div>
</template>

<style scoped>
.card-scroller {
  position: relative;
}

.card-scroller__track {
  display: flex;
  gap: 16px;
  padding: 4px 2px 14px;
  overflow-x: auto;
  scroll-snap-type: x mandatory;
  scrollbar-width: none;
  -webkit-overflow-scrolling: touch;
}

.card-scroller__track::-webkit-scrollbar {
  display: none;
}

/* 两侧渐隐边缘：提示「还能继续滑」 */
.card-scroller::before,
.card-scroller::after {
  position: absolute;
  top: 0;
  bottom: 14px;
  z-index: 1;
  width: 32px;
  content: '';
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.2s;
}

.card-scroller::before {
  left: -2px;
  background: linear-gradient(90deg, var(--app-color-bg), transparent);
}

.card-scroller::after {
  right: -2px;
  background: linear-gradient(-90deg, var(--app-color-bg), transparent);
}

.card-scroller.is-can-prev::before,
.card-scroller.is-can-next::after {
  opacity: 1;
}

.card-scroller__arrow {
  position: absolute;
  top: 45%;
  z-index: 2;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  color: var(--app-color-text);
  background: var(--app-color-surface);
  border: 1px solid var(--app-color-border);
  border-radius: 50%;
  box-shadow: var(--app-shadow-card-hover);
  cursor: pointer;
  transform: translateY(-50%);
  transition:
    box-shadow 0.2s,
    transform 0.2s;
}

.card-scroller__arrow:hover {
  transform: translateY(-50%) scale(1.08);
}

.card-scroller__arrow.is-prev {
  left: -8px;
}

.card-scroller__arrow.is-next {
  right: -8px;
}
</style>
