<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Download, Lock, Plus, Sparkles, Trash2, Trophy } from 'lucide-vue-next'
import { ApiError, createBenchmark, getStandard, listDatasets, listEvaluators } from '@/api'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { toast } from '@/stores/toast'
import { BUILTIN_TASKS, TASKS, latencyLabel } from '@/utils/meta'
import { PLANNED_STANDARDS } from '@/utils/plannedStandards'
import type { EvalStandard, MetricDef, StandardMetric } from '@/types'
import StateView from '@/components/ui/StateView.vue'
import FakeUpload from '@/components/ui/FakeUpload.vue'

const route = useRoute()
const router = useRouter()
const { can, user } = useSession()
const { data: dsList } = useAsync(() => listDatasets({ pageSize: 999 }))
const { data: evList } = useAsync(() => listEvaluators())

/** 性能指标：耗时按任务称为单图 / 单窗口 / 单样本 */
const perfMetrics = (task?: string): MetricDef[] => [
  { key: 'latency_ms', label: latencyLabel(task), higherIsBetter: false, unit: 'ms' },
  { key: 'peak_mem_gb', label: '峰值显存', higherIsBetter: false, unit: 'GB' },
]

/** 标准指标转为可勾选的基准指标 key（历史别名优先，兼容已有榜单） */
function stdMetricKey(sm: StandardMetric): string {
  const aliases = Object.keys(sm.aliases ?? {})
  return aliases.length ? aliases[0] : sm.key
}

function stdMetricToDef(sm: StandardMetric, primary: boolean): MetricDef {
  return {
    key: stdMetricKey(sm),
    label: sm.label.replace(/\{[^}]+\}/g, '1'),
    higherIsBetter: sm.higher_is_better,
    unit: sm.unit || undefined,
    primary: primary || undefined,
  }
}

const f = reactive({
  datasetId: (route.query.dataset as string) || '',
  datasetVersion: '',
  name: '',
  displayName: '',
  description: '',
  evaluatorKind: 'builtin' as 'builtin' | 'custom',
  evaluatorId: '',
  script: null as { name: string; size: number; file?: File } | null,
  /** 自定义评测器模式下的自由指标 */
  customMetrics: [{ key: 'score', label: '得分', higherIsBetter: true, primary: true }] as MetricDef[],
  /** 标准勾选模式下的已选指标 key、主指标、面板与参数 */
  checkedMetricKeys: [] as string[],
  stdPrimaryKey: '',
  enabledPanels: [] as string[],
  params: {} as Record<string, string | number | boolean>,
  perf: true,
})

const ds = computed(() => dsList.value?.items.find((d) => d.id === f.datasetId))
const matchedEvaluators = computed(() => (evList.value ?? []).filter((e) => !ds.value || e.task === ds.value.task))
const selectedEvaluator = computed(() => (evList.value ?? []).find((e) => e.id === f.evaluatorId))
const builtin = computed(() => !!ds.value && BUILTIN_TASKS.includes(ds.value.task))
const plannedOnly = computed(() => Boolean(ds.value && PLANNED_STANDARDS[ds.value.task]))

const currentStd = ref<EvalStandard | null>(null)
const useStandardMode = computed(() => Boolean(currentStd.value && f.evaluatorKind !== 'custom'))

watch(
  [ds, evList],
  async ([d]) => {
    if (!d) {
      currentStd.value = null
      return
    }
    f.datasetVersion = d.test?.versions[0].version ?? ''
    const firstReady = (evList.value ?? []).find((e) => e.task === d.task && e.status === 'ready')
    f.evaluatorId = firstReady ? firstReady.id : ''
    f.evaluatorKind = firstReady ? 'builtin' : BUILTIN_TASKS.includes(d.task) ? 'builtin' : 'custom'
    if (!f.name && d.test) f.name = `${d.name.split('-')[0]}-${d.test.versions[0].version.replace('.0', '')}`

    const std = await getStandard(d.task)
    currentStd.value = std
    if (std) {
      const keys = std.metrics.map(stdMetricKey)
      f.checkedMetricKeys = [...keys]
      const firstPrimary = std.metrics.find((m) => m.primary_ok) ?? std.metrics[0]
      f.stdPrimaryKey = firstPrimary ? stdMetricKey(firstPrimary) : ''
      f.enabledPanels = (std.panels ?? []).map((p) => p.id)
      const pInit: Record<string, string | number | boolean> = {}
      for (const p of std.params ?? []) pInit[p.key] = p.default
      f.params = pInit
    } else {
      f.checkedMetricKeys = []
      f.stdPrimaryKey = ''
      f.enabledPanels = []
      f.params = {}
    }
  },
  { immediate: true },
)

