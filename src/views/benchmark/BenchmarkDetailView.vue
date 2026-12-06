<script setup lang="ts">
import { PLANNED_STANDARDS } from '@/utils/plannedStandards'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDown, ArrowUp, Cpu, Database, FlaskConical, Lock, Pencil, Save, Scale, Trophy, X, Table2, ChartScatter } from 'lucide-vue-next'
import { ApiError, getBenchmark, getEvaluator, getLeaderboard, getStandard, listEvals, updateEvaluator } from '@/api'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { fmtDate, fmtMetric, timeAgo } from '@/utils/format'
import { algoFullLabel, algoName, orgLabel } from '@/utils/display'
import { isSeriesTask, latencyLabel, sampleNoun } from '@/utils/meta'
import type { EvaluatorParamDef, StandardMetric } from '@/types'
import StateView from '@/components/ui/StateView.vue'
import EditBenchmarkModal from '@/components/admin/EditBenchmarkModal.vue'
import TaskBadge from '@/components/ui/TaskBadge.vue'
import OrgAvatar from '@/components/ui/OrgAvatar.vue'
import EvalTable from '@/components/benchmark/EvalTable.vue'
import QuickEvalModal from '@/components/eval/QuickEvalModal.vue'
import TradeoffScatter from '@/components/benchmark/TradeoffScatter.vue'
import CompareBars from '@/components/benchmark/CompareBars.vue'
import { toast } from '@/stores/toast'

const route = useRoute()
const { can } = useSession()
const id = computed(() => route.params.id as string)
const { data: b, loading, error } = useAsync(() => getBenchmark(id.value))
const editOpen = ref(false)
const quickEvalOpen = ref(false)
const { data: rows, reload: reloadRows } = useAsync(() => getLeaderboard(id.value))
const { data: runs, reload: reloadRuns } = useAsync(() => listEvals({ benchmarkId: id.value }))

const activeRunsCount = computed(() => (runs.value ?? []).filter((r) => r.status === 'queued' || r.status === 'running').length)
let pollTimer: ReturnType<typeof setInterval> | undefined
let wasActive = false
watch(
  activeRunsCount,
  (n) => {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = undefined
    }
    if (n > 0) {
      wasActive = true
      pollTimer = setInterval(async () => {
        runs.value = await listEvals({ benchmarkId: id.value })
      }, 700)
    } else if (wasActive) {
      wasActive = false
      void reloadRows()
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => pollTimer && clearInterval(pollTimer))

function onQuickSubmitted() {
  tab.value = 'runs'
  void reloadRuns()
}
const { data: ev } = useAsync(async () => (b.value ? getEvaluator(b.value.evaluator).catch(() => null) : null), [b])
const { data: std, loading: stdLoading, error: stdError, reload: reloadStd } = useAsync(async () => (b.value ? getStandard(b.value.task) : null), [b])

/** 后端没有该任务的标准（404）时，退回前端规划说明（未接入真实评测器，页面上明确标注） */
const plannedStd = computed(() => (b.value && !std.value && !stdLoading.value && !stdError.value ? (PLANNED_STANDARDS[b.value.task] ?? null) : null))
const shownStd = computed(() => std.value ?? plannedStd.value)

/** 页头「基准说明」：主指标定义（名称、方向取基准配置，口径说明取评测标准） */
const primaryMetric = computed(() => b.value?.metrics.find((m) => m.primary) ?? b.value?.metrics[0] ?? null)
const primaryDesc = computed(() => (primaryMetric.value ? (stdMetricMap.value.get(primaryMetric.value.key)?.desc ?? '') : ''))
const datasetName = computed(() => (b.value ? (b.value.datasetId.split('/')[1] ?? b.value.datasetId) : ''))

const stdMetricMap = computed(() => {
  const map = new Map<string, StandardMetric>()
  const s = shownStd.value
  if (!s) return map
  for (const m of [...(s.platformMetrics ?? []), ...(s.metrics ?? [])]) {
    map.set(m.key, m)
    for (const alias of Object.keys(m.aliases ?? {})) map.set(alias, m)
  }
  return map
})

const evConfig = ref<EvaluatorParamDef[]>([])
const savingCfg = ref(false)
watch(
  ev,
  (v) => {
    evConfig.value = v ? JSON.parse(JSON.stringify(v.config)) : []
  },
  { immediate: true },
)
async function saveEvConfig() {
  if (!ev.value) return
  savingCfg.value = true
  try {
    ev.value = await updateEvaluator(ev.value.id, { config: JSON.parse(JSON.stringify(evConfig.value)) })
    toast('评测器参数已保存')
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '保存失败', 'error')
  } finally {
    savingCfg.value = false
  }
}

