<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { CircleAlert, CircleCheck, FlaskConical, Lock } from 'lucide-vue-next'
import { ApiError, createEval, listAlgorithms, listBenchmarks } from '@/api'
import type { EvalRun } from '@/types'
import { useAsync } from '@/utils/useAsync'
import { TASKS } from '@/utils/meta'
import { algoFullLabel } from '@/utils/display'
import { toast } from '@/stores/toast'
import Modal from '@/components/ui/Modal.vue'
import TaskBadge from '@/components/ui/TaskBadge.vue'

const open = defineModel<boolean>('open', { required: true })
const props = defineProps<{
  initialBenchId?: string
  initialAlgoId?: string
  initialVersion?: string
  /** 提交后是否直接跳转到评测详情页；默认 false（留在当前页观察实时进度） */
  navigateOnSubmit?: boolean
}>()
const emit = defineEmits<{
  submitted: [run: EvalRun]
}>()

const router = useRouter()
const { data: algos, reload: reloadAlgos } = useAsync(() => listAlgorithms({ pageSize: 999 }))
const { data: benches, reload: reloadBenches } = useAsync(() => listBenchmarks())

const form = reactive({
  bench: '',
  algo: '',
  version: '',
  batch: 16,
  fp16: true,
  seed: 42,
})
const submitting = ref(false)
const openDetailAfter = ref(Boolean(props.navigateOnSubmit))

const isUniversal = (id?: string) => id === 'Admin/random'
const bench = computed(() => benches.value?.find((b) => b.id === form.bench))
const algo = computed(() => algos.value?.items.find((a) => a.id === form.algo))
const versions = computed(() => algo.value?.versions ?? [])
const ver = computed(() => versions.value.find((v) => v.version === form.version))

const benchOptions = computed(() =>
  (benches.value ?? []).filter((b) => !algo.value || isUniversal(algo.value.id) || b.task === algo.value.task),
)
const algoOptions = computed(() =>
  (algos.value?.items ?? []).filter((a) => !bench.value || isUniversal(a.id) || a.task === bench.value.task),
)

watch(open, (val) => {
  if (!val) return
  void reloadAlgos()
  void reloadBenches()
  form.bench = props.initialBenchId ?? ''
  form.algo = props.initialAlgoId ?? ''
  form.version = props.initialVersion ?? ''
  openDetailAfter.value = Boolean(props.navigateOnSubmit)
  // 若预选了基准但未选算法，自动选中第一个兼容的就绪算法
  if (form.bench && !form.algo) {
    const match = algoOptions.value.find((a) => a.versions.some((v) => v.status === 'ready'))
    if (match) form.algo = match.id
  }
  if (form.algo && !form.version) {
    form.version = versions.value.find((v) => v.status === 'ready')?.version ?? ''
  }
})

watch(
  () => form.algo,
  () => {
    if (!versions.value.some((v) => v.version === form.version)) {
      form.version = versions.value.find((v) => v.status === 'ready')?.version ?? ''
    }
    if (bench.value && algo.value && !isUniversal(algo.value.id) && bench.value.task !== algo.value.task) {
      form.bench = ''
    }
  },
)

watch(
  () => form.bench,
  () => {
    if (bench.value && algo.value && !isUniversal(algo.value.id) && bench.value.task !== algo.value.task) {
      form.algo = ''
      form.version = ''
    }
  },
)

const checks = computed(() => {
  const out: { ok: boolean; text: string }[] = []
  if (ver.value) {
    out.push({
      ok: ver.value.status === 'ready',
      text: ver.value.status === 'ready' ? `版本 ${ver.value.version} 就绪，可执行评测` : `版本 ${ver.value.version} 不可用（${ver.value.status}）`,
    })
  }
  if (algo.value && bench.value) {
    const ok = isUniversal(algo.value.id) || algo.value.task === bench.value.task
    out.push({
      ok,
      text: isUniversal(algo.value.id) ? '通用随机基线，兼容任意评测基准' : ok ? '任务类型匹配' : '任务类型不匹配',
    })
  }
  return out
})

const ready = computed(() => Boolean(form.algo && form.version && form.bench && checks.value.every((c) => c.ok)))