function toggleStdMetric(key: string) {
  const idx = f.checkedMetricKeys.indexOf(key)
  if (idx >= 0) {
    if (f.checkedMetricKeys.length <= 1) return toast('至少保留 1 个评测指标', 'info')
    f.checkedMetricKeys.splice(idx, 1)
    if (f.stdPrimaryKey === key && currentStd.value) {
      const nextPrimary = currentStd.value.metrics.find((m) => f.checkedMetricKeys.includes(stdMetricKey(m)) && m.primary_ok)
      f.stdPrimaryKey = nextPrimary ? stdMetricKey(nextPrimary) : f.checkedMetricKeys[0] ?? ''
    }
  } else {
    f.checkedMetricKeys.push(key)
  }
}

function togglePanel(id: string) {
  const idx = f.enabledPanels.indexOf(id)
  if (idx >= 0) f.enabledPanels.splice(idx, 1)
  else f.enabledPanels.push(id)
}

const resolvedMetrics = computed<MetricDef[]>(() => {
  if (useStandardMode.value && currentStd.value) {
    return currentStd.value.metrics
      .filter((sm) => f.checkedMetricKeys.includes(stdMetricKey(sm)))
      .map((sm) => stdMetricToDef(sm, stdMetricKey(sm) === f.stdPrimaryKey))
  }
  return f.customMetrics
})

const customPrimaryKey = computed({
  get: () => f.customMetrics.find((m) => m.primary)?.key ?? '',
  set: (k) => f.customMetrics.forEach((m) => (m.primary = m.key === k)),
})

const evaluator = computed(() =>
  selectedEvaluator.value
    ? { name: selectedEvaluator.value.id, version: selectedEvaluator.value.version }
    : f.evaluatorKind === 'builtin'
      ? {
          name: `builtin-${ds.value?.task === 'image-classification' ? 'classification' : ds.value?.task === 'image-dehazing' ? 'dehaze-psnr-ssim' : ds.value?.task === 'ocr' ? 'ocr-cer' : ds.value?.task === 'object-detection' ? 'coco-detection' : 'semantic-seg'}`,
          version: currentStd.value?.version ? `v${currentStd.value.version}` : 'v1.0.0',
        }
      : { name: `${user.value.orgId ?? 'Admin'}/custom-evaluator`, version: 'v0.1.0' },
)

const TITLE_MAX = 20
const DESC_MAX = 40
const valid = computed(() => {
  const hasPrimary = resolvedMetrics.value.some((m) => m.primary)
  const metricsOk = resolvedMetrics.value.length > 0 && hasPrimary && resolvedMetrics.value.every((m) => m.key && m.label)
  return Boolean(
    ds.value &&
      ds.value.test &&
      /^[a-z0-9][a-z0-9-]{1,48}$/.test(f.name) &&
      f.displayName.trim() &&
      f.displayName.trim().length <= TITLE_MAX &&
      f.description.trim().length <= DESC_MAX &&
      metricsOk &&
      (f.evaluatorKind === 'builtin' || f.script),
  )
})
const submitting = ref(false)

async function submit() {
  if (!valid.value || !ds.value) return
  submitting.value = true
  try {
    const b = await createBenchmark({
      name: f.name,
      displayName: f.displayName.trim(),
      description: f.description.trim(),
      task: ds.value.task,
      datasetId: f.datasetId,
      datasetVersion: f.datasetVersion,
      evaluator: evaluator.value.name,
      evaluatorVersion: evaluator.value.version,
      metrics: [...resolvedMetrics.value, ...(f.perf ? perfMetrics(ds.value?.task) : [])],
      enabledPanels: useStandardMode.value ? [...f.enabledPanels] : undefined,
      params: useStandardMode.value ? { ...f.params } : undefined,
      standardVersion: currentStd.value?.version ?? null,
      org: ds.value.org,
      evaluatorScript: f.evaluatorKind === 'custom' ? f.script?.file : undefined,
    })
    toast('评测基准已创建')
    router.push(`/benchmarks/${b.id}`)
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '创建失败', 'error')
  } finally {
    submitting.value = false
  }
}

