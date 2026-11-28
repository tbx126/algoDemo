<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Download, Plus, Sparkles, Trash2, Trophy } from 'lucide-vue-next'
import { ApiError, createBenchmark, listDatasets, listEvaluators } from '@/api'
import { useAsync } from '@/utils/useAsync'
import { useSession } from '@/stores/session'
import { toast } from '@/stores/toast'
import { BUILTIN_TASKS, TASKS, latencyLabel } from '@/utils/meta'
import { STD_SERIES_EVALUATORS } from '@/mock/evaluators'
import { PLANNED_STANDARDS } from '@/utils/plannedStandards'
import type { MetricDef } from '@/types'
import StateView from '@/components/ui/StateView.vue'
import FakeUpload from '@/components/ui/FakeUpload.vue'

const route = useRoute()
const router = useRouter()
const { can, user } = useSession()
const { data: dsList } = useAsync(() => listDatasets({ pageSize: 999 }))
const { data: evList } = useAsync(() => listEvaluators())

const PRESETS: Record<string, MetricDef[]> = {
  // 未接入真实评测器的任务：按前端规划标准预填指标（见 src/utils/plannedStandards.ts）
  ...Object.fromEntries(
    Object.entries(PLANNED_STANDARDS).map(([task, s]) => [
      task,
      s!.metrics.map((m) => ({ key: m.key, label: m.label, higherIsBetter: m.higher_is_better, unit: m.unit, primary: m.primary_ok || undefined })),
    ]),
  ),
  ...Object.fromEntries(STD_SERIES_EVALUATORS.map((e) => [e.task, e.supportedMetrics.map((m) => ({ ...m }))])),
  'image-classification': [
    { key: 'top1', label: '准确率', higherIsBetter: true, unit: '%', primary: true },
    { key: 'f1', label: 'Macro-F1', higherIsBetter: true, unit: '%' },
    { key: 'precision', label: '精确率', higherIsBetter: true, unit: '%' },
    { key: 'recall', label: '召回率', higherIsBetter: true, unit: '%' },
  ],
  'image-dehazing': [
    { key: 'psnr', label: 'PSNR', higherIsBetter: true, unit: 'dB', primary: true },
    { key: 'ssim', label: 'SSIM', higherIsBetter: true, unit: '' },
  ],
  'object-detection': [
    { key: 'map', label: 'mAP', higherIsBetter: true, unit: '%', primary: true },
    { key: 'map50', label: 'mAP@50', higherIsBetter: true, unit: '%' },
    { key: 'map_small', label: 'mAP-S', higherIsBetter: true, unit: '%' },
  ],
  'semantic-segmentation': [
    { key: 'miou', label: 'mIoU', higherIsBetter: true, unit: '%', primary: true },
    { key: 'pixel_acc', label: '像素准确率', higherIsBetter: true, unit: '%' },
  ],
  ocr: [
    { key: 'char_acc', label: '字符准确率', higherIsBetter: true, unit: '%', primary: true },
    { key: 'exact_acc', label: '整行准确率', higherIsBetter: true, unit: '%' },
    { key: 'cer', label: '字符错误率 CER', higherIsBetter: false, unit: '%' },
  ],
}
/** 性能指标：耗时按任务称为单图 / 单窗口 / 单样本 */
const perfMetrics = (task?: string): MetricDef[] => [
  { key: 'latency_ms', label: latencyLabel(task), higherIsBetter: false, unit: 'ms' },
  { key: 'peak_mem_gb', label: '峰值显存', higherIsBetter: false, unit: 'GB' },
]