async function submit() {
  if (!ready.value) return
  submitting.value = true
  try {
    const run = await createEval({
      algorithmId: form.algo,
      algoVersion: form.version,
      benchmarkId: form.bench,
      params: { batch_size: form.batch, fp16: form.fp16, seed: form.seed },
    })
    toast(`评测任务 ${run.id} 已提交，正在演示评测…`)
    open.value = false
    emit('submitted', run)
    if (openDetailAfter.value) {
      router.push(`/evals/${run.id}`)
    }
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '提交失败', 'error')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <Modal v-model:open="open" title="发起评测" description="选择评测基准与算法版本，快速执行前端演示评测并自动更新排行榜。" width="max-w-xl">
    <form id="quick-eval-form" class="space-y-4" @submit.prevent="submit">
      <div>
        <label class="label" for="qe-bench">评测基准</label>
        <select id="qe-bench" v-model="form.bench" class="input" required>
          <option value="" disabled>选择评测基准…</option>
          <option v-for="b in benchOptions" :key="b.id" :value="b.id">{{ b.displayName }}（{{ TASKS[b.task].label }}）</option>
        </select>
        <div v-if="bench" class="mt-2 flex flex-wrap items-center gap-1.5 rounded-lg bg-gray-50 p-2 text-xs dark:bg-gray-800/60">
          <TaskBadge :task="bench.task" />
          <span class="chip mono">{{ bench.datasetId }} · test@{{ bench.datasetVersion }}</span>
          <span class="chip mono">{{ bench.evaluator }}@{{ bench.evaluatorVersion }}</span>
          <span class="chip"><Lock class="size-3" />GT 仅平台可见</span>
        </div>
      </div>

      <div class="grid gap-3 sm:grid-cols-[1fr_140px]">
        <div>
          <label class="label" for="qe-algo">算法</label>
          <select id="qe-algo" v-model="form.algo" class="input" required>
            <option value="" disabled>选择算法…</option>
            <option v-for="a in algoOptions" :key="a.id" :value="a.id">{{ algoFullLabel(a) }}（{{ TASKS[a.task].label }}）</option>
          </select>
        </div>
        <div>
          <label class="label" for="qe-ver">版本</label>
          <select id="qe-ver" v-model="form.version" class="input" :disabled="!algo" required>
            <option v-for="v in versions" :key="v.version" :value="v.version" :disabled="v.status !== 'ready'">
              {{ v.version }}{{ v.status !== 'ready' ? '（不可用）' : '' }}
            </option>
          </select>
        </div>
      </div>

      <fieldset class="grid gap-3 sm:grid-cols-3">
        <legend class="label mb-1.5">演示运行参数</legend>
        <div>
          <label class="hint mt-0 mb-1 block" for="qe-batch">batch_size</label>
          <input id="qe-batch" v-model.number="form.batch" type="number" min="1" max="256" class="input" />
        </div>
        <div>
          <label class="hint mt-0 mb-1 block" for="qe-seed">seed</label>
          <input id="qe-seed" v-model.number="form.seed" type="number" class="input" />
        </div>
        <label class="flex items-center gap-2 self-end pb-2 text-sm">
          <input v-model="form.fp16" type="checkbox" class="size-4 accent-brand-600" />FP16 推理
        </label>
      </fieldset>

      <div v-if="checks.length" class="space-y-1 rounded-lg border border-gray-100 p-2.5 dark:border-gray-800">
        <p class="text-[11px] font-medium text-gray-500">提交前检查</p>
        <p v-for="c in checks" :key="c.text" class="flex items-center gap-1.5 text-xs" :class="c.ok ? 'text-gray-700 dark:text-gray-300' : 'text-rose-600'">
          <CircleCheck v-if="c.ok" class="size-3.5 shrink-0 text-emerald-500" />
          <CircleAlert v-else class="size-3.5 shrink-0" />
          {{ c.text }}
        </p>
      </div>

      <label class="flex items-center gap-2 text-xs text-gray-500">
        <input v-model="openDetailAfter" type="checkbox" class="size-3.5 accent-brand-600" />
        提交后立即跳转到评测详情页
      </label>
    </form>

    <template #footer>
      <button type="button" class="btn-default" @click="open = false">取消</button>
      <button type="submit" form="quick-eval-form" class="btn-primary" :disabled="!ready || submitting">
        <FlaskConical class="size-4" />
        {{ submitting ? '提交中…' : '开始评测' }}
      </button>
    </template>
  </Modal>
</template>