function fillExample() {
  const readyDs = (dsList.value?.items ?? []).find((d) => d.test)
  if (!readyDs) return toast('请先上传一个包含测试集的数据集', 'error')
  const suffix = String(Date.now()).slice(-4)
  f.datasetId = readyDs.id
  f.datasetVersion = readyDs.test!.versions[0].version
  f.name = `${readyDs.name.slice(0, 24)}-bench-${suffix}`
  f.displayName = readyDs.name.slice(0, TITLE_MAX)
  f.description = ''
  toast('已一键填充评测基准示例，可直接提交创建')
}
</script>

<template>
  <div class="container-page max-w-3xl pt-8">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0 flex-1">
        <h1 class="flex items-center gap-2 text-2xl font-semibold text-gray-900 dark:text-white"><Trophy class="size-6 text-amber-500" />新建评测基准</h1>
        <p class="mt-1 text-sm text-gray-500">选择数据集后自动加载所属评测标准，勾选指标、主指标、可视化面板与参数即可完成配置。</p>
      </div>
      <button v-if="can.createBenchmark" type="button" class="btn-default shrink-0" @click="fillExample">
        <Sparkles class="size-4 text-amber-500" />一键填写示例基准
      </button>
    </div>

    <StateView v-if="!can.createBenchmark" :error="{ status: 403, message: '仅管理员可以创建评测基准' }" />
    <StateView v-else :loading="!dsList">
      <form class="card mt-6 space-y-5 p-6" @submit.prevent="submit">
        <div class="grid gap-4 sm:grid-cols-[1fr_140px]">
          <div>
            <label class="label" for="b-ds">数据集</label>
            <select id="b-ds" v-model="f.datasetId" class="input" required>
              <option value="" disabled>选择数据集…</option>
              <option v-for="d in dsList?.items" :key="d.id" :value="d.id" :disabled="!d.test">
                {{ d.id }}（{{ TASKS[d.task].label }}）{{ d.test ? '' : ' · 未上传测试集' }}
              </option>
            </select>
          </div>
          <div>
            <label class="label" for="b-dv">测试集版本</label>
            <select id="b-dv" v-model="f.datasetVersion" class="input" :disabled="!ds">
              <option v-for="v in ds?.test?.versions" :key="v.version">{{ v.version }}</option>
            </select>
          </div>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label class="label" for="b-name">基准 ID</label>
            <input id="b-name" v-model.trim="f.name" class="input mono" />
          </div>
          <div>
            <label class="label" for="b-dn">显示名称</label>
            <input id="b-dn" v-model="f.displayName" class="input" :maxlength="TITLE_MAX" placeholder="如：猫狗识别、场站功率预测" />
            <p class="hint">最多 {{ TITLE_MAX }} 字（{{ f.displayName.trim().length }}/{{ TITLE_MAX }}）</p>
          </div>
        </div>

        <div>
          <label class="label" for="b-desc">一句话说明 <span class="font-normal text-gray-400">（可选）</span></label>
          <input id="b-desc" v-model="f.description" class="input" :maxlength="DESC_MAX" placeholder="如：4,993 张测试样本" />
        </div>

        <div v-if="ds">
          <span class="label">评测标准与评测器</span>
          <div v-if="currentStd" class="mb-2.5 rounded-lg border border-brand-100 bg-brand-50/40 px-3 py-2 text-xs dark:border-brand-900/50 dark:bg-brand-950/30">
            <span class="font-medium text-gray-900 dark:text-white">{{ currentStd.title }}</span>
            <span class="mono ml-1.5 text-gray-500">v{{ currentStd.version }}</span>
            <p class="mt-0.5 text-gray-600 dark:text-gray-400">{{ currentStd.summary }}</p>
          </div>

          <select v-if="matchedEvaluators.length" v-model="f.evaluatorId" class="input mb-2" aria-label="选择已配置的评测器">
            <option v-for="e in matchedEvaluators" :key="e.id" :value="e.id" :disabled="e.status !== 'ready'">
              {{ e.name }}（{{ e.id }}@{{ e.version }}）{{ e.status === 'ready' ? '' : e.status === 'uninitialized' ? ' · 待初始化' : ' · 已停用' }}
            </option>
          </select>

          <div v-if="!selectedEvaluator" class="grid gap-2 sm:grid-cols-2">
            <label class="flex cursor-pointer gap-2 rounded-lg border p-3 text-sm" :class="[f.evaluatorKind === 'builtin' ? 'border-brand-500 ring-2 ring-brand-500/20' : 'border-gray-200 dark:border-gray-700', !builtin ? 'cursor-not-allowed opacity-50' : '']">
              <input v-model="f.evaluatorKind" type="radio" value="builtin" :disabled="!builtin" class="mt-0.5 accent-brand-600" />
              <span><span class="block font-medium">标准内置评测器</span><span class="text-xs text-gray-500">按评测标准目录勾选指标与面板</span></span>
            </label>
            <label class="flex cursor-pointer gap-2 rounded-lg border p-3 text-sm" :class="f.evaluatorKind === 'custom' ? 'border-brand-500 ring-2 ring-brand-500/20' : 'border-gray-200 dark:border-gray-700'">
              <input v-model="f.evaluatorKind" type="radio" value="custom" class="mt-0.5 accent-brand-600" />
              <span><span class="block font-medium">自定义评测器</span><span class="text-xs text-gray-500">上传遵守 S6 契约的 evaluator.py</span></span>
            </label>
          </div>

          <div v-if="!selectedEvaluator && f.evaluatorKind === 'custom'" class="mt-3 space-y-2">
            <div class="flex items-center justify-between text-xs">
              <span class="text-gray-500">支持声明 <code class="mono">METRICS</code> / <code class="mono">PANELS</code> 并实现 <code class="mono">evaluate()</code></span>
              <a href="/real-api/templates/evaluator" class="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-400">
                <Download class="size-3.5" />下载 evaluator.py 模板
              </a>
            </div>
            <FakeUpload v-model="f.script" accept=".py" label="上传自定义评测器脚本 (evaluator.py)" hint="上传时将执行导入、声明与样例冒烟三项检查" />
          </div>
          <p v-if="plannedOnly && !(f.evaluatorKind === 'custom' && f.script)" class="mt-1.5 text-xs text-amber-700 dark:text-amber-300">
            {{ TASKS[ds.task].label }}目前采用规划标准，未上传自定义脚本时将以演示模式计算。
          </p>
        </div>

        <!-- S4：标准勾选式指标配置（替代手填 key） -->
        <div v-if="ds && useStandardMode && currentStd" class="space-y-4">
          <div>
            <div class="mb-2 flex items-center justify-between">
              <span class="label mb-0">评测指标（从标准目录勾选）</span>
              <span class="text-xs text-gray-400">已有成绩后自动冻结</span>
            </div>
            <div class="divide-y divide-gray-100 rounded-lg border border-gray-200 dark:divide-gray-800 dark:border-gray-700">
              <div
                v-for="sm in currentStd.metrics"
                :key="stdMetricKey(sm)"
                class="flex items-start gap-3 px-3 py-2.5 text-sm"
              >
                <input
                  type="checkbox"
                  class="mt-0.5 size-4 accent-brand-600"
                  :checked="f.checkedMetricKeys.includes(stdMetricKey(sm))"
                  @change="toggleStdMetric(stdMetricKey(sm))"
                />
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <span class="font-medium text-gray-900 dark:text-white">{{ sm.label }}</span>
                    <code class="mono text-[11px] text-gray-400">{{ stdMetricKey(sm) }}</code>
                    <span class="chip text-[10px]">{{ sm.higher_is_better ? '越高越好' : '越低越好' }}{{ sm.unit ? ` · ${sm.unit}` : '' }}</span>
                    <span v-if="sm.requires_output" class="chip text-[10px]">需输出 {{ sm.requires_output }}</span>
                  </div>
                  <p v-if="sm.desc" class="mt-0.5 text-xs text-gray-500">{{ sm.desc }}</p>
                </div>
                <label
                  v-if="sm.primary_ok && f.checkedMetricKeys.includes(stdMetricKey(sm))"
                  class="inline-flex shrink-0 cursor-pointer items-center gap-1 text-xs text-amber-700 dark:text-amber-300"
                >
                  <input v-model="f.stdPrimaryKey" type="radio" :value="stdMetricKey(sm)" class="accent-amber-500" />
                  主指标
                </label>
              </div>
            </div>
          </div>

          <!-- 可视化面板勾选 -->
          <div v-if="currentStd.panels?.length">
            <div class="mb-2 flex items-center justify-between">
              <span class="label mb-0">可视化面板</span>
              <span class="text-xs text-gray-400">不影响排名，后续可随时调整</span>
            </div>
            <div class="grid gap-2 sm:grid-cols-2">
              <label
                v-for="p in currentStd.panels"
                :key="p.id"
                class="flex cursor-pointer items-start gap-2 rounded-lg border border-gray-200 p-2.5 text-xs hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800/40"
              >
                <input
                  type="checkbox"
                  class="mt-0.5 size-3.5 accent-brand-600"
                  :checked="f.enabledPanels.includes(p.id)"
                  @change="togglePanel(p.id)"
                />
                <span class="min-w-0 flex-1">
                  <span class="flex items-center gap-1.5 font-medium text-gray-800 dark:text-gray-200">
                    <span class="truncate">{{ p.title }}</span>
                    <span v-if="p.exposes_test_data" class="inline-flex shrink-0 items-center gap-0.5 rounded bg-amber-50 px-1 py-0.2 text-[10px] text-amber-700 dark:bg-amber-950/60 dark:text-amber-300">
                      <Lock class="size-2.5" />厂商不可见
                    </span>
                  </span>
                  <span v-if="p.desc" class="mt-0.5 block text-[11px] text-gray-500">{{ p.desc }}</span>
                </span>
              </label>
            </div>
          </div>

          <!-- 评测参数配置 -->
          <div v-if="currentStd.params?.length">
            <span class="label">评测参数</span>
            <div class="grid gap-3 sm:grid-cols-2">
              <div v-for="p in currentStd.params" :key="p.key" class="rounded-lg border border-gray-200 p-3 dark:border-gray-700">
                <label class="text-xs font-medium text-gray-800 dark:text-gray-200" :for="`sp-${p.key}`">{{ p.label }}</label>
                <select v-if="p.choices?.length" :id="`sp-${p.key}`" v-model="f.params[p.key]" class="input mt-1">
                  <option v-for="c in p.choices" :key="String(c)" :value="c">{{ c }}</option>
                </select>
                <input
                  v-else-if="p.type === 'int' || p.type === 'float'"
                  :id="`sp-${p.key}`"
                  v-model.number="f.params[p.key]"
                  type="number"
                  :step="p.type === 'int' ? 1 : 'any'"
                  :min="p.min ?? undefined"
                  :max="p.max ?? undefined"
                  class="input mono mt-1"
                />
                <input v-else :id="`sp-${p.key}`" v-model="f.params[p.key]" class="input mt-1" />
                <p v-if="p.desc" class="mt-1 text-[11px] text-gray-500">{{ p.desc }}</p>
              </div>
            </div>
          </div>
        </div>

        <!-- 自定义评测器：保留自由指标编辑 -->
        <div v-else-if="ds">
          <div class="mb-2 flex items-center justify-between">
            <span class="label mb-0">自定义指标配置</span>
            <button type="button" class="btn-ghost text-xs" @click="f.customMetrics.push({ key: '', label: '', higherIsBetter: true })"><Plus class="size-3.5" />添加指标</button>
          </div>
          <div class="overflow-x-auto rounded-lg border border-gray-200 dark:border-gray-700">
            <table class="table-base">
              <thead><tr><th>主指标</th><th>键</th><th>名称</th><th>单位</th><th>方向</th><th></th></tr></thead>
              <tbody>
                <tr v-for="(m, i) in f.customMetrics" :key="i">
                  <td><input v-model="customPrimaryKey" type="radio" :value="m.key" class="accent-amber-500" /></td>
                  <td><input v-model.trim="m.key" class="input mono py-1" /></td>
                  <td><input v-model="m.label" class="input py-1" /></td>
                  <td><input v-model="m.unit" class="input w-16 py-1" /></td>
                  <td>
                    <select v-model="m.higherIsBetter" class="input py-1">
                      <option :value="true">越高越好</option>
                      <option :value="false">越低越好</option>
                    </select>
                  </td>
                  <td><button v-if="f.customMetrics.length > 1" type="button" class="btn-ghost px-1.5" @click="f.customMetrics.splice(i, 1)"><Trash2 class="size-3.5 text-gray-400" /></button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <label v-if="ds" class="flex items-center gap-2 text-sm text-gray-700 dark:text-gray-300">
          <input v-model="f.perf" type="checkbox" class="size-4 accent-brand-600" />
          同时记录平台性能指标（{{ latencyLabel(ds.task) }}、峰值显存）
        </label>

        <div class="flex justify-end gap-2 border-t border-gray-100 pt-4 dark:border-gray-800">
          <button type="button" class="btn-default" @click="router.back()">取消</button>
          <button type="submit" class="btn-primary" :disabled="!valid || submitting">{{ submitting ? '创建中…' : '创建评测基准' }}</button>
        </div>
      </form>
    </StateView>
  </div>
</template>