const tab = ref<'board' | 'chart' | 'runs' | 'rules'>('board')
const sortKey = ref<string>('')
const sortAsc = ref(false)
const selected = ref<string[]>([])

const primary = computed(() => b.value?.metrics.find((m) => m.primary))
/** 排行榜默认只显示主指标 + 前 3 个其他指标，其余通过「全部指标」展开（避免表格横向滚动、表头截断） */
const BOARD_DEFAULT_METRICS = 4
const showAllMetrics = ref(false)
const boardMetrics = computed(() => {
  const all = b.value?.metrics ?? []
  if (showAllMetrics.value || all.length <= BOARD_DEFAULT_METRICS) return all
  const head = primary.value ? [primary.value] : []
  const keep = new Set([...head, ...all.filter((m) => m !== primary.value).slice(0, BOARD_DEFAULT_METRICS - head.length)])
  return all.filter((m) => keep.has(m))
})
const hiddenMetricCount = computed(() => (b.value?.metrics.length ?? 0) - boardMetrics.value.length)
function toggleAllMetrics() {
  showAllMetrics.value = !showAllMetrics.value
  // 收起后若当前排序列被隐藏，恢复按主指标排序
  if (sortKey.value && !boardMetrics.value.some((m) => m.key === sortKey.value)) {
    sortKey.value = ''
    sortAsc.value = false
  }
}
const sorted = computed(() => {
  if (!rows.value || !b.value) return []
  const key = sortKey.value || primary.value!.key
  const m = b.value.metrics.find((x) => x.key === key)!
  const dir = sortKey.value ? (sortAsc.value ? 1 : -1) : m.higherIsBetter ? -1 : 1
  return [...rows.value].sort((x, y) => dir * ((x.run.metrics[key] ?? 0) - (y.run.metrics[key] ?? 0)))
})
function sortBy(k: string) {
  if (sortKey.value === k) sortAsc.value = !sortAsc.value
  else {
    sortKey.value = k
    sortAsc.value = !b.value!.metrics.find((m) => m.key === k)!.higherIsBetter
  }
}
const bestByMetric = computed<Record<string, number | null>>(() => {
  const res: Record<string, number | null> = {}
  const list = rows.value ?? []
  if (!b.value || list.length <= 1) return res
  for (const m of b.value.metrics) {
    const vals = list
      .map((r) => r.run.metrics[m.key])
      .filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    res[m.key] = vals.length ? (m.higherIsBetter ? Math.max(...vals) : Math.min(...vals)) : null
  }
  return res
})
function isBest(k: string, v: number | null | undefined): boolean {
  if (!can.value.seeOthersOnBoard) return false
  if (typeof v !== 'number' || !Number.isFinite(v)) return false
  const target = bestByMetric.value[k]
  return target != null && v === target
}
const rowKey = (r: { run: { algorithmId: string; algoVersion: string } }) => `${r.run.algorithmId}@${r.run.algoVersion}`
function toggle(k: string) {
  const i = selected.value.indexOf(k)
  if (i >= 0) selected.value.splice(i, 1)
  else if (selected.value.length >= 4) toast('最多同时对比 4 个算法', 'info')
  else selected.value.push(k)
}
const compareItems = computed(() =>
  selected.value
    .map((k) => rows.value?.find((r) => rowKey(r) === k))
    .filter(Boolean)
    .map((r) => ({ id: rowKey(r!), label: `${algoName(r!.algorithm)} ${r!.run.algoVersion}`, values: r!.run.metrics })),
)
/** 排行榜中实际出现的评测硬件（按评测记录统计，不写死） */
const hardwareText = computed(() => [...new Set((rows.value ?? []).map((r) => r.run.hardware).filter(Boolean))].join('、') || '—')
const scatterPts = computed(() =>
  (rows.value ?? [])
    .map((r) => ({ r, lat: r.run.metrics.latency_ms ?? r.run.latencyMs }))
    .filter((x) => x.lat != null && primary.value && x.r.run.metrics[primary.value.key] != null)
    .map(({ r, lat }) => ({
      id: rowKey(r),
      label: `${algoName(r.algorithm)} ${r.run.algoVersion}`,
      x: lat!,
      y: r.run.metrics[primary.value!.key],
      selected: selected.value.includes(rowKey(r)),
    })),
)
</script>

