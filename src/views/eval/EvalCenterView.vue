<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Cpu, Database, FlaskConical, Medal, Play, Plus, Search, Trophy, X } from 'lucide-vue-next'
import { getLeaderboard, getQueueStatus, listAlgorithms, listBenchmarks, listEvals, type LeaderboardRow } from '@/api'
import type { Algorithm, EvalRun, TaskType } from '@/types'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { TASKS } from '@/utils/meta'
import { fmtMetric, timeAgo } from '@/utils/format'
import { algoFullLabel } from '@/utils/display'
import StateView from '@/components/ui/StateView.vue'
import TaskBadge from '@/components/ui/TaskBadge.vue'
import TaskIcon from '@/components/ui/TaskIcon.vue'
import EvalTable from '@/components/benchmark/EvalTable.vue'
import QuickEvalModal from '@/components/eval/QuickEvalModal.vue'

type ViewMode = 'benchmarks' | 'tasks'
type BenchSort = 'latest' | 'entries'
type StatusTab = '' | 'mine' | 'running' | 'queued' | 'failed' | 'succeeded'
const VALID_TABS = new Set<string>(['mine', 'running', 'queued', 'failed', 'succeeded'])

const route = useRoute()
const router = useRouter()
const { can } = useSession()

// 当前视图模式：基准与榜单（默认） | 评测记录
const view = computed<ViewMode>(() => {
  if (route.query.view === 'tasks') return 'tasks'
  if (route.query.view === 'benchmarks') return 'benchmarks'
  if (typeof route.query.tab === 'string' && VALID_TABS.has(route.query.tab)) return 'tasks'
  if (route.query.bench || route.query.algo) return 'tasks'
  return 'benchmarks'
})

// 基准筛选状态（URL 同步）
const benchQ = computed(() => {
  const rawTask = typeof route.query.task === 'string' ? route.query.task : ''
  const task: TaskType | '' = Object.prototype.hasOwnProperty.call(TASKS, rawTask) ? (rawTask as TaskType) : ''
  const sort: BenchSort = route.query.sort === 'entries' ? 'entries' : 'latest'
  return {
    q: typeof route.query.q === 'string' ? route.query.q : '',
    task,
    sort,
  }
})

// 评测记录筛选状态（URL 同步）
const taskTab = computed<StatusTab>(() => {
  const raw = route.query.tab
  return typeof raw === 'string' && VALID_TABS.has(raw) ? (raw as StatusTab) : ''
})
const taskBench = computed(() => (typeof route.query.bench === 'string' ? route.query.bench : ''))
const taskAlgo = computed(() => (typeof route.query.algo === 'string' ? route.query.algo : ''))
const taskKw = computed(() => (typeof route.query.rq === 'string' ? route.query.rq : ''))

function patchQuery(patch: Record<string, string | undefined>) {
  const next: Record<string, string> = {}
  for (const [k, v] of Object.entries(route.query)) {
    if (typeof v === 'string' && v) next[k] = v
  }
  for (const [k, v] of Object.entries(patch)) {
    if (v) next[k] = v
    else delete next[k]
  }
  router.replace({ query: next })
}

function switchView(nextView: ViewMode) {
  patchQuery({ view: nextView === 'benchmarks' ? undefined : 'tasks' })
}

function jumpToBenchTasks(benchId: string) {
  patchQuery({ view: 'tasks', bench: benchId, tab: undefined })
}

function jumpToStatus(st: StatusTab) {
  patchQuery({ view: 'tasks', tab: st || undefined })
}

// 搜索框防抖
const benchSearch = ref(benchQ.value.q)
let benchTimer: ReturnType<typeof setTimeout> | undefined
watch(benchSearch, (v) => {
  clearTimeout(benchTimer)
  benchTimer = setTimeout(() => patchQuery({ q: v.trim() || undefined }), 220)
})
watch(
  () => benchQ.value.q,
  (v) => {
    if (benchSearch.value.trim() !== v) benchSearch.value = v
  },
)

const taskSearch = ref(taskKw.value)
let taskTimer: ReturnType<typeof setTimeout> | undefined
watch(taskSearch, (v) => {
  clearTimeout(taskTimer)
  taskTimer = setTimeout(() => patchQuery({ rq: v.trim() || undefined }), 220)
})
watch(taskKw, (v) => {
  if (taskSearch.value.trim() !== v) taskSearch.value = v
})
onBeforeUnmount(() => {
  clearTimeout(benchTimer)
  clearTimeout(taskTimer)
})

