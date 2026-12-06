<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Ban, ChevronDown, CircleAlert, Clock, Cpu, FileJson, FlaskConical, Gauge, RotateCw, ScrollText } from 'lucide-vue-next'
import { cancelEval, createEval, getBenchmark, getEval, isRealBackendEval, ApiError } from '@/api'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { toast } from '@/stores/toast'
import { fmtDate, fmtDuration, fmtMetric, hashStr } from '@/utils/format'
import { algoFullLabel, algoName } from '@/utils/display'
import { isImageTask, latencyLabel } from '@/utils/meta'
import { datasets } from '@/mock/datasets'
import StateView from '@/components/ui/StateView.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import HashText from '@/components/ui/HashText.vue'
import OrgAvatar from '@/components/ui/OrgAvatar.vue'
import SynthImage from '@/components/ui/SynthImage.vue'
import SfEvalViz from '@/components/serverfault/SfEvalViz.vue'
import PfEvalViz from '@/components/powerforecast/PfEvalViz.vue'
import PanelRenderer from '@/components/eval/PanelRenderer.vue'
import EvalSectionNav, { type EvalSectionItem } from '@/components/eval/EvalSectionNav.vue'
import { useRouter } from 'vue-router'

const route = useRoute()
const router = useRouter()
const { can, user } = useSession()
const { data: run, loading, error, reload } = useAsync(() => getEval(route.params.id as string))
// 真实评测任务运行中静默轮询进度与日志（不触发 loading 闪烁）
let pollTimer: ReturnType<typeof setInterval> | undefined
let polling = false
watch(
  () => run.value?.status,
  (st) => {
    if (pollTimer) {
      clearInterval(pollTimer)
      pollTimer = undefined
    }
    if (st === 'queued' || st === 'running') {
      pollTimer = setInterval(async () => {
        if (polling) return
        polling = true
        try {
          run.value = await getEval(route.params.id as string)
        } catch {
          /* ignore transient poll error */
        } finally {
          polling = false
        }
      }, 1200)
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => pollTimer && clearInterval(pollTimer))
const benchId = computed(() => run.value?.benchmarkId ?? '')
const { data: bench } = useAsync(async () => (benchId.value ? getBenchmark(benchId.value) : undefined), [benchId])
const ds = computed(() => datasets.find((d) => d.id === bench.value?.datasetId))
const primary = computed(() => bench.value?.metrics.find((m) => m.primary))
const task = computed(() => bench.value?.task ?? ds.value?.task)

/** 下载本次评测结果（指标、分类别结果、参数、日志与可视化数据）为 JSON */
function downloadResult() {
  if (!run.value) return
  const blob = new Blob([JSON.stringify(run.value, null, 2)], { type: 'application/json' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `${run.value.id}.json`
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

const primaryMetric = computed(() => primary.value ?? bench.value?.metrics[0])
const secondaryMetrics = computed(() => (bench.value?.metrics ?? []).filter((m) => m.key !== primaryMetric.value?.key))
/**
 * 参照基线（不训练的对照方法），统一为 { name, value, comparable }：
 * 功率预测给出考核准确率；服务器故障检测给出与算法相同口径的检测指标，取主指标对应的值。
 * comparable 为 true 时 value 与主指标同口径，可以算差值。
 */
const baselines = computed(() => {
  const pk = primaryMetric.value?.key
  const pf = run.value?.vizPowerForecast?.baselines
  if (pf?.length) return pf.map((b) => ({ key: b.key, name: b.name, value: b.accuracy, unit: '%', comparable: pk === 'accuracy_rate' }))
  const sf = run.value?.vizServerFault?.baselines
  if (sf?.length && pk) {
    return sf
      .filter((b) => Number.isFinite(b.metrics?.[pk]))
      .map((b) => ({ key: b.key, name: b.name, value: b.metrics[pk], unit: primaryMetric.value?.unit ?? '', comparable: true }))
  }
  return []
})
/** 基线口径说明（原 PfEvalViz「参照基线」卡片中的说明，合并到评测结果卡后保留） */
const baselineNote = computed(() => {
  if (!baselines.value.length) return ''
  if (run.value?.vizServerFault?.baselines?.length) {
    return '同一测试集、同一口径。基线不训练、只看当前分钟：全判正常即从不报警；静态阈值告警在任一通道达到常见告警阈值（CPU / 内存 / 显存 ≥ 90%，CPU 温度 ≥ 80℃，GPU 温度 ≥ 85℃，磁盘 IO / 网络 ≥ 规格上限 90%）的分钟报警，阈值未在测试集上调参。'
  }
  const h = run.value?.vizPowerForecast?.solarEvalHours
  const hours = h ? `风电全天、光伏 ${h[0]}:00–${h[1]}:00` : '全天'
  const n = run.value?.vizPowerForecast?.evalHours
  return `同一测试集、同一考核口径（${hours}${n ? `，共 ${n.toLocaleString()} 个预测小时` : ''}）。基线不训练：持续法直接用前一天曲线，NWP + 名义曲线把 NWP 预报代入通用风机功率曲线 / 光伏标准条件效率。`
})
/** 主指标相对最佳基线的改进量（百分点，正数 = 优于基线，已按指标方向换算）；只对百分比指标计算 */
const baselineDelta = computed(() => {
  const m = primaryMetric.value
  if (!m || m.unit !== '%') return null
  const val = run.value?.metrics?.[m.key]
  if (typeof val !== 'number' || !Number.isFinite(val)) return null
  const vals = baselines.value.filter((b) => b.comparable && Number.isFinite(b.value)).map((b) => b.value)
  if (!vals.length) return null
  return m.higherIsBetter ? val - Math.max(...vals) : Math.min(...vals) - val
})

const isActive = computed(() => !!run.value && (run.value.status === 'queued' || run.value.status === 'running'))
const isOwnerOrAdmin = computed(() => !!run.value && (can.value.admin || run.value.submittedBy === user.value.username))
// 真实后端评测暂不支持中途取消（后端无取消接口），按钮置灰并说明原因
const cancelUnsupported = computed(() => !!run.value && isRealBackendEval(run.value.id))
const canCancel = computed(() => isActive.value && isOwnerOrAdmin.value && !cancelUnsupported.value)

// 每类指标：优先展示真实评测返回的 perClass，否则按基准降级
const perClass = computed(() => {
  if (!run.value || run.value.status !== 'succeeded') return []
  if (run.value.perClass?.length) {
    return [...run.value.perClass]
      .map((c) => {
        const raw = c as unknown as Record<string, unknown>
        const label = String(raw.label ?? raw.name ?? '类别')
        const v = Number(raw.value ?? raw.accuracy_rate ?? 0)
        return { label, v: Number.isFinite(v) ? v : 0 }
      })
      .sort((a, b) => a.v - b.v)
  }
  if (!ds.value || !primary.value) return []
  const base = run.value.metrics[primary.value.key]
  return ds.value.classes
    .filter((c) => !c.startsWith('……'))
    .slice(0, 10)
    .map((c) => {
      const h = hashStr(c + run.value!.id)
      return { label: c, v: Math.max(0, Math.min(100, base + ((h % 200) - 100) / 8)) }
    })
    .sort((a, b) => a.v - b.v)
})
const errTypes = ['漏检', '误检', '定位偏差', '类别混淆']

const showMetrics = computed(() => Boolean(bench.value && run.value?.status === 'succeeded'))
const enabledPanels = computed(() => {
  const all = run.value?.panels ?? []
  const allowed = bench.value?.enabledPanels
  if (!allowed?.length) return all
  return all.filter((p) => allowed.includes(p.id))
})
const showViz = computed(() =>
  Boolean(run.value?.status === 'succeeded' && (enabledPanels.value.length || run.value.vizServerFault || run.value.vizPowerForecast)),
)
const showErrorSamples = computed(() => Boolean(can.value.testAccess && ds.value && run.value?.status === 'succeeded' && isImageTask(task.value)))

const navItems = computed<EvalSectionItem[]>(() => {
  if (!run.value) return []
  const items: EvalSectionItem[] = []
  if (showMetrics.value) items.push({ id: 'eval-metrics', label: '指标' })
  if (showViz.value) items.push({ id: 'eval-viz', label: '可视化' })
  if (perClass.value.length) items.push({ id: 'eval-per-class', label: '分项结果' })
  if (showErrorSamples.value) items.push({ id: 'eval-errors', label: '错误样本' })
  items.push({ id: 'eval-logs', label: '运行日志' })
  items.push({ id: 'eval-repro', label: '复现信息' })
  return items
})

const LOG_WRAP_STORAGE_KEY = 'algohub:eval-log-wrap'
function loadLogWrap(): boolean {
  try {
    return localStorage.getItem(LOG_WRAP_STORAGE_KEY) === '1'
  } catch {
    return false
  }
}
const logWrap = ref(loadLogWrap())
watch(logWrap, (val) => {
  try {
    localStorage.setItem(LOG_WRAP_STORAGE_KEY, val ? '1' : '0')
  } catch {
    /* ignore storage error */
  }
})

async function cancel() {
  await cancelEval(run.value!.id)
  toast('任务已取消', 'info')
  reload()
}
async function rerun() {
  try {
    const r = await createEval({ algorithmId: run.value!.algorithmId, algoVersion: run.value!.algoVersion, benchmarkId: run.value!.benchmarkId, params: run.value!.params })
    toast(`已按相同配置重新提交：${r.id}`)
    router.push(`/evals/${r.id}`)
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '提交失败', 'error')
  }
}
</script>

<template>
  <StateView :loading="loading && !run" :error="error" back-to="/evals?view=tasks" back-label="返回评测记录">
    <div v-if="run">
      <div class="container-page pt-8">
        <div class="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
        <div class="min-w-0 sm:flex-1">
          <p class="flex min-w-0 items-center gap-1.5 text-sm text-gray-500" :title="`评测任务 ${run.id}`">
            <FlaskConical class="size-4 shrink-0" />
            <span class="min-w-0 truncate">评测任务 <span class="mono">{{ run.id }}</span></span>
          </p>
          <h1 class="mt-1 flex flex-wrap items-center gap-2 text-xl font-semibold text-gray-900 dark:text-white">
            <OrgAvatar :org="run.algorithmId.split('/')[0]" :size="22" />
            <RouterLink :to="`/algorithms/${run.algorithmId}`" class="hover:text-brand-600" :title="algoFullLabel(run.algorithmId)">{{ algoName(run.algorithmId) }}</RouterLink>
            <span class="mono text-gray-400">{{ run.algoVersion }}</span>
            <span class="text-gray-300">×</span>
            <RouterLink :to="`/benchmarks/${run.benchmarkId}`" class="hover:text-brand-600">{{ bench?.displayName ?? run.benchmarkId }}</RouterLink>
          </h1>
          <div class="mt-2 flex flex-wrap items-center gap-3 text-sm text-gray-500">
            <StatusBadge :status="run.status" kind="eval" />
            <span v-if="run.status === 'succeeded'" class="text-xs" :class="run.isLatestValid ? 'text-emerald-600' : 'text-gray-400'">{{ run.isLatestValid ? '✓ 当前上榜结果' : '已被同版本更新的结果覆盖' }}</span>
            <span>由 {{ run.submittedBy }} 提交于 {{ fmtDate(run.submittedAt) }}</span>
          </div>
        </div>
        <div class="flex flex-wrap gap-2 sm:shrink-0">
          <button v-if="canCancel" class="btn-danger" @click="cancel"><Ban class="size-4" />取消任务</button>
          <button
            v-else-if="isActive && isOwnerOrAdmin && cancelUnsupported"
            class="btn-default cursor-not-allowed opacity-60"
            disabled
            title="真实评测正在后端执行，暂不支持中途取消"
          >
            <Ban class="size-4" />取消任务
          </button>
          <button v-if="can.runEval && (run.status === 'succeeded' || run.status === 'failed' || run.status === 'canceled')" class="btn-default" @click="rerun"><RotateCw class="size-4" />按相同配置重跑</button>
        </div>
        </div>
      </div>

      <!-- 页内导航 -->
      <EvalSectionNav :items="navItems" />

      <div class="container-page">
      <!-- 进度 -->
      <div v-if="run.status === 'running' || run.status === 'queued'" class="card mt-6 p-4">
        <div class="mb-2 flex justify-between text-sm">
          <span>{{ run.status === 'queued' ? '等待 GPU 资源…' : '推理中' }}</span><span class="mono">{{ run.progress }}%</span>
        </div>
        <div class="h-2 overflow-hidden rounded-full bg-gray-100 dark:bg-gray-800">
          <div class="h-full rounded-full bg-sky-500 transition-all" :class="{ 'animate-pulse': run.status === 'queued' }" :style="{ width: Math.max(run.progress, 2) + '%' }" />
        </div>
      </div>
      <div v-if="run.error" class="mt-6 flex gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950/40 dark:text-rose-300">
        <CircleAlert class="size-5 shrink-0" />
        <div><p class="font-medium">任务失败</p><p class="mt-0.5">{{ run.error }}</p></div>
      </div>

      <!-- 指标 -->
      <section v-if="bench && run.status === 'succeeded' && primaryMetric" id="eval-metrics" class="card mt-6 scroll-mt-32 p-5">
        <h2 class="section-title mb-4">评测结果</h2>
        <div
          v-if="primaryMetric"
          class="grid gap-6"
          :class="secondaryMetrics.length ? 'lg:grid-cols-[minmax(240px,300px)_1fr] lg:items-start' : ''"
        >
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-sm font-medium text-gray-700 dark:text-gray-200">{{ primaryMetric.label }}</span>
              <span v-if="primaryMetric.primary" class="chip py-0 text-[11px]">主指标</span>
              <span class="text-xs text-gray-500 dark:text-gray-400">{{ primaryMetric.higherIsBetter ? '越高越好' : '越低越好' }}</span>
            </div>
            <p class="mt-2 text-3xl font-semibold tracking-tight tabular-nums text-gray-900 sm:text-4xl dark:text-white">
              {{ fmtMetric(run.metrics[primaryMetric.key], primaryMetric.unit) }}<span v-if="primaryMetric.unit" class="ml-1 text-base font-normal text-gray-400">{{ primaryMetric.unit }}</span>
            </p>
            <div v-if="baselines.length" class="mt-4 space-y-1.5 border-t border-gray-100 pt-3 text-xs dark:border-gray-800">
              <p
                v-if="baselineDelta !== null"
                class="font-medium"
                :class="
                  baselineDelta >= 0.05
                    ? 'text-emerald-600 dark:text-emerald-400'
                    : baselineDelta <= -0.05
                      ? 'text-rose-600 dark:text-rose-400'
                      : 'text-gray-500 dark:text-gray-400'
                "
              >
                <template v-if="Math.abs(baselineDelta) < 0.05">与最佳基线持平</template>
                <template v-else-if="baselineDelta > 0">优于最佳基线 {{ baselineDelta.toFixed(1) }} 个百分点</template>
                <template v-else>不及最佳基线 {{ Math.abs(baselineDelta).toFixed(1) }} 个百分点</template>
              </p>
              <div class="space-y-1 text-gray-500 dark:text-gray-400">
                <div v-for="b in baselines" :key="b.key" class="flex items-center justify-between gap-2">
                  <span class="truncate">{{ b.name }}</span>
                  <span class="mono shrink-0 text-gray-700 dark:text-gray-300">{{ fmtMetric(b.value, b.unit) }}{{ b.unit === '%' ? '%' : b.unit ? ` ${b.unit}` : '' }}</span>
                </div>
              </div>
              <p v-if="baselineNote" class="text-[11px] leading-relaxed text-gray-500 dark:text-gray-400">{{ baselineNote }}</p>
            </div>
          </div>

          <dl
            v-if="secondaryMetrics.length"
            class="grid grid-cols-2 gap-x-6 gap-y-4 border-t border-gray-100 pt-4 sm:grid-cols-3 lg:grid-cols-4 lg:border-t-0 lg:border-l lg:pt-0 lg:pl-6 dark:border-gray-800"
          >
            <div v-for="m in secondaryMetrics" :key="m.key" class="min-w-0">
              <dt class="text-xs leading-snug text-gray-500 dark:text-gray-400">{{ m.label }}</dt>
              <dd class="mt-1 text-base font-semibold tabular-nums text-gray-900 dark:text-white">
                {{ fmtMetric(run.metrics[m.key], m.unit) }}<span v-if="m.unit" class="ml-0.5 text-xs font-normal text-gray-400">{{ m.unit }}</span>
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <!-- 可视化图表 -->
      <div v-if="showViz" id="eval-viz" class="mt-6 scroll-mt-32 space-y-6">
        <!-- 通用数据驱动可视化面板（按基准 enabledPanels 裁剪，跨任务复用） -->
        <PanelRenderer v-if="run.status === 'succeeded' && enabledPanels.length" :panels="enabledPanels" :can-see-test-data="can.testAccess" />
        <!-- 历史快照兼容：仅在尚无标准 panels 时展示专用时序组件 -->
        <SfEvalViz v-if="run.status === 'succeeded' && !enabledPanels.length && run.vizServerFault" :viz="run.vizServerFault" :show-cases="can.testAccess" />
        <PfEvalViz
          v-if="run.status === 'succeeded' && !enabledPanels.length && run.vizPowerForecast"
          :viz="run.vizPowerForecast"
          :show-cases="can.testAccess"
          :show-baselines="false"
        />
      </div>

      <div class="mt-6 grid gap-6 lg:grid-cols-[1fr_380px]">
        <div class="min-w-0 space-y-6">
          <!-- 每类指标 -->
          <div v-if="perClass.length" id="eval-per-class" class="card scroll-mt-32 p-5">
            <h2 class="section-title mb-1">{{ run.perClassLabel ?? `各类别 ${primary?.label ?? ''}` }}</h2>
            <p class="mb-4 text-xs text-gray-500">按得分升序，便于定位薄弱类别</p>
            <div class="space-y-2">
              <div v-for="c in perClass" :key="c.label" class="flex items-center gap-3 text-sm">
                <span class="w-28 shrink-0 truncate">{{ c.label }}</span>
                <div class="h-3 flex-1 overflow-hidden rounded-r bg-gray-100 dark:bg-gray-800">
                  <div class="h-full rounded-r-[4px]" style="background: var(--series-1)" :style="{ width: c.v + '%' }" />
                </div>
                <span class="mono w-12 text-right text-xs text-gray-600 dark:text-gray-400">{{ c.v.toFixed(1) }}</span>
              </div>
            </div>
          </div>

          <!-- 错误样例 -->
          <div v-if="can.testAccess && ds && run.status === 'succeeded' && isImageTask(task)" id="eval-errors" class="card scroll-mt-32 p-5">
            <h2 class="section-title mb-1">错误样例</h2>
            <p class="mb-4 text-xs text-gray-500">
              来自测试集，仅管理员可见<template v-if="run.errorSamples">（展示 {{ run.errorSamples.length }} 个真实误判样本）</template>
            </p>
            <template v-if="run.errorSamples">
              <p v-if="!run.errorSamples.length" class="text-sm text-emerald-600">测试集全部预测正确，无错误样例。</p>
              <div v-else class="grid grid-cols-2 gap-2.5 md:grid-cols-4">
                <div v-for="item in run.errorSamples" :key="item.fileName" class="overflow-hidden rounded-lg border border-gray-100 dark:border-gray-800">
                  <div class="relative bg-gray-100 dark:bg-gray-900">
                    <img :src="item.url" :alt="item.fileName" class="block aspect-[4/3] w-full object-cover" loading="lazy" />
                    <span class="pointer-events-none absolute top-1.5 left-1.5 rounded bg-gray-900/75 px-1.5 py-0.5 text-[11px] font-medium text-white">
                      真值：{{ item.groundTruth }}
                    </span>
                  </div>
                  <div class="space-y-0.5 px-2 py-1.5 text-[11px]">
                    <div class="mono truncate text-gray-500" :title="item.fileName">{{ item.fileName.replace('images/', '') }}</div>
                    <div class="flex items-center justify-between gap-1">
                      <span class="rounded bg-rose-100 px-1.5 py-0.5 font-medium text-rose-700 dark:bg-rose-900/40 dark:text-rose-300">
                        误判为 {{ item.predicted }}
                      </span>
                      <span class="mono text-gray-400">{{ (item.confidence * 100).toFixed(1) }}%</span>
                    </div>
                  </div>
                </div>
              </div>
            </template>
            <div v-else class="grid grid-cols-2 gap-2 md:grid-cols-4">
              <div v-for="i in 8" :key="i" class="overflow-hidden rounded-lg border border-gray-100 dark:border-gray-800">
                <SynthImage :seed="ds.previewSeed + 90000 + i * 13" :task="ds.task" :classes="ds.classes" annotate :width="240" :height="180" />
                <div class="flex items-center justify-between px-2 py-1 text-[11px]">
                  <span class="mono text-gray-500">test/{{ String(90000 + i * 13).padStart(6, '0') }}</span>
                  <span class="rounded bg-rose-100 px-1 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300">{{ errTypes[(i + run.id.length) % 4] }}</span>
                </div>
              </div>
            </div>
          </div>

          <!-- 日志 -->
          <div id="eval-logs" class="card scroll-mt-32 p-5">
            <div class="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 class="section-title flex items-center gap-2"><ScrollText class="size-4" />运行日志</h2>
              <button
                type="button"
                role="switch"
                :aria-checked="logWrap"
                class="inline-flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors"
                :class="
                  logWrap
                    ? 'border-brand-500/40 bg-brand-50 text-brand-700 dark:border-brand-500/40 dark:bg-brand-950/50 dark:text-brand-300'
                    : 'border-gray-200 bg-white text-gray-600 hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-300 dark:hover:bg-gray-800'
                "
                @click="logWrap = !logWrap"
              >
                <span>自动换行</span>
                <span
                  aria-hidden="true"
                  class="relative inline-flex h-4 w-7 shrink-0 items-center rounded-full transition-colors"
                  :class="logWrap ? 'bg-brand-600 dark:bg-brand-500' : 'bg-gray-200 dark:bg-gray-700'"
                >
                  <span
                    class="inline-block size-3 rounded-full bg-white shadow-xs transition-transform"
                    :class="logWrap ? 'translate-x-3.5' : 'translate-x-0.5'"
                  />
                </span>
              </button>
            </div>
            <pre class="scroll-thin max-h-72 overflow-auto rounded-lg bg-gray-900 p-3 text-xs leading-relaxed text-gray-100" :class="logWrap ? 'whitespace-pre-wrap break-all' : ''"><span v-for="(l, i) in run.logs" :key="i" class="block" :class="/error|失败|out of memory/i.test(l) ? 'text-rose-400' : l.startsWith('[evaluator]') ? 'text-emerald-300' : ''">{{ l }}</span></pre>
          </div>
        </div>

        <!-- 运行信息 -->
        <aside id="eval-repro" class="min-w-0 scroll-mt-32">
          <div class="card p-5">
            <h2 class="section-title mb-4">运行信息</h2>
            <div class="space-y-2 text-sm">
              <div class="flex justify-between gap-3"><span class="flex items-center gap-1 text-gray-500"><Clock class="size-3.5" />总耗时</span><span>{{ fmtDuration(run.durationSec) }}</span></div>
              <div class="flex justify-between gap-3"><span class="flex items-center gap-1 text-gray-500"><Gauge class="size-3.5" />{{ latencyLabel(task) }}</span><span>{{ run.latencyMs != null ? run.latencyMs + ' ms' : '—' }}</span></div>
              <div class="flex justify-between gap-3"><span class="flex items-center gap-1 text-gray-500"><Cpu class="size-3.5" />峰值显存</span><span :title="run.peakGpuMemGB == null ? '纯 CPU 运行或未测量' : undefined">{{ run.peakGpuMemGB != null ? run.peakGpuMemGB + ' GB' : run.hardware?.startsWith('CPU') ? '—（CPU 运行）' : '—' }}</span></div>
              <div class="flex justify-between gap-3"><span class="text-gray-500">开始</span><span>{{ run.startedAt ? fmtDate(run.startedAt) : '—' }}</span></div>
              <div class="flex justify-between gap-3"><span class="text-gray-500">结束</span><span>{{ run.finishedAt ? fmtDate(run.finishedAt) : '—' }}</span></div>
            </div>

            <dl class="mt-4 space-y-2.5 border-t border-gray-100 pt-4 text-sm dark:border-gray-800">
              <div><dt class="text-xs text-gray-500">镜像 digest</dt><dd><HashText :value="run.imageDigest ?? ''" :short="30" /></dd></div>
              <div><dt class="text-xs text-gray-500">权重哈希</dt><dd><HashText :value="run.weightsHash ?? ''" :short="30" /></dd></div>
              <div><dt class="text-xs text-gray-500">评测基准</dt><dd class="mono">{{ run.benchmarkId }}</dd></div>
              <div v-if="bench"><dt class="text-xs text-gray-500">测试集版本</dt><dd class="mono">{{ bench.datasetId }} · test@{{ bench.datasetVersion }}</dd></div>
              <div><dt class="text-xs text-gray-500">评测器版本</dt><dd class="mono">{{ bench?.evaluator }}@{{ run.evaluatorVersion }}</dd></div>
              <div><dt class="text-xs text-gray-500">硬件</dt><dd class="flex items-start gap-1"><Cpu class="mt-0.5 size-3.5 shrink-0 text-gray-400" />{{ run.hardware }}</dd></div>
            </dl>

            <details class="group mt-4 border-t border-gray-100 pt-4 dark:border-gray-800">
              <summary class="flex min-h-6 cursor-pointer list-none items-center justify-between py-1 text-sm font-medium text-gray-700 select-none hover:text-gray-900 dark:text-gray-300 dark:hover:text-white [&::-webkit-details-marker]:hidden">
                <span class="flex items-center gap-1.5"><FileJson class="size-4 text-gray-400" />运行参数</span>
                <ChevronDown class="size-4 text-gray-400 transition-transform group-open:rotate-180" />
              </summary>
              <pre class="scroll-thin mt-3 overflow-x-auto rounded-lg bg-gray-50 p-3 text-xs dark:bg-gray-800/60">{{ JSON.stringify(run.params, null, 2) }}</pre>
            </details>

            <div v-if="run.status === 'succeeded' && can.runEval" class="mt-4 border-t border-gray-100 pt-4 dark:border-gray-800">
              <button class="btn-default w-full" @click="downloadResult"><FileJson class="size-4" />下载评测结果 JSON</button>
            </div>
          </div>
        </aside>
      </div>
      </div>
    </div>
  </StateView>
</template>
