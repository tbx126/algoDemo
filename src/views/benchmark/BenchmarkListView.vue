<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Database, Medal, Plus, Search, X } from 'lucide-vue-next'
import { getLeaderboard, listBenchmarks, type LeaderboardRow } from '@/api'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { TASKS } from '@/utils/meta'
import { fmtMetric, timeAgo } from '@/utils/format'
import type { TaskType } from '@/types'
import StateView from '@/components/ui/StateView.vue'
import TaskBadge from '@/components/ui/TaskBadge.vue'
import TaskIcon from '@/components/ui/TaskIcon.vue'

type BenchSort = 'latest' | 'entries'

const route = useRoute()
const router = useRouter()
const { can } = useSession()

const q = computed(() => {
  const rawTask = typeof route.query.task === 'string' ? route.query.task : ''
  const task: TaskType | '' = Object.prototype.hasOwnProperty.call(TASKS, rawTask) ? (rawTask as TaskType) : ''
  const sort: BenchSort = route.query.sort === 'entries' ? 'entries' : 'latest'
  return {
    q: typeof route.query.q === 'string' ? route.query.q : '',
    task,
    sort,
  }
})

function setQ(patch: Partial<{ q: string; task: TaskType | ''; sort: BenchSort }>) {
  const next: Record<string, string> = {}
  const merged = { ...q.value, ...patch }
  const kw = merged.q.trim()
  if (kw) next.q = kw
  if (merged.task) next.task = merged.task
  if (merged.sort !== 'latest') next.sort = merged.sort
  router.replace({ query: next })
}

const search = ref(q.value.q)
let t: ReturnType<typeof setTimeout> | undefined
watch(search, (v) => {
  clearTimeout(t)
  t = setTimeout(() => setQ({ q: v }), 250)
})
watch(
  () => q.value.q,
  (v) => {
    if (search.value.trim() !== v) search.value = v
  },
)
onBeforeUnmount(() => clearTimeout(t))

function clearAll() {
  clearTimeout(t)
  search.value = ''
  router.replace({ query: {} })
}

const { data, loading, error } = useAsync(async () => {
  const bs = await listBenchmarks()
  const tops = await Promise.all(bs.map((b) => getLeaderboard(b.id)))
  return bs.map((b, i) => ({
    b,
    primary: b.metrics.find((m) => m.primary) ?? b.metrics[0],
    top: tops[i].slice(0, CARD_TOP_N) as LeaderboardRow[],
    n: tops[i].length,
  }))
})

const groups = computed(() => {
  const g: Record<string, TaskType[]> = {}
  for (const [k, v] of Object.entries(TASKS)) (g[v.group] ??= []).push(k as TaskType)
  return g
})

const filteredItems = computed(() => {
  const list = data.value ?? []
  const kw = q.value.q.trim().toLowerCase()
  const res = list.filter(({ b }) => {
    if (q.value.task && b.task !== q.value.task) return false
    if (
      kw &&
      !(
        b.name.toLowerCase().includes(kw) ||
        b.displayName.toLowerCase().includes(kw) ||
        b.datasetId.toLowerCase().includes(kw)
      )
    ) {
      return false
    }
    return true
  })
  return [...res].sort((a, b) => {
    if (q.value.sort === 'entries' && b.n !== a.n) return b.n - a.n
    return b.b.createdAt.localeCompare(a.b.createdAt)
  })
})

/** 卡片里最多显示的排行榜条数：卡片高度随上榜数量变化（瀑布流） */
const CARD_TOP_N = 5
/** 列数随宽度变化：<640px 1 列，640–1279px 2 列，≥1280px 3 列 */
const colCount = ref(1)
const mqs = typeof window !== 'undefined' ? [window.matchMedia('(min-width: 640px)'), window.matchMedia('(min-width: 1280px)')] : []
const updateCols = () => (colCount.value = 1 + mqs.filter((m) => m.matches).length)
updateCols()
mqs.forEach((m) => m.addEventListener('change', updateCols))
onBeforeUnmount(() => mqs.forEach((m) => m.removeEventListener('change', updateCols)))
/** 依次放入估计高度最小的列（基础高度 + 每条上榜一行），保持从左到右的阅读顺序 */
const columns = computed(() => {
  const cols = Array.from({ length: colCount.value }, () => ({ h: 0, items: [] as typeof filteredItems.value }))
  for (const it of filteredItems.value) {
    const target = cols.reduce((a, c) => (c.h < a.h ? c : a), cols[0])
    target.items.push(it)
    target.h += 4 + Math.max(1, it.top.length)
  }
  return cols.map((c) => c.items)
})