const f = reactive({
  datasetId: (route.query.dataset as string) || '',
  datasetVersion: '',
  name: '',
  displayName: '',
  description: '',
  evaluatorKind: 'builtin' as 'builtin' | 'custom',
  evaluatorId: '',
  script: null as { name: string; size: number; file?: File } | null,
  metrics: [] as MetricDef[],
  perf: true,
})
const ds = computed(() => dsList.value?.items.find((d) => d.id === f.datasetId))
const matchedEvaluators = computed(() => (evList.value ?? []).filter((e) => !ds.value || e.task === ds.value.task))
const plannedStd = computed(() => (ds.value ? (PLANNED_STANDARDS[ds.value.task] ?? null) : null))
const selectedEvaluator = computed(() => (evList.value ?? []).find((e) => e.id === f.evaluatorId))
const builtin = computed(() => !!ds.value && BUILTIN_TASKS.includes(ds.value.task))
watch(
  [ds, evList],
  ([d]) => {
    if (!d) return
    f.datasetVersion = d.test?.versions[0].version ?? ''
    const firstReady = (evList.value ?? []).find((e) => e.task === d.task && e.status === 'ready')
    if (firstReady && !f.evaluatorId) f.evaluatorId = firstReady.id
    f.evaluatorKind = firstReady ? 'builtin' : BUILTIN_TASKS.includes(d.task) ? 'builtin' : 'custom'
    f.metrics = JSON.parse(JSON.stringify(firstReady?.supportedMetrics ?? PRESETS[d.task] ?? [{ key: 'score', label: '得分', higherIsBetter: true, primary: true }]))
    if (!f.name && d.test) f.name = `${d.name.split('-')[0]}-${d.test.versions[0].version.replace('.0', '')}`
  },
  { immediate: true },
)
watch(selectedEvaluator, (ev) => {
  if (ev) f.metrics = JSON.parse(JSON.stringify(ev.supportedMetrics))
})
const evaluator = computed(() =>
  selectedEvaluator.value
    ? { name: selectedEvaluator.value.id, version: selectedEvaluator.value.version }
    : f.evaluatorKind === 'builtin'
      ? {
          name: `builtin-${ds.value?.task === 'image-classification' ? 'classification' : ds.value?.task === 'image-dehazing' ? 'dehaze-psnr-ssim' : ds.value?.task === 'ocr' ? 'ocr-cer' : ds.value?.task === 'object-detection' ? 'coco-detection' : 'semantic-seg'}`,
          version: 'v2.0.1',
        }
      : { name: `${user.value.orgId ?? 'Admin'}/custom-evaluator`, version: 'v0.1.0' },
)
const primaryKey = computed({
  get: () => f.metrics.find((m) => m.primary)?.key ?? '',
  set: (k) => f.metrics.forEach((m) => (m.primary = m.key === k)),
})
/** 卡片标题与说明保持简短：标题不必带「评测基准」字样，说明一句话、可不填 */
const TITLE_MAX = 20
const DESC_MAX = 40
const valid = computed(() => ds.value && !!ds.value.test && /^[a-z0-9][a-z0-9-]{1,48}$/.test(f.name) && f.displayName.trim() && f.displayName.trim().length <= TITLE_MAX && f.description.trim().length <= DESC_MAX && f.metrics.length && primaryKey.value && f.metrics.every((m) => m.key && m.label) && (f.evaluatorKind === 'builtin' || f.script))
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
      metrics: [...f.metrics, ...(f.perf ? perfMetrics(ds.value?.task) : [])],
      org: ds.value.org,
      evaluatorScript: f.evaluatorKind === 'custom' ? f.script?.file : undefined,
    })
    toast('评测基准已创建（可直接发起真实评测）')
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
        <p class="mt-1 text-sm text-gray-500">绑定一个真实数据集测试集版本 + 内置/自定义评测器 + 指标配置。创建后即可立即对任意同任务算法发起真实评测。</p>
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
              <option v-for="d in dsList?.items" :key="d.id" :value="d.id" :disabled="!d.test">{{ d.id }}（{{ TASKS[d.task].label }}）{{ d.test ? '' : ' · 未上传测试集' }}</option>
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
            <input id="b-dn" v-model="f.displayName" class="input" :maxlength="TITLE_MAX" placeholder="如：猫狗识别、场站功率预测" aria-describedby="b-dn-hint" />
            <p id="b-dn-hint" class="hint">简短即可，不必写「评测基准」；最多 {{ TITLE_MAX }} 字（{{ f.displayName.trim().length }}/{{ TITLE_MAX }}）</p>
          </div>
        </div>
        <div>
          <label class="label" for="b-desc">一句话说明 <span class="font-normal text-gray-400">（可选）</span></label>
          <input id="b-desc" v-model="f.description" class="input" :maxlength="DESC_MAX" placeholder="如：4,993 张真实猫狗照片" aria-describedby="b-desc-hint" />
          <p id="b-desc-hint" class="hint">显示在评测基准卡片上；不填则显示数据集名称。数据集、评测器和指标口径会自动展示在基准详情页，不用写进说明</p>
        </div>

        <div v-if="ds">
          <span class="label">评测器</span>
          <select v-if="matchedEvaluators.length" v-model="f.evaluatorId" class="input mb-2" aria-label="选择已配置的评测器">
            <option v-for="e in matchedEvaluators" :key="e.id" :value="e.id" :disabled="e.status !== 'ready'">
              {{ e.name }}（{{ e.id }}@{{ e.version }}）{{ e.status === 'ready' ? '' : e.status === 'uninitialized' ? ' · 待初始化' : ' · 已停用' }}
            </option>
          </select>
          <div v-if="!selectedEvaluator" class="grid gap-2 sm:grid-cols-2">
            <label class="flex cursor-pointer gap-2 rounded-lg border p-3 text-sm" :class="[f.evaluatorKind === 'builtin' ? 'border-brand-500 ring-2 ring-brand-500/20' : 'border-gray-200 dark:border-gray-700', !builtin ? 'cursor-not-allowed opacity-50' : '']">
              <input v-model="f.evaluatorKind" type="radio" value="builtin" :disabled="!builtin" class="mt-0.5 accent-brand-600" />
              <span><span class="block font-medium">内置评测器</span><span class="text-xs text-gray-500">{{ builtin ? '分类 / 检测 / 分割，统一输出格式' : '该任务类型暂无内置评测器' }}</span></span>
            </label>
            <label class="flex cursor-pointer gap-2 rounded-lg border p-3 text-sm" :class="f.evaluatorKind === 'custom' ? 'border-brand-500 ring-2 ring-brand-500/20' : 'border-gray-200 dark:border-gray-700'">
              <input v-model="f.evaluatorKind" type="radio" value="custom" class="mt-0.5 accent-brand-600" />
              <span><span class="block font-medium">自定义评测器</span><span class="text-xs text-gray-500">上传评测脚本，在隔离容器中运行</span></span>
            </label>
          </div>
          <div v-if="!selectedEvaluator && f.evaluatorKind === 'custom'" class="mt-3 space-y-2">
            <div class="flex items-center justify-between text-xs">
              <span class="text-gray-500">需实现 <code class="mono">evaluate(predictions, ground_truth) -&gt; dict</code></span>
              <a href="/real-api/templates/evaluator" class="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-400">
                <Download class="size-3.5" />下载 evaluator.py 模板
              </a>
            </div>
            <FakeUpload v-model="f.script" accept=".py" label="上传自定义评测器脚本 (evaluator.py)" hint="上传后由后端真实加载执行评测" />
          </div>
          <p class="hint">将使用 <code class="mono">{{ evaluator.name }}@{{ evaluator.version }}</code></p>
          <p v-if="plannedStd && !(f.evaluatorKind === 'custom' && f.script)" class="mt-1.5 text-xs text-amber-700 dark:text-amber-300">
            {{ TASKS[ds.task].label }}的内置评测器尚未接入真实后端：上传自定义评测器脚本时由后端真实执行，否则评测结果为前端模拟。指标按规划标准预填，口径见基准的「评测规则」页。
          </p>
        </div>

        <div v-if="ds">
          <div class="mb-2 flex items-center justify-between">
            <span class="label mb-0">指标配置</span>
            <button type="button" class="btn-ghost text-xs" @click="f.metrics.push({ key: '', label: '', higherIsBetter: true })"><Plus class="size-3.5" />添加指标</button>
          </div>
          <div class="overflow-x-auto rounded-lg border border-gray-200 dark:border-gray-700">
            <table class="table-base">
              <thead><tr><th>主指标</th><th>键</th><th>名称</th><th>单位</th><th>方向</th><th></th></tr></thead>
              <tbody>
                <tr v-for="(m, i) in f.metrics" :key="i">
                  <td><input v-model="primaryKey" type="radio" :value="m.key" class="accent-amber-500" :aria-label="`设 ${m.label} 为主指标`" /></td>
                  <td><input v-model.trim="m.key" class="input mono py-1" aria-label="指标键" /></td>
                  <td><input v-model="m.label" class="input py-1" aria-label="指标名称" /></td>
                  <td><input v-model="m.unit" class="input w-16 py-1" aria-label="单位" /></td>
                  <td>
                    <select v-model="m.higherIsBetter" class="input py-1" aria-label="方向">
                      <option :value="true">越高越好</option>
                      <option :value="false">越低越好</option>
                    </select>
                  </td>
                  <td><button type="button" class="btn-ghost px-1.5" aria-label="删除指标" @click="f.metrics.splice(i, 1)"><Trash2 class="size-3.5" /></button></td>
                </tr>
              </tbody>
            </table>
          </div>
          <label class="mt-3 flex items-center gap-2 text-sm"><input v-model="f.perf" type="checkbox" class="size-4 accent-brand-600" />同时记录{{ latencyLabel(ds?.task) }}与峰值显存</label>
        </div>

        <div class="flex justify-end gap-2 border-t border-gray-100 pt-4 dark:border-gray-800">
          <button type="button" class="btn-default" @click="router.back()">取消</button>
          <button type="submit" class="btn-brand" :disabled="!valid || submitting">{{ submitting ? '创建中…' : '创建评测基准' }}</button>
        </div>
      </form>
    </StateView>
  </div>
</template>