// 数据加载：统一拉取基准榜单、全部评测记录、算法与队列状态
const CARD_TOP_N = 5
const {
  data: benchCards,
  loading: benchLoading,
  error: benchError,
  reload: reloadBenches,
} = useAsync(async () => {
  const bs = await listBenchmarks()
  const tops = await Promise.all(bs.map((b) => getLeaderboard(b.id)))
  return bs.map((b, i) => ({
    b,
    primary: b.metrics.find((m) => m.primary) ?? b.metrics[0],
    top: tops[i].slice(0, CARD_TOP_N) as LeaderboardRow[],
    n: tops[i].length,
  }))
})

const {
  data: allRuns,
  loading: runsLoading,
  error: runsError,
  reload: reloadRuns,
} = useAsync(() => listEvals())

const { data: q, reload: reloadQueue } = useAsync(() => getQueueStatus())
const { data: algos } = useAsync(() => listAlgorithms({ pageSize: 999 }))

// 只要有运行中或排队中的任务，每 800ms 静默刷新进度与榜单，演示效果丝滑可见
const activeCount = computed(() => (allRuns.value ?? []).filter((r) => r.status === 'running' || r.status === 'queued').length)
const runningCount = computed(() => (allRuns.value ?? []).filter((r) => r.status === 'running').length)
const queuedCount = computed(() => (allRuns.value ?? []).filter((r) => r.status === 'queued').length)