const activeFilters = computed(() => {
  const list: { key: string; label: string; clear: () => void }[] = []
  const tk = q.value.task
  if (tk) {
    list.push({ key: 'task', label: `任务：${TASKS[tk].label}`, clear: () => setQ({ task: '' }) })
  }
  return list
})

function fmtScore(v: number | undefined, unit?: string): string {
  const s = fmtMetric(v, unit)
  if (s === '—' || !unit) return s
  return unit === '%' ? `${s}%` : `${s} ${unit}`
}
</script>

<template>
  <div class="container-page flex flex-col gap-6 pt-6 lg:flex-row lg:gap-8">
    <!-- 筛选侧栏 -->
    <aside class="shrink-0 lg:w-72">
      <div class="lg:sticky lg:top-20">
        <h3 class="mb-2 text-sm font-medium text-gray-500">任务分类</h3>
        <div v-for="(tasks, g) in groups" :key="g" class="mb-3">
          <p class="mb-1.5 text-xs text-gray-400">{{ g }}</p>
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="tk in tasks"
              :key="tk"
              type="button"
              class="inline-flex cursor-pointer items-center gap-1 rounded-lg border px-2 py-1 text-xs transition"
              :class="q.task === tk ? 'border-gray-900 bg-gray-900 text-white dark:border-white dark:bg-white dark:text-gray-900' : 'border-gray-200 text-gray-700 hover:border-gray-300 hover:bg-gray-50 dark:border-gray-800 dark:text-gray-300 dark:hover:bg-gray-900'"
              @click="setQ({ task: q.task === tk ? '' : tk })"
            >
              <TaskIcon :task="tk" class="size-3.5" :class="q.task === tk ? '' : TASKS[tk].color" />{{ TASKS[tk].label }}
            </button>
          </div>
        </div>
      </div>
    </aside>

    <!-- 列表 -->
    <section class="min-w-0 flex-1">
      <div class="mb-4 flex flex-wrap items-center gap-3">
        <h1
          class="text-xl font-semibold text-gray-900 dark:text-white"
          title="评测基准 = 数据集版本的测试集 + 评测器版本 + 指标配置。排行榜挂在评测基准上，规则变化即新建基准，旧榜单不受影响。"
        >
          评测基准
        </h1>
        <span class="text-gray-400">{{ data ? filteredItems.length : '…' }}</span>
        <div class="relative ml-0 w-full sm:ml-4 sm:w-64">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-gray-400" />
          <input v-model="search" class="input pl-8" placeholder="按名称、显示名、数据集 ID 筛选" aria-label="筛选评测基准" />
        </div>
        <div class="ml-auto flex flex-wrap items-center gap-2">
          <select
            class="input w-auto"
            :value="q.sort"
            aria-label="排序"
            @change="setQ({ sort: ($event.target as HTMLSelectElement).value as BenchSort })"
          >
            <option value="latest">排序：最新创建</option>
            <option value="entries">排序：上榜最多</option>
          </select>
          <RouterLink v-if="can.createBenchmark" to="/benchmarks/new" class="btn-primary"><Plus class="size-4" />新建评测基准</RouterLink>
        </div>
      </div>
      <div v-if="activeFilters.length" class="mb-4 flex flex-wrap items-center gap-1.5">
        <button v-for="f in activeFilters" :key="f.key" type="button" class="chip cursor-pointer hover:border-gray-400" @click="f.clear()">{{ f.label }}<X class="size-3" /></button>
        <button type="button" class="cursor-pointer text-xs text-gray-500 underline-offset-2 hover:underline" @click="clearAll">清除全部</button>
      </div>

      <StateView :loading="loading && !data" :error="error" :empty="data && !filteredItems.length" empty-text="没有符合条件的评测基准">
        <!-- OCR：有真实数据集与评测器，但没有可运行的内置 OCR 算法，所以没有内置基准（H9：只做前端说明） -->
        <template v-if="q.task === 'ocr' && !q.q.trim()" #empty>
          <p class="max-w-md px-4 text-center text-xs leading-relaxed text-gray-500 dark:text-gray-400">
            平台已有真实 OCR 数据集 <code class="mono">Admin/sroie-ocr-dataset</code> 和真实 OCR 评测器（字符准确率 / 整行准确率 / CER），
            但暂无内置 OCR 算法，因此没有内置评测基准。可基于该数据集新建 OCR 基准，再评测自助上传的 OCR 算法。
          </p>
          <RouterLink
            v-if="can.createBenchmark"
            to="/benchmarks/new?dataset=Admin/sroie-ocr-dataset"
            class="btn-default mt-1 text-xs"
          ><Plus class="size-3.5" />基于该数据集新建 OCR 基准</RouterLink>
          <RouterLink v-else to="/datasets/Admin/sroie-ocr-dataset" class="btn-default mt-1 text-xs"><Database class="size-3.5" />查看 OCR 数据集</RouterLink>
        </template>
        <!-- 瀑布流：等宽列、高度随排行榜条数变化；按顺序放入当前最矮的列，阅读顺序仍是从左到右 -->
        <div class="flex items-start gap-3" :class="{ 'opacity-60': loading }">
          <div v-for="(col, ci) in columns" :key="ci" class="flex min-w-0 flex-1 flex-col gap-3">
            <!-- 整张卡片可点进基准详情：标题链接用 after: 伪元素铺满卡片；数据集链接用 relative z-10 浮在其上，单独跳转 -->
            <article
              v-for="{ b, primary, top, n } in col"
              :key="b.id"
              class="group relative flex min-w-0 flex-col rounded-xl border border-gray-100 bg-gradient-to-r from-gray-50 to-white p-4 transition hover:border-gray-200 hover:shadow-sm dark:border-gray-800 dark:from-gray-900 dark:to-gray-950 dark:hover:border-gray-700"
            >
              <div class="flex items-start justify-between gap-2">
                <h2 class="line-clamp-2 min-w-0 font-medium text-gray-800 group-hover:text-brand-600 dark:text-gray-100 dark:group-hover:text-brand-500">
                  <RouterLink :to="`/benchmarks/${b.id}`" class="after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none">{{ b.displayName }}</RouterLink>
                </h2>
                <TaskBadge :task="b.task" class="shrink-0" />
              </div>
              <RouterLink
                :to="`/datasets/${b.datasetId}`"
                class="relative z-10 mt-1 flex w-fit max-w-full min-w-0 items-center gap-1 text-xs text-gray-500 hover:text-brand-600 hover:underline dark:text-gray-400 dark:hover:text-brand-500"
                :title="`查看数据集 ${b.datasetId}`"
              >
                <Database class="size-3 shrink-0" />
                <span class="mono truncate">{{ b.datasetId.split('/')[1] ?? b.datasetId }}</span>
                <span class="shrink-0">· 测试集 {{ b.datasetVersion }}</span>
              </RouterLink>

              <div class="mt-3 border-t border-gray-100 pt-3 dark:border-gray-800">
                <div v-if="primary" class="mb-2 flex items-center justify-between gap-2 text-xs text-gray-400 dark:text-gray-500">
                  <span class="truncate">{{ primary.label }}</span>
                  <span class="shrink-0">{{ primary.higherIsBetter ? '越高越好' : '越低越好' }}</span>
                </div>
                <p v-if="!top.length" class="py-1 text-sm text-gray-400 dark:text-gray-500">{{ can.seeOthersOnBoard ? '暂无上榜结果' : '你的算法暂未上榜' }}</p>
                <ol v-else class="space-y-1.5">
                  <li v-for="r in top" :key="r.run.id" class="flex items-center gap-2 text-sm">
                    <Medal v-if="r.rank <= 3" class="size-4 shrink-0" :class="['text-amber-500', 'text-gray-400', 'text-orange-700'][r.rank - 1]" :aria-label="`第 ${r.rank} 名`" />
                    <span v-else class="mono w-4 shrink-0 text-center text-xs text-gray-400" :aria-label="`第 ${r.rank} 名`">{{ r.rank }}</span>
                    <span class="min-w-0 flex-1 truncate text-gray-700 dark:text-gray-200" :title="`${r.algorithm.id} ${r.run.algoVersion}`">
                      {{ r.algorithm.name }}<span class="mono ml-1.5 text-xs text-gray-400 dark:text-gray-500">{{ r.run.algoVersion }}</span>
                    </span>
                    <span class="mono shrink-0 whitespace-nowrap font-medium text-gray-900 dark:text-white">{{ primary ? fmtScore(r.run.metrics[primary.key], primary.unit) : '—' }}</span>
                  </li>
                </ol>
              </div>

              <div class="mt-3 flex justify-between gap-2 text-xs text-gray-400 dark:text-gray-500">
                <span class="truncate">
                  {{ can.seeOthersOnBoard ? `${n} 个上榜` : `你有 ${n} 个上榜` }}<template v-if="n > top.length"> · 查看全部</template>
                </span>
                <span class="shrink-0">{{ timeAgo(b.createdAt) }}创建</span>
              </div>
            </article>
          </div>
        </div>
      </StateView>
    </section>
  </div>
</template>
