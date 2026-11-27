<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Cpu, FlaskConical, Flame, Plus, Search, Snowflake, X } from 'lucide-vue-next'
import { getQueueStatus, listAlgorithms, listBenchmarks, listEvals } from '@/api'
import type { Algorithm } from '@/types'
import { algoFullLabel } from '@/utils/display'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import StateView from '@/components/ui/StateView.vue'
import EvalTable from '@/components/benchmark/EvalTable.vue'

type TabKey = '' | 'mine' | 'running' | 'queued' | 'failed' | 'succeeded'
const VALID_TABS = new Set<string>(['mine', 'running', 'queued', 'failed', 'succeeded'])

function parseTab(raw: unknown): TabKey {
  return typeof raw === 'string' && VALID_TABS.has(raw) ? (raw as TabKey) : ''
}
function parseStr(raw: unknown): string {
  return typeof raw === 'string' ? raw : ''
}

const route = useRoute()
const router = useRouter()
const { can } = useSession()

const tab = ref<TabKey>(parseTab(route.query.tab))
const bench = ref(parseStr(route.query.bench))
const algo = ref(parseStr(route.query.algo))
const keyword = ref(parseStr(route.query.q))

function buildQuery(): Record<string, string> {
  const query: Record<string, string> = {}
  if (tab.value) query.tab = tab.value
  if (bench.value) query.bench = bench.value
  if (algo.value) query.algo = algo.value
  const kw = keyword.value.trim()
  if (kw) query.q = kw
  return query
}

function sameQuery(a: Record<string, string>, b: typeof route.query): boolean {
  const keys = ['tab', 'bench', 'algo', 'q'] as const
  return keys.every((k) => (a[k] ?? '') === parseStr(b[k]))
}

let pendingReplace = 0
function syncQueryToUrl() {
  const next = buildQuery()
  if (sameQuery(next, route.query)) return
  pendingReplace++
  router.replace({ query: next }).finally(() => {
    pendingReplace--
  })
}

watch([tab, bench, algo, keyword], syncQueryToUrl)

watch(
  () => route.query,
  (rq) => {
    if (pendingReplace > 0) return
    const nextTab = parseTab(rq.tab)
    const nextBench = parseStr(rq.bench)
    const nextAlgo = parseStr(rq.algo)
    const nextQ = parseStr(rq.q)
    if (tab.value !== nextTab) tab.value = nextTab
    if (bench.value !== nextBench) bench.value = nextBench
    if (algo.value !== nextAlgo) algo.value = nextAlgo
    if (keyword.value.trim() !== nextQ) keyword.value = nextQ
  },
)

const { data: runs, loading, error } = useAsync(
  () =>
    listEvals({
      algorithmId: algo.value || undefined,
      benchmarkId: bench.value || undefined,
      status: tab.value && tab.value !== 'mine' ? tab.value : undefined,
      mine: tab.value === 'mine' ? true : undefined,
    }),
  [tab, bench, algo],
)
const { data: q } = useAsync(() => getQueueStatus())
const { data: benchmarks } = useAsync(() => listBenchmarks())
const { data: algos } = useAsync(() => listAlgorithms({ pageSize: 999 }))

const tabs = [
  { k: '', label: '全部' },
  { k: 'mine', label: '我提交的' },
  { k: 'running', label: '运行中' },
  { k: 'queued', label: '排队中' },
  { k: 'succeeded', label: '成功' },
  { k: 'failed', label: '失败' },
] as const

const memPct = computed(() => (q.value ? (q.value.gpuMemUsed / q.value.gpuMemTotal) * 100 : 0))
const algoMap = computed(() => new Map((algos.value?.items ?? []).map((a) => [a.id, a])))
const benchMap = computed(() => new Map((benchmarks.value ?? []).map((b) => [b.id, b])))
const hasFilters = computed(() => Boolean(bench.value || algo.value || keyword.value.trim()))

const filteredRuns = computed(() => {
  const list = runs.value ?? []
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter((r) => {
    const a = algoMap.value.get(r.algorithmId)
    const b = benchMap.value.get(r.benchmarkId)
    const algoLabel = algoFullLabel(a ?? r.algorithmId)
    const benchDisplayName = b?.displayName ?? ''
    const benchName = b?.name ?? ''
    return (
      r.id.toLowerCase().includes(kw) ||
      r.algorithmId.toLowerCase().includes(kw) ||
      algoLabel.toLowerCase().includes(kw) ||
      r.benchmarkId.toLowerCase().includes(kw) ||
      benchDisplayName.toLowerCase().includes(kw) ||
      benchName.toLowerCase().includes(kw)
    )
  })
})

function algoOptionLabel(a: Algorithm): string {
  const label = algoFullLabel(a)
  return label === a.id ? a.id : `${label}（${a.id}）`
}

function clearFilters() {
  bench.value = ''
  algo.value = ''
  keyword.value = ''
}
</script>