let pollTimer: ReturnType<typeof setInterval> | undefined
let wasActive = false
watch(
  activeCount,
  (n) => {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = undefined
    }
    if (n > 0) {
      wasActive = true
      pollTimer = setInterval(async () => {
        const [latestRuns, latestQ] = await Promise.all([listEvals(), getQueueStatus()])
        allRuns.value = latestRuns
        q.value = latestQ
      }, 700)
    } else if (wasActive) {
      wasActive = false
      void reloadBenches()
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => pollTimer && clearInterval(pollTimer))

// 每个基准的任务计数与运行中数量（合二为一的核心关联）
const runStatsByBench = computed(() => {
  const map = new Map<string, { total: number; active: number }>()
  for (const r of allRuns.value ?? []) {
    const item = map.get(r.benchmarkId) ?? { total: 0, active: 0 }
    item.total++
    if (r.status === 'running' || r.status === 'queued') item.active++
    map.set(r.benchmarkId, item)
  }
  return map
})

// 基准卡片筛选与瀑布流列分配
const groups = computed(() => {
  const g: Record<string, TaskType[]> = {}
  for (const [k, v] of Object.entries(TASKS)) (g[v.group] ??= []).push(k as TaskType)
  return g
})

const filteredBenches = computed(() => {
  const list = benchCards.value ?? []
  const kw = benchQ.value.q.trim().toLowerCase()
  const res = list.filter(({ b }) => {
    if (benchQ.value.task && b.task !== benchQ.value.task) return false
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
    if (benchQ.value.sort === 'entries' && b.n !== a.n) return b.n - a.n
    return b.b.createdAt.localeCompare(a.b.createdAt)
  })
})

const colCount = ref(1)
const mqs = typeof window !== 'undefined' ? [window.matchMedia('(min-width: 640px)'), window.matchMedia('(min-width: 1280px)')] : []
const updateCols = () => (colCount.value = 1 + mqs.filter((m) => m.matches).length)
updateCols()
mqs.forEach((m) => m.addEventListener('change', updateCols))
onBeforeUnmount(() => mqs.forEach((m) => m.removeEventListener('change', updateCols)))

const columns = computed(() => {
  const cols = Array.from({ length: colCount.value }, () => ({ h: 0, items: [] as typeof filteredBenches.value }))
  for (const it of filteredBenches.value) {
    const target = cols.reduce((a, c) => (c.h < a.h ? c : a), cols[0])
    target.items.push(it)
    target.h += 4 + Math.max(1, it.top.length)
  }
  return cols.map((c) => c.items)
})

const activeBenchFilters = computed(() => {
  const list: { key: string; label: string; clear: () => void }[] = []
  const tk = benchQ.value.task
  if (tk) list.push({ key: 'task', label: `任务：${TASKS[tk].label}`, clear: () => patchQuery({ task: undefined }) })
  return list
})

function clearBenchFilters() {
  clearTimeout(benchTimer)
  benchSearch.value = ''
  patchQuery({ q: undefined, task: undefined, sort: undefined })
}

// 评测记录筛选
const { user } = useSession()
const statusTabs = [
  { k: '' as StatusTab, label: '全部' },
  { k: 'mine' as StatusTab, label: '我提交的' },
  { k: 'running' as StatusTab, label: '运行中' },
  { k: 'queued' as StatusTab, label: '排队中' },
  { k: 'succeeded' as StatusTab, label: '成功' },
  { k: 'failed' as StatusTab, label: '失败' },
]

const algoMap = computed(() => new Map((algos.value?.items ?? []).map((a) => [a.id, a])))
const benchMap = computed(() => new Map((benchCards.value ?? []).map((x) => [x.b.id, x.b])))

const filteredRuns = computed(() => {
  const list = allRuns.value ?? []
  const kw = taskKw.value.trim().toLowerCase()
  return list.filter((r) => {
    if (taskTab.value === 'mine' && r.submittedBy !== user.value.username) return false
    if (taskTab.value && taskTab.value !== 'mine' && r.status !== taskTab.value) return false
    if (taskBench.value && r.benchmarkId !== taskBench.value) return false
    if (taskAlgo.value && r.algorithmId !== taskAlgo.value) return false
    if (!kw) return true
    const a = algoMap.value.get(r.algorithmId)
    const b = benchMap.value.get(r.benchmarkId)
    const algoLabel = algoFullLabel(a ?? r.algorithmId)
    return (
      r.id.toLowerCase().includes(kw) ||
      r.algorithmId.toLowerCase().includes(kw) ||
      algoLabel.toLowerCase().includes(kw) ||
      r.benchmarkId.toLowerCase().includes(kw) ||
      (b?.displayName ?? '').toLowerCase().includes(kw) ||
      (b?.name ?? '').toLowerCase().includes(kw)
    )
  })
})

const hasTaskFilters = computed(() => Boolean(taskBench.value || taskAlgo.value || taskKw.value.trim() || taskTab.value))
function clearTaskFilters() {
  clearTimeout(taskTimer)
  taskSearch.value = ''
  patchQuery({ bench: undefined, algo: undefined, rq: undefined, tab: undefined })
}

function algoOptionLabel(a: Algorithm): string {
  const label = algoFullLabel(a)
  return label === a.id ? a.id : `${label}（${a.id}）`
}

function fmtScore(v: number | undefined, unit?: string): string {
  const s = fmtMetric(v, unit)
  if (s === '—' || !unit) return s
  return unit === '%' ? `${s}%` : `${s} ${unit}`
}

// 快捷发起评测弹窗
const quickOpen = ref(false)
const quickBenchId = ref<string | undefined>(undefined)

function openQuickEval(benchId?: string) {
  quickBenchId.value = benchId
  quickOpen.value = true
}

function onEvalSubmitted(_run: EvalRun) {
  void reloadRuns()
  void reloadQueue()
  // 自动切到「评测记录」实时查看进度条推进
  switchView('tasks')
}
</script>

<template>
  <div class="container-page pt-6">
    <!-- 顶部统一头部：评测基准 + 评测任务合二为一 -->
    <div class="flex flex-col gap-4 border-b border-gray-100 pb-5 sm:flex-row sm:items-end sm:justify-between dark:border-gray-800">
      <div>
        <div class="flex items-center gap-2">
          <h1 class="text-2xl font-semibold tracking-tight text-gray-900 dark:text-white">评测中心</h1>
          <span class="rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-700 dark:bg-brand-950/60 dark:text-brand-300">
            基准 · 榜单 · 任务
          </span>
        </div>
        <p class="mt-1 text-sm text-gray-500 dark:text-gray-400">
          统一管理评测基准与排行榜、快速发起算法演示评测并实时追踪任务进度。
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <RouterLink v-if="can.createBenchmark" to="/benchmarks/new" class="btn-default">
          <Plus class="size-4" />新建基准
        </RouterLink>
        <button v-if="can.runEval" type="button" class="btn-primary" @click="openQuickEval()">
          <FlaskConical class="size-4" />发起评测
        </button>
      </div>
    </div>

    <!-- 紧凑状态概览条 + 视图切换 -->
    <div class="mt-4 flex flex-wrap items-center gap-3">
      <!-- 分段切换：基准与榜单 / 评测记录 -->
      <div class="inline-flex rounded-xl border border-gray-200 bg-gray-50/80 p-1 dark:border-gray-800 dark:bg-gray-900/70">
        <button
          type="button"
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition"
          :class="
            view === 'benchmarks'
              ? 'bg-white text-gray-900 shadow-xs dark:bg-gray-800 dark:text-white'
              : 'text-gray-600 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white'
          "
          @click="switchView('benchmarks')"
        >
          <Trophy class="size-4" :class="view === 'benchmarks' ? 'text-amber-500' : 'text-gray-400'" />
          基准与榜单
          <span class="mono rounded-md bg-gray-100 px-1.5 py-0.2 text-[11px] text-gray-600 dark:bg-gray-700 dark:text-gray-300">
            {{ benchCards?.length ?? '…' }}
          </span>
        </button>
        <button
          type="button"
          class="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm font-medium transition"
          :class="
            view === 'tasks'
              ? 'bg-white text-gray-900 shadow-xs dark:bg-gray-800 dark:text-white'
              : 'text-gray-600 hover:text-gray-900 dark:text-gray-400 dark:hover:text-white'
          "
          @click="switchView('tasks')"
        >
          <FlaskConical class="size-4" :class="view === 'tasks' ? 'text-brand-600 dark:text-brand-400' : 'text-gray-400'" />
          评测记录
          <span class="mono rounded-md bg-gray-100 px-1.5 py-0.2 text-[11px] text-gray-600 dark:bg-gray-700 dark:text-gray-300">
            {{ allRuns?.length ?? '…' }}
          </span>
          <span v-if="activeCount > 0" class="relative ml-0.5 flex size-2">
            <span class="absolute inline-flex size-full animate-ping rounded-full bg-sky-400 opacity-75" />
            <span class="relative inline-flex size-2 rounded-full bg-sky-500" />
          </span>
        </button>
      </div>

      <!-- 实时队列紧凑指标 -->
      <div class="ml-auto flex flex-wrap items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
        <span v-if="q" class="hidden items-center gap-1.5 sm:inline-flex">
          <Cpu class="size-3.5 text-gray-400" />
          <span>{{ q.gpuName }}</span>
        </span>
        <button
          type="button"
          class="chip cursor-pointer transition hover:border-sky-300"
          :class="runningCount > 0 ? 'border-sky-200 bg-sky-50/70 text-sky-700 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-300' : ''"
          @click="jumpToStatus('running')"
        >
          运行中 <span class="mono font-medium">{{ runningCount }}</span>
        </button>
        <button
          type="button"
          class="chip cursor-pointer transition hover:border-amber-300"
          :class="queuedCount > 0 ? 'border-amber-200 bg-amber-50/70 text-amber-700 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-300' : ''"
          @click="jumpToStatus('queued')"
        >
          排队中 <span class="mono font-medium">{{ queuedCount }}</span>
        </button>
      </div>
    </div>

    <!-- ==================== 视图一：基准与榜单 ==================== -->
    <div v-if="view === 'benchmarks'" class="mt-6 flex flex-col gap-6 lg:flex-row lg:gap-8">
      <!-- 左侧任务分类筛选 -->
      <aside class="shrink-0 lg:w-68">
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
                :class="
                  benchQ.task === tk
                    ? 'border-gray-900 bg-gray-900 text-white dark:border-white dark:bg-white dark:text-gray-900'
                    : 'border-gray-200 text-gray-700 hover:border-gray-300 hover:bg-gray-50 dark:border-gray-800 dark:text-gray-300 dark:hover:bg-gray-900'
                "
                @click="patchQuery({ task: benchQ.task === tk ? undefined : tk })"
              >
                <TaskIcon :task="tk" class="size-3.5" :class="benchQ.task === tk ? '' : TASKS[tk].color" />{{ TASKS[tk].label }}
              </button>
            </div>
          </div>
        </div>
      </aside>

      <!-- 右侧基准卡片瀑布流 -->
      <section class="min-w-0 flex-1">
        <div class="mb-4 flex flex-wrap items-center gap-3">
          <div class="relative w-full sm:w-72">
            <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-gray-400" />
            <input v-model="benchSearch" class="input pl-8" placeholder="搜索评测基准、数据集 ID…" aria-label="筛选评测基准" />
          </div>
          <select
            class="input ml-auto w-auto"
            :value="benchQ.sort"
            aria-label="排序"
            @change="patchQuery({ sort: ($event.target as HTMLSelectElement).value === 'entries' ? 'entries' : undefined })"
          >
            <option value="latest">排序：最新创建</option>
            <option value="entries">排序：上榜最多</option>
          </select>
        </div>

        <div v-if="activeBenchFilters.length" class="mb-4 flex flex-wrap items-center gap-1.5">
          <button v-for="f in activeBenchFilters" :key="f.key" type="button" class="chip cursor-pointer hover:border-gray-400" @click="f.clear()">
            {{ f.label }}<X class="size-3" />
          </button>
          <button type="button" class="cursor-pointer text-xs text-gray-500 underline-offset-2 hover:underline" @click="clearBenchFilters">清除全部</button>
        </div>

        <StateView :loading="benchLoading && !benchCards" :error="benchError" :empty="benchCards && !filteredBenches.length" empty-text="没有符合条件的评测基准">
          <div class="flex items-start gap-3" :class="{ 'opacity-60': benchLoading }">
            <div v-for="(col, ci) in columns" :key="ci" class="flex min-w-0 flex-1 flex-col gap-3">
              <article
                v-for="{ b, primary, top, n } in col"
                :key="b.id"
                class="group relative flex min-w-0 flex-col rounded-xl border border-gray-100 bg-gradient-to-r from-gray-50 to-white p-4 transition hover:border-gray-200 hover:shadow-sm dark:border-gray-800 dark:from-gray-900 dark:to-gray-950 dark:hover:border-gray-700"
              >
                <div class="flex items-start justify-between gap-2">
                  <h2 class="line-clamp-2 min-w-0 font-medium text-gray-800 group-hover:text-brand-600 dark:text-gray-100 dark:group-hover:text-brand-500">
                    <RouterLink :to="`/benchmarks/${b.id}`" class="after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none">
                      {{ b.displayName }}
                    </RouterLink>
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

                <!-- 排行榜 Top 预览 -->
                <div class="mt-3 border-t border-gray-100 pt-3 dark:border-gray-800">
                  <div v-if="primary" class="mb-2 flex items-center justify-between gap-2 text-xs text-gray-400 dark:text-gray-500">
                    <span class="truncate">{{ primary.label }}</span>
                    <span class="shrink-0">{{ primary.higherIsBetter ? '越高越好' : '越低越好' }}</span>
                  </div>
                  <p v-if="!top.length" class="py-1 text-sm text-gray-400 dark:text-gray-500">
                    {{ can.seeOthersOnBoard ? '暂无上榜结果' : '你的算法暂未上榜' }}
                  </p>
                  <ol v-else class="space-y-1.5">
                    <li v-for="r in top" :key="r.run.id" class="flex items-center gap-2 text-sm">
                      <Medal v-if="r.rank <= 3" class="size-4 shrink-0" :class="['text-amber-500', 'text-gray-400', 'text-orange-700'][r.rank - 1]" />
                      <span v-else class="mono w-4 shrink-0 text-center text-xs text-gray-400">{{ r.rank }}</span>
                      <span class="min-w-0 flex-1 truncate text-gray-700 dark:text-gray-200" :title="`${r.algorithm.id} ${r.run.algoVersion}`">
                        {{ r.algorithm.name }}<span class="mono ml-1.5 text-xs text-gray-400 dark:text-gray-500">{{ r.run.algoVersion }}</span>
                      </span>
                      <span class="mono shrink-0 whitespace-nowrap font-medium text-gray-900 dark:text-white">
                        {{ primary ? fmtScore(r.run.metrics[primary.key], primary.unit) : '—' }}
                      </span>
                    </li>
                  </ol>
                </div>

                <!-- 卡片底部：上榜数 + 任务记录入口 + 一键发起评测 -->
                <div class="relative z-10 mt-3 flex items-center justify-between gap-2 border-t border-gray-100 pt-2.5 text-xs text-gray-400 dark:border-gray-800 dark:text-gray-500">
                  <div class="flex min-w-0 items-center gap-2 truncate">
                    <span>{{ can.seeOthersOnBoard ? `${n} 上榜` : `你有 ${n} 上榜` }}</span>
                    <span aria-hidden="true">·</span>
                    <button
                      type="button"
                      class="cursor-pointer hover:text-brand-600 hover:underline dark:hover:text-brand-400"
                      @click.stop="jumpToBenchTasks(b.id)"
                    >
                      {{ runStatsByBench.get(b.id)?.total ?? 0 }} 次评测
                    </button>
                    <span
                      v-if="(runStatsByBench.get(b.id)?.active ?? 0) > 0"
                      class="rounded bg-sky-100 px-1.5 py-0.2 text-[10px] font-medium text-sky-700 dark:bg-sky-900/50 dark:text-sky-300"
                    >
                      进行中
                    </span>
                  </div>
                  <div class="flex shrink-0 items-center gap-2">
                    <span class="hidden sm:inline">{{ timeAgo(b.createdAt) }}</span>
                    <button
                      v-if="can.runEval"
                      type="button"
                      class="inline-flex cursor-pointer items-center gap-1 rounded-md border border-gray-200 bg-white px-2 py-1 text-[11px] font-medium text-gray-700 transition hover:border-brand-300 hover:text-brand-600 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-200 dark:hover:border-brand-600 dark:hover:text-brand-400"
                      @click.stop="openQuickEval(b.id)"
                    >
                      <Play class="size-3" />评测
                    </button>
                  </div>
                </div>
              </article>
            </div>
          </div>
        </StateView>
      </section>
    </div>

    <!-- ==================== 视图二：评测记录（任务队列） ==================== -->
    <div v-else class="mt-5">
      <div class="mb-3 flex gap-1 no-scrollbar overflow-x-auto overflow-y-hidden border-b border-gray-100 dark:border-gray-800">
        <button
          v-for="t in statusTabs"
          :key="t.k"
          type="button"
          class="tab"
          :class="{ 'tab-active': taskTab === t.k }"
          @click="patchQuery({ tab: t.k || undefined })"
        >
          {{ t.label }}
        </button>
      </div>

      <div class="mb-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
        <select
          class="input min-w-0 w-full sm:w-48 md:w-56"
          :value="taskBench"
          aria-label="按评测基准筛选"
          @change="patchQuery({ bench: ($event.target as HTMLSelectElement).value || undefined })"
        >
          <option value="">全部评测基准</option>
          <option v-for="x in benchCards ?? []" :key="x.b.id" :value="x.b.id">{{ x.b.displayName }}</option>
        </select>
        <select
          class="input min-w-0 w-full sm:w-56 md:w-64"
          :value="taskAlgo"
          aria-label="按算法筛选"
          @change="patchQuery({ algo: ($event.target as HTMLSelectElement).value || undefined })"
        >
          <option value="">全部算法</option>
          <option v-for="a in algos?.items ?? []" :key="a.id" :value="a.id">{{ algoOptionLabel(a) }}</option>
        </select>
        <div class="relative min-w-0 w-full sm:min-w-[200px] sm:flex-1">
          <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-gray-400" />
          <input
            v-model="taskSearch"
            class="input pl-8"
            placeholder="搜索任务 ID、算法或评测基准…"
            aria-label="搜索评测记录"
          />
        </div>
        <button v-if="hasTaskFilters" type="button" class="btn-ghost shrink-0 self-start sm:self-auto" @click="clearTaskFilters">
          <X class="size-4" />清除筛选
        </button>
      </div>

      <StateView
        :loading="runsLoading && !allRuns"
        :error="runsError"
        :empty="Boolean(allRuns) && !filteredRuns.length"
        :empty-text="hasTaskFilters ? '没有符合条件的评测记录' : '暂无评测记录，点击右上角「发起评测」开始演示'"
      >
        <template v-if="hasTaskFilters" #empty>
          <button type="button" class="btn-default mt-1" @click="clearTaskFilters">
            <X class="size-4" />清除筛选
          </button>
        </template>
        <div :class="{ 'opacity-60 transition-opacity': runsLoading && !allRuns }">
          <EvalTable :runs="filteredRuns" />
        </div>
      </StateView>
    </div>

    <!-- 快捷发起评测弹窗 -->
    <QuickEvalModal v-model:open="quickOpen" :initial-bench-id="quickBenchId" @submitted="onEvalSubmitted" />
  </div>
</template>