<template>
  <StateView :loading="loading" :error="error" back-to="/evals" back-label="返回评测中心">
    <template v-if="b">
      <div class="border-b border-gray-100 bg-gradient-to-t from-amber-50/50 to-white pt-8 dark:border-gray-800 dark:from-amber-900/10 dark:to-gray-950">
        <div class="container-page">
          <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
            <div class="min-w-0 sm:flex-1">
              <p class="flex min-w-0 items-center gap-1.5 text-sm text-gray-500" :title="`评测基准 · ${b.name}`">
                <Trophy class="size-4 shrink-0 text-amber-500" />
                <span class="min-w-0 truncate">评测基准 · <span class="mono">{{ b.name }}</span></span>
              </p>
              <h1 class="mt-1 text-2xl font-semibold text-gray-900 dark:text-white">{{ b.displayName }}</h1>
              <p class="mt-1 max-w-3xl text-sm text-gray-600 dark:text-gray-400">{{ b.description }}</p>

              <!-- 基准说明：用什么数据、按什么标准、以什么排名；完整规则在「评测规则」 -->
              <dl class="mt-4 grid max-w-4xl gap-x-6 gap-y-2 text-sm sm:grid-cols-[auto_1fr]">
                <dt class="text-gray-500 dark:text-gray-400">测试集</dt>
                <dd class="min-w-0">
                  <RouterLink :to="`/datasets/${b.datasetId}`" class="inline-flex max-w-full items-center gap-1 text-gray-800 hover:text-brand-600 hover:underline dark:text-gray-200 dark:hover:text-brand-500" :title="`查看数据集 ${b.datasetId}`">
                    <Database class="size-3.5 shrink-0 text-gray-400" />
                    <span class="mono truncate">{{ datasetName }}</span>
                    <span class="shrink-0 text-gray-500">· 测试集 {{ b.datasetVersion }}</span>
                  </RouterLink>
                </dd>
                <template v-if="shownStd">
                  <dt class="text-gray-500 dark:text-gray-400">评测标准</dt>
                  <dd class="min-w-0 text-gray-700 dark:text-gray-300">
                    <span class="font-medium text-gray-800 dark:text-gray-200">{{ shownStd.title }}</span>
                    <span class="mono ml-1 text-xs text-gray-400">v{{ shownStd.version }}</span>
                    <span v-if="shownStd.summary" class="text-gray-500 dark:text-gray-400">：{{ shownStd.summary }}</span>
                  </dd>
                </template>
                <template v-if="primaryMetric">
                  <dt class="text-gray-500 dark:text-gray-400">主指标</dt>
                  <dd class="min-w-0 text-gray-700 dark:text-gray-300">
                    <span class="font-medium text-gray-800 dark:text-gray-200">{{ primaryMetric.label }}</span>
                    <span class="ml-1 text-xs text-gray-500">{{ primaryMetric.higherIsBetter ? '越高越好' : '越低越好' }}</span>
                    <span v-if="primaryDesc" class="text-gray-500 dark:text-gray-400">：{{ primaryDesc }}</span>
                    <button type="button" class="ml-2 cursor-pointer text-xs whitespace-nowrap text-brand-600 hover:underline dark:text-brand-500" @click="tab = 'rules'">完整评测规则 →</button>
                  </dd>
                </template>
              </dl>

              <div class="mt-4 flex flex-wrap gap-1.5">
                <TaskBadge :task="b.task" class="max-w-full truncate whitespace-nowrap" />
                <button
                  type="button"
                  class="chip mono max-w-full cursor-pointer whitespace-nowrap hover:border-gray-400"
                  :title="`${b.evaluator}@${b.evaluatorVersion}`"
                  @click="tab = 'rules'"
                >
                  <span class="min-w-0 truncate">{{ b.evaluator }}@{{ b.evaluatorVersion }}</span>
                </button>
                <span class="chip max-w-full whitespace-nowrap" title="GT 仅平台可见">
                  <Lock class="size-3 shrink-0" />
                  <span class="min-w-0 truncate">GT 仅平台可见</span>
                </span>
              </div>
            </div>
            <div class="flex flex-wrap gap-2 sm:shrink-0">
              <button v-if="can.admin" class="btn-default" @click="editOpen = true"><Pencil class="size-4" />编辑</button>
              <button v-if="can.runEval" type="button" class="btn-primary" @click="quickEvalOpen = true"><FlaskConical class="size-4" />发起评测</button>
            </div>
          </div>
          <div class="mt-5 flex gap-1 no-scrollbar overflow-x-auto overflow-y-hidden">
            <button class="tab" :class="{ 'tab-active': tab === 'board' }" @click="tab = 'board'"><Table2 class="size-4" />排行榜</button>
            <button class="tab" :class="{ 'tab-active': tab === 'chart' }" @click="tab = 'chart'"><ChartScatter class="size-4" />精度 / 速度</button>
            <button class="tab" :class="{ 'tab-active': tab === 'runs' }" @click="tab = 'runs'"><FlaskConical class="size-4" />全部评测<span class="chip px-1 py-0 text-[10px]">{{ runs?.length ?? 0 }}</span></button>
            <button class="tab" :class="{ 'tab-active': tab === 'rules' }" @click="tab = 'rules'">评测规则</button>
          </div>
        </div>
      </div>

      <div class="container-page pt-6">
        <!-- 排行榜 -->
        <div v-if="tab === 'board'">
          <div class="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1">
            <p class="text-sm text-gray-500">每个“算法版本”仅取最新一次有效结果上榜。<template v-if="can.seeOthersOnBoard">勾选最多 4 个进行对比；点击列头排序。</template><template v-else>厂商账号仅显示你的算法的成绩与名次，其他厂商的结果不可见。</template></p>
            <button
              v-if="b.metrics.length > BOARD_DEFAULT_METRICS"
              type="button"
              class="btn-ghost ml-auto px-2 py-1 text-xs"
              :aria-expanded="showAllMetrics"
              @click="toggleAllMetrics"
            >
              {{ showAllMetrics ? '收起指标' : `全部指标（另有 ${hiddenMetricCount} 项）` }}
            </button>
          </div>
          <StateView :loading="!rows" :empty="rows && !rows.length" empty-text="暂无上榜结果">
            <div class="card scroll-thin overflow-x-auto">
              <table class="table-base">
                <thead>
                  <tr>
                    <th class="w-8"><span class="sr-only">对比</span></th>
                    <th class="w-12">排名</th>
                    <th>算法</th>
                    <th>版本</th>
                    <th
                      v-for="m in boardMetrics"
                      :key="m.key"
                      :title="m.higherIsBetter ? '越大越好' : '越小越好'"
                      class="cursor-pointer text-right select-none hover:text-gray-900 dark:hover:text-white"
                      :class="m.primary ? 'bg-amber-50/70! dark:bg-amber-900/20!' : ''"
                      @click="sortBy(m.key)"
                    >
                      <span class="inline-flex items-center justify-end gap-1" :class="m.primary ? 'font-semibold text-gray-900 dark:text-white' : ''">
                        <span
                          v-if="m.primary"
                          class="chip border-amber-300 bg-amber-50 px-1 py-0 text-[10px] font-medium text-amber-700 dark:border-amber-800 dark:bg-amber-900/30 dark:text-amber-300"
                        >主指标</span>
                        <span>{{ m.label }}<span v-if="m.unit" class="font-normal text-gray-400">({{ m.unit }})</span></span>
                        <span class="font-normal text-gray-400 dark:text-gray-500" aria-hidden="true">{{ m.higherIsBetter ? '↑' : '↓' }}</span>
                        <ArrowUp v-if="sortKey === m.key && sortAsc" class="size-3 shrink-0 text-brand-600 dark:text-brand-500" />
                        <ArrowDown v-else-if="sortKey === m.key" class="size-3 shrink-0 text-brand-600 dark:text-brand-500" />
                      </span>
                    </th>
                    <th>评测时间</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in sorted" :key="r.run.id" class="hover:bg-gray-50 dark:hover:bg-gray-900" :class="selected.includes(rowKey(r)) ? 'bg-brand-50/60 dark:bg-brand-600/10' : ''">
                    <td><input type="checkbox" class="size-4 accent-brand-600" :checked="selected.includes(rowKey(r))" :aria-label="`对比 ${r.algorithm.name}`" @change="toggle(rowKey(r))" /></td>
                    <td class="mono whitespace-nowrap font-semibold" :class="r.rank <= 3 ? ['text-amber-500', 'text-gray-400', 'text-orange-700'][r.rank - 1] : 'text-gray-500'">{{ r.rank }}</td>
                    <td class="whitespace-nowrap" :title="algoFullLabel(r.algorithm)">
                      <RouterLink
                        :to="`/algorithms/${r.algorithm.id}`"
                        class="flex max-w-[180px] items-center gap-1.5 whitespace-nowrap hover:text-brand-600 sm:max-w-[240px]"
                        :title="algoFullLabel(r.algorithm)"
                      >
                        <OrgAvatar :org="r.algorithm.org" :size="16" />
                        <span class="min-w-0 truncate">{{ algoFullLabel(r.algorithm) }}</span>
                      </RouterLink>
                    </td>
                    <td class="whitespace-nowrap"><RouterLink :to="`/evals/${r.run.id}`" class="mono text-gray-600 hover:underline dark:text-gray-400">{{ r.run.algoVersion }}</RouterLink></td>
                    <td
                      v-for="m in boardMetrics"
                      :key="m.key"
                      class="mono text-right whitespace-nowrap"
                      :class="[
                        isBest(m.key, r.run.metrics[m.key])
                          ? 'font-bold text-emerald-600 dark:text-emerald-400'
                          : m.primary
                            ? 'font-medium text-gray-900 dark:text-white'
                            : '',
                        m.primary ? 'bg-amber-50/40 dark:bg-amber-900/15' : '',
                      ]"
                    >
                      {{ fmtMetric(r.run.metrics[m.key], m.unit) }}
                    </td>
                    <td class="whitespace-nowrap text-gray-500">{{ timeAgo(r.run.finishedAt ?? r.run.submittedAt) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </StateView>

          <div v-if="compareItems.length" class="card mt-6 p-5">
            <div class="mb-4 flex items-center gap-2">
              <h2 class="section-title">算法对比</h2>
              <span class="text-sm text-gray-500">{{ compareItems.length }} / 4</span>
              <button class="btn-ghost ml-auto text-xs" @click="selected = []"><X class="size-3.5" />清除</button>
            </div>
            <CompareBars :metrics="b.metrics" :items="compareItems" />
          </div>
        </div>

        <!-- 精度/速度 -->
        <div v-else-if="tab === 'chart'" class="card p-5">
          <h2 class="section-title">{{ primary!.label }} 与{{ latencyLabel(b.task) }}</h2>
          <p class="mt-1 mb-4 text-sm text-gray-500">横轴为平均每个{{ sampleNoun(b.task) }}的推理耗时；虚线为帕累托前沿（同等耗时下精度最高）。点击点可加入/移出对比。评测硬件：{{ hardwareText }}。</p>
          <TradeoffScatter v-if="scatterPts.length" :points="scatterPts" :x-label="`${latencyLabel(b.task)} ms`" :y-label="primary!.label" :y-unit="primary!.unit" @toggle="toggle" />
          <p v-else class="text-sm text-gray-500">暂无数据</p>
        </div>

        <!-- 全部评测 -->
        <div v-else-if="tab === 'runs'">
          <EvalTable :runs="runs ?? []" hide-bench />
        </div>

        <!-- 规则 -->
        <div v-else class="space-y-6">
          <!-- 评测标准 -->
          <div class="card min-w-0 space-y-4 p-5 text-sm">
            <div class="flex flex-wrap items-center gap-2">
              <h2 class="section-title">评测标准</h2>
              <template v-if="shownStd">
                <span class="font-medium text-gray-800 dark:text-gray-200">{{ shownStd.title }}</span>
                <span class="chip mono">v{{ shownStd.version.replace(/^v/, '') }}</span>
                <span v-if="plannedStd" class="chip border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-800 dark:bg-amber-900/30 dark:text-amber-300">规划标准 · 未接入真实评测器</span>
              </template>
            </div>

            <template v-if="shownStd">
              <p class="text-gray-600 dark:text-gray-400">{{ shownStd.summary }}</p>

              <div class="grid gap-5 border-t border-gray-100 pt-4 md:grid-cols-2 dark:border-gray-800">
                <!-- 算法需要提供 -->
                <div class="min-w-0 space-y-2.5">
                  <h3 class="text-xs font-semibold tracking-wide text-gray-500 uppercase dark:text-gray-400">算法需要提供</h3>
                  <div>
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400">入口签名</div>
                    <code class="mono block max-w-full rounded-lg bg-gray-50 px-2.5 py-1.5 text-xs wrap-break-word whitespace-pre-wrap text-gray-800 dark:bg-gray-800 dark:text-gray-200">{{ shownStd.interface.entry }}</code>
                  </div>
                  <div v-if="shownStd.interface.channels?.length">
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400">输入通道（{{ shownStd.interface.channels.length }} 维）</div>
                    <div class="flex flex-wrap gap-1">
                      <code v-for="ch in shownStd.interface.channels" :key="ch" class="chip mono">{{ ch }}</code>
                    </div>
                  </div>
                  <div>
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400">输出字段</div>
                    <ul class="space-y-1.5">
                      <li v-for="(out, name) in shownStd.interface.outputs" :key="name" class="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs">
                        <code class="mono font-medium text-gray-900 dark:text-white">{{ name }}</code>
                        <span v-if="out.shape" class="mono text-gray-500 dark:text-gray-400">{{ out.shape }}</span>
                        <span
                          class="chip py-0 text-[11px]"
                          :class="out.required ? 'border-rose-200 bg-rose-50 text-rose-700 dark:border-rose-900 dark:bg-rose-900/30 dark:text-rose-300' : ''"
                        >{{ out.required ? '必需' : '可选' }}</span>
                        <span class="text-gray-600 dark:text-gray-400">{{ out.desc }}</span>
                      </li>
                    </ul>
                  </div>
                  <div>
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400">算法包文件清单</div>
                    <div class="flex flex-wrap gap-1.5 text-xs">
                      <span class="chip"><code class="mono">algo.yaml</code></span>
                      <span class="chip">
                        <template v-if="shownStd.interface.style === 'per_sample'"><code class="mono">predictor.py</code>（实现入口）</template>
                        <template v-else>入口文件（实现 <code class="mono">predict_batch</code>）</template>
                      </span>
                      <span class="chip"><code class="mono">weights/</code>（可选）</span>
                    </div>
                  </div>
                  <div
                    v-if="!shownStd.self_service && shownStd.notes?.length"
                    class="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-900/20 dark:text-amber-300"
                  >
                    <p v-for="(note, i) in shownStd.notes" :key="i">{{ note }}</p>
                  </div>
                </div>

                <!-- 数据集格式 -->
                <div class="min-w-0 space-y-2.5">
                  <h3 class="text-xs font-semibold tracking-wide text-gray-500 uppercase dark:text-gray-400">数据集格式</h3>
                  <div class="flex flex-wrap items-center gap-2 text-xs">
                    <span class="text-gray-500 dark:text-gray-400">数据目录</span>
                    <code class="chip mono">{{ shownStd.dataset.data_dir }}/</code>
                  </div>
                  <div>
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400"><code class="mono">labels.csv</code> 必需列</div>
                    <div class="flex flex-wrap gap-1">
                      <code v-for="col in shownStd.dataset.label_columns" :key="col" class="chip mono">{{ col }}</code>
                    </div>
                  </div>
                  <div v-if="shownStd.dataset.meta_required?.length">
                    <div class="mb-1 text-xs text-gray-500 dark:text-gray-400"><code class="mono">meta.json</code> 必需字段</div>
                    <div class="flex flex-wrap gap-1">
                      <code v-for="field in shownStd.dataset.meta_required" :key="field" class="chip mono">{{ field }}</code>
                    </div>
                  </div>
                </div>
              </div>
            </template>
            <p v-else-if="stdLoading" class="text-gray-400 dark:text-gray-500">正在加载评测标准…</p>
            <p v-else-if="stdError" class="flex flex-wrap items-center gap-2 text-gray-500 dark:text-gray-400">
              {{ stdError.message }}，暂时无法显示评测标准。
              <button type="button" class="btn-default px-2 py-0.5 text-xs" @click="reloadStd">重试</button>
            </p>
            <p v-else class="text-gray-500 dark:text-gray-400">该任务类型尚未定义评测标准；基准未上传自定义评测器脚本时，评测结果为前端模拟。</p>
          </div>

          <div class="grid gap-6 lg:grid-cols-2">
            <div class="card min-w-0 p-5">
              <h2 class="section-title mb-3">指标配置</h2>
              <div class="scroll-thin overflow-x-auto">
                <table class="table-base">
                  <thead><tr><th>指标</th><th>键</th><th>方向</th><th>角色</th><th>口径说明</th></tr></thead>
                  <tbody>
                    <tr v-for="m in b.metrics" :key="m.key">
                      <td class="whitespace-nowrap">{{ m.label }} <span v-if="m.unit" class="text-gray-400">({{ m.unit }})</span></td>
                      <td class="mono whitespace-nowrap">{{ m.key }}</td>
                      <td class="whitespace-nowrap">{{ m.higherIsBetter ? '越高越好' : '越低越好' }}</td>
                      <td class="whitespace-nowrap"><span v-if="m.primary" class="chip border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-800 dark:bg-amber-900/30 dark:text-amber-300">主指标</span><span v-else class="text-gray-400">辅助</span></td>
                      <td class="min-w-[160px] text-xs text-gray-600 dark:text-gray-400">
                        <template v-if="stdMetricMap.get(m.key)?.desc || stdMetricMap.get(m.key)?.known_issue">
                          <span v-if="stdMetricMap.get(m.key)?.desc">{{ stdMetricMap.get(m.key)!.desc }}</span>
                          <p
                            v-if="stdMetricMap.get(m.key)?.known_issue"
                            class="mt-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300"
                          >
                            已知问题：{{ stdMetricMap.get(m.key)!.known_issue }}
                          </p>
                        </template>
                        <span v-else class="text-gray-400">—</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
            <div class="card min-w-0 space-y-3 p-5 text-sm">
              <h2 class="section-title">评测流程</h2>
              <ol v-if="isSeriesTask(b.task)" class="list-inside list-decimal space-y-1.5 text-gray-600 dark:text-gray-400">
                <li>评测器读取 <code class="mono">{{ b.datasetId }}@{{ b.datasetVersion }}</code> 测试集 <code class="mono">series/</code> 下的全部时序窗口（labels.csv 真值留在评测器内）。</li>
                <li>按标准接口调用算法 <code class="mono">predict_batch(输入窗口, 场站 / 机器规格)</code>，算法只拿到输入，拿不到真值。</li>
                <li>评测器 <code class="mono">{{ b.evaluator }}@{{ b.evaluatorVersion }}</code> 校验输出形状后计算指标<template v-if="b.task === 'server-fault'">，并做因果性检查（改动未来数据不得影响过去的输出），同时给出全判正常与静态阈值告警两个参照基线</template><template v-else>，并给出持续法与 NWP 名义曲线两个参照基线</template>。</li>
                <li>记录代码与权重摘要、参数、硬件与实测耗时，保证可复现。</li>
              </ol>
              <ol v-else class="list-inside list-decimal space-y-1.5 text-gray-600 dark:text-gray-400">
                <li>算法容器以 <code class="mono">batch</code> 模式启动，<b>断网</b>，按声明限制 CPU / 内存 / 显存。</li>
                <li>只读挂载 <code class="mono">{{ b.datasetId }}@{{ b.datasetVersion }}</code> 测试集的 <code class="mono">images/</code>（不挂载 labels.csv）。</li>
                <li>容器输出 <code class="mono">predictions.json</code> 后退出。</li>
                <li>平台侧评测器 <code class="mono">{{ b.evaluator }}@{{ b.evaluatorVersion }}</code> 读取 GT 计算指标。</li>
                <li>记录镜像 digest、权重哈希、参数与硬件信息，保证可复现。</li>
              </ol>
              <p class="text-xs text-gray-500">创建于 {{ fmtDate(b.createdAt) }} · 组织 {{ orgLabel(b.org) }}</p>
            </div>
          </div>

          <!-- 评测器说明与可调参数 -->
          <div class="card overflow-hidden">
            <div class="flex flex-wrap items-start justify-between gap-3 border-b border-gray-100 px-5 py-4 dark:border-gray-800">
              <div class="min-w-0 flex-1">
                <h2 class="section-title flex items-center gap-2">
                  <Scale class="size-4 text-brand-600" />
                  评测器：{{ ev?.name ?? b.evaluator }}
                  <span class="chip mono text-xs font-normal">{{ b.evaluator }}@{{ b.evaluatorVersion }}</span>
                </h2>
                <p class="mt-1 text-sm text-gray-600 dark:text-gray-400">
                  {{ ev?.description ?? '平台侧评测器负责读取隐藏测试集真值（labels.csv），并与算法预测结果比对计算各项指标。' }}
                </p>
                <div v-if="ev" class="mt-2 flex flex-wrap gap-1.5">
                  <span class="chip"><Cpu class="size-3 text-gray-400" />{{ ev.runtime }}</span>
                  <span class="chip mono">入口：{{ ev.entrypoint }}</span>
                </div>
              </div>
              <button v-if="can.admin && ev && evConfig.length" class="btn-primary text-xs" :disabled="savingCfg" @click="saveEvConfig">
                <Save class="size-3.5" />{{ savingCfg ? '保存中…' : '保存参数' }}
              </button>
            </div>

            <div v-if="evConfig.length" class="divide-y divide-gray-100 dark:divide-gray-800">
              <div v-for="p in evConfig" :key="p.key" class="grid items-center gap-3 px-5 py-3 sm:grid-cols-[1fr_220px]">
                <div class="min-w-0">
                  <p class="text-sm font-medium text-gray-900 dark:text-white">
                    {{ p.label }} <code class="mono ml-1 text-xs font-normal text-gray-400">{{ p.key }}</code>
                  </p>
                  <p v-if="p.desc" class="text-xs text-gray-500">{{ p.desc }}</p>
                </div>
                <div>
                  <input v-if="p.type === 'number'" v-model.number="p.value" type="number" step="any" class="input mono" :disabled="!can.admin" />
                  <select v-else-if="p.type === 'select'" v-model="p.value" class="input" :disabled="!can.admin">
                    <option v-for="opt in p.options" :key="opt" :value="opt">{{ opt }}</option>
                  </select>
                  <label v-else-if="p.type === 'boolean'" class="inline-flex cursor-pointer items-center gap-2 text-sm">
                    <input v-model="p.value" type="checkbox" class="size-4 accent-brand-600" :disabled="!can.admin" />
                    <span>{{ p.value ? '开启' : '关闭' }}</span>
                  </label>
                  <input v-else v-model="p.value" class="input mono" :disabled="!can.admin" />
                </div>
              </div>
            </div>
            <p v-else class="px-5 py-4 text-sm text-gray-500">该评测器使用默认算分规则，无需额外调整参数。</p>
          </div>
        </div>
      </div>
      <EditBenchmarkModal v-model:open="editOpen" :b="b" @saved="b = $event" />
      <QuickEvalModal v-model:open="quickEvalOpen" :initial-bench-id="b.id" @submitted="onQuickSubmitted" />
    </template>
  </StateView>
</template>