<template>
  <div class="container-page pt-8">
    <div class="mb-6 flex flex-wrap items-end gap-4">
      <div>
        <h1 class="flex items-center gap-2 text-2xl font-semibold text-gray-900 dark:text-white"><FlaskConical class="size-6 text-brand-600" />评测任务</h1>
        <p class="mt-1 text-sm text-gray-500">评测任务串行执行，按 algo.yaml 声明的显存做准入；在线推理优先于未开始的评测。</p>
      </div>
      <RouterLink v-if="can.runEval" to="/evals/new" class="btn-primary ml-auto"><Plus class="size-4" />发起评测</RouterLink>
    </div>

    <!-- 调度器状态 -->
    <div v-if="q" class="card mb-6 grid gap-5 p-4 md:grid-cols-[1.4fr_1fr_1.6fr]">
      <div>
        <p class="mb-1.5 flex items-center gap-1.5 text-xs text-gray-500"><Cpu class="size-3.5" />{{ q.gpuName }} · 显存</p>
        <div class="flex items-baseline gap-1">
          <span class="text-2xl font-semibold text-gray-900 dark:text-white">{{ q.gpuMemUsed.toFixed(1) }}</span>
          <span class="text-sm text-gray-500">/ {{ q.gpuMemTotal }} GB</span>
        </div>
        <div class="mt-2 h-2 overflow-hidden rounded-full bg-gray-100 dark:bg-gray-800">
          <div class="h-full rounded-full bg-brand-500" :style="{ width: memPct + '%' }" />
        </div>
      </div>
      <div class="flex gap-6">
        <div>
          <p class="text-xs text-gray-500">运行中</p>
          <p class="text-2xl font-semibold text-gray-900 dark:text-white">{{ q.running }}</p>
        </div>
        <div>
          <p class="text-xs text-gray-500">排队中</p>
          <p class="text-2xl font-semibold text-gray-900 dark:text-white">{{ q.queued }}</p>
        </div>
      </div>
      <div>
        <p class="mb-1.5 text-xs text-gray-500">推理容器（空闲 5 分钟自动回收）</p>
        <div class="space-y-1">
          <div v-for="w in q.warmContainers" :key="w.algorithmId" class="flex items-center gap-2 text-xs">
            <Flame class="size-3.5 text-orange-500" />
            <RouterLink :to="`/algorithms/${w.algorithmId}`" class="truncate hover:underline">{{ algoFullLabel(w.algorithmId) }}</RouterLink>
            <span class="ml-auto shrink-0 text-gray-500">{{ w.memGB }} GB · 空闲 {{ Math.floor(w.idleSec / 60) }}m{{ w.idleSec % 60 }}s</span>
          </div>
          <p v-if="!q.warmContainers.length" class="flex items-center gap-1 text-xs text-gray-400"><Snowflake class="size-3.5" />无预热容器</p>
        </div>
      </div>
    </div>

    <div class="mb-3 flex gap-1 no-scrollbar overflow-x-auto overflow-y-hidden border-b border-gray-100 dark:border-gray-800">
      <button v-for="t in tabs" :key="t.k" type="button" class="tab" :class="{ 'tab-active': tab === t.k }" @click="tab = t.k">{{ t.label }}</button>
    </div>

    <div class="mb-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
      <select
        v-model="bench"
        class="input min-w-0 w-full sm:w-48 md:w-56"
        aria-label="按评测基准筛选"
      >
        <option value="">全部评测基准</option>
        <option v-for="b in benchmarks ?? []" :key="b.id" :value="b.id">{{ b.displayName }}</option>
      </select>
      <select
        v-model="algo"
        class="input min-w-0 w-full sm:w-56 md:w-64"
        aria-label="按算法筛选"
      >
        <option value="">全部算法</option>
        <option v-for="a in algos?.items ?? []" :key="a.id" :value="a.id">{{ algoOptionLabel(a) }}</option>
      </select>
      <div class="relative min-w-0 w-full sm:min-w-[200px] sm:flex-1">
        <Search class="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-gray-400" />
        <input
          v-model="keyword"
          class="input pl-8"
          placeholder="搜索任务 ID、算法或评测基准…"
          aria-label="搜索评测任务"
        />
      </div>
      <button
        v-if="hasFilters"
        type="button"
        class="btn-ghost shrink-0 self-start sm:self-auto"
        @click="clearFilters"
      >
        <X class="size-4" />清除筛选
      </button>
    </div>

    <StateView
      :loading="loading && !runs"
      :error="error"
      :empty="Boolean(runs) && !filteredRuns.length && hasFilters"
      empty-text="没有符合条件的评测任务"
    >
      <template #empty>
        <button type="button" class="btn-default mt-1" @click="clearFilters">
          <X class="size-4" />清除筛选
        </button>
      </template>
      <div :class="{ 'opacity-60 transition-opacity': loading }">
        <EvalTable :runs="filteredRuns" />
      </div>
    </StateView>
  </div>
</template>
