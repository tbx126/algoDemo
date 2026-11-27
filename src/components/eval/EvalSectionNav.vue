<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

export interface EvalSectionItem {
  id: string
  label: string
}

const props = defineProps<{
  items: EvalSectionItem[]
}>()

const activeId = ref('')
/** 点击跳转后短暂锁定高亮，避免平滑滚动过程中被中间分区覆盖 */
let pinnedId = ''
let pinnedAt = 0
let scrollTimer: ReturnType<typeof setTimeout> | undefined

function updateActive() {
  if (!props.items.length) {
    activeId.value = ''
    return
  }
  const now = Date.now()
  if (pinnedId && now - pinnedAt < 900 && props.items.some((it) => it.id === pinnedId)) {
    activeId.value = pinnedId
    return
  }
  const line = 140
  let cur = props.items[0].id
  let bestTop = -Infinity
  for (const it of props.items) {
    const el = document.getElementById(it.id)
    if (!el) continue
    const top = el.getBoundingClientRect().top
    if (top <= line && top > bestTop) {
      bestTop = top
      cur = it.id
    }
  }
  const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4
  if (atBottom && pinnedId && props.items.some((it) => it.id === pinnedId)) {
    const el = document.getElementById(pinnedId)
    const top = el?.getBoundingClientRect().top ?? Infinity
    if (top >= 0 && top < window.innerHeight) cur = pinnedId
  } else if (!atBottom && now - pinnedAt >= 900) {
    pinnedId = ''
  }
  activeId.value = cur
}

function onScroll() {
  if (scrollTimer) return
  scrollTimer = setTimeout(() => {
    scrollTimer = undefined
    updateActive()
  }, 60)
}

function jump(id: string) {
  const el = document.getElementById(id)
  if (!el) return
  pinnedId = id
  pinnedAt = Date.now()
  activeId.value = id
  el.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

onMounted(() => {
  window.addEventListener('scroll', onScroll, { passive: true })
  nextTick(updateActive)
})

onBeforeUnmount(() => {
  window.removeEventListener('scroll', onScroll)
  if (scrollTimer) clearTimeout(scrollTimer)
})

watch(
  () => props.items.map((it) => it.id).join(','),
  () => {
    nextTick(updateActive)
  },
)
</script>

<template>
  <nav
    v-if="items.length"
    aria-label="页面分区导航"
    class="sticky top-14 z-30 mt-5 border-y border-gray-100 bg-white/95 backdrop-blur dark:border-gray-800 dark:bg-gray-950/95"
  >
    <div class="container-page">
      <div class="no-scrollbar flex items-center gap-1 overflow-x-auto">
        <button
          v-for="item in items"
          :key="item.id"
          type="button"
          :aria-current="activeId === item.id ? 'location' : undefined"
          class="shrink-0 cursor-pointer border-b-2 px-3 py-2.5 text-sm whitespace-nowrap transition-colors focus-visible:rounded-md focus-visible:ring-2 focus-visible:ring-brand-500/40 focus-visible:outline-none focus-visible:ring-inset"
          :class="
            activeId === item.id
              ? 'border-gray-900 font-medium text-gray-900 dark:border-white dark:text-white'
              : 'border-transparent text-gray-500 hover:text-gray-800 dark:text-gray-400 dark:hover:text-gray-100'
          "
          @click="jump(item.id)"
        >
          {{ item.label }}
        </button>
      </div>
    </div>
  </nav>
</template>
