import { computed, reactive, ref, watch } from 'vue'
import { createEval, useEvaluationData } from '@/api'

interface Selection {
  algo?: string
  bench?: string
  version?: string
}

export function useEvalForm(initial: Selection = {}) {
  const { algorithms, benchmarks } = useEvaluationData()
  const form = reactive({
    algo: initial.algo ?? '',
    bench: initial.bench ?? '',
    version: initial.version ?? '',
    batch: 16,
    fp16: true,
    seed: 42,
  })
  const submitting = ref(false)
  const algo = computed(() => algorithms.value.find((a) => a.id === form.algo))
  const bench = computed(() => benchmarks.value.find((b) => b.id === form.bench))
  const versions = computed(() => algo.value?.versions ?? [])
  const ver = computed(() => versions.value.find((v) => v.version === form.version))
  const defaultVersion = computed(() => versions.value.find((v) => v.status === 'ready')?.version ?? '')
  const universal = computed(() => algo.value?.id === 'Admin/random')
  const compatible = computed(() => universal.value || algo.value?.task === bench.value?.task)
  const benchOptions = computed(() => benchmarks.value.filter((b) => !algo.value || universal.value || b.task === algo.value.task))
  const algoOptions = computed(() => algorithms.value.filter((a) => !bench.value || a.id === 'Admin/random' || a.task === bench.value.task))

  if (form.algo && !form.version) form.version = defaultVersion.value
  watch(() => form.algo, () => {
    if (!ver.value) form.version = defaultVersion.value
    if (bench.value && algo.value && !compatible.value) form.bench = ''
  })

  async function submitEval() {
    submitting.value = true
    try {
      return await createEval({
        algorithmId: form.algo,
        algoVersion: form.version,
        benchmarkId: form.bench,
        params: { batch_size: form.batch, fp16: form.fp16, seed: form.seed },
      })
    } finally {
      submitting.value = false
    }
  }

  return { form, algo, bench, versions, ver, defaultVersion, universal, compatible, benchOptions, algoOptions, submitting, submitEval }
}
