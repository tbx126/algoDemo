<script setup lang="ts">
import { reactive, ref, watch } from 'vue'
import { Lock } from 'lucide-vue-next'
import { ApiError, getDataset, getStandard, listEvals, updateBenchmark } from '@/api'
import { toast } from '@/stores/toast'
import type { Benchmark, EvalStandard, MetricDef } from '@/types'
import Modal from '@/components/ui/Modal.vue'

/** 管理员编辑评测基准：支持 S3/S4 冻结保护（已有成绩后锁定测试集版本与指标，仍可调整显示名称、说明与面板） */
const props = defineProps<{ b: Benchmark }>()
const open = defineModel<boolean>('open', { required: true })
const emit = defineEmits<{ saved: [Benchmark] }>()

const f = reactive({
  displayName: '',
  description: '',
  datasetVersion: '',
  metrics: [] as MetricDef[],
  enabledPanels: [] as string[],
})
const testVersions = ref<string[]>([])
const std = ref<EvalStandard | null>(null)
const frozen = ref(false)

watch(
  open,
  async (v) => {
    if (!v) return
    Object.assign(f, {
      displayName: props.b.displayName,
      description: props.b.description,
      datasetVersion: props.b.datasetVersion,
      metrics: JSON.parse(JSON.stringify(props.b.metrics)),
    })
    const [dsRes, stdRes, runsRes] = await Promise.all([
      getDataset(props.b.datasetId).catch(() => null),
      getStandard(props.b.task).catch(() => null),
      listEvals({ benchmarkId: props.b.id, status: 'succeeded' }).catch(() => []),
    ])
    testVersions.value = dsRes?.test?.versions.map((x) => x.version) ?? [props.b.datasetVersion]
    std.value = stdRes
    frozen.value = runsRes.length > 0
    f.enabledPanels = props.b.enabledPanels?.length
      ? [...props.b.enabledPanels]
      : (stdRes?.panels ?? []).map((p) => p.id)
  },
  { immediate: true },
)

function setPrimary(key: string) {
  if (frozen.value) return
  f.metrics.forEach((m) => (m.primary = m.key === key))
}

function togglePanel(id: string) {
  const i = f.enabledPanels.indexOf(id)
  if (i >= 0) f.enabledPanels.splice(i, 1)
  else f.enabledPanels.push(id)
}

const saving = ref(false)
async function save() {
  if (!f.displayName.trim()) return toast('显示名称不能为空', 'error')
  saving.value = true
  try {
    const patch = frozen.value
      ? {
          displayName: f.displayName.trim(),
          description: f.description.trim(),
          enabledPanels: [...f.enabledPanels],
        }
      : {
          displayName: f.displayName.trim(),
          description: f.description.trim(),
          datasetVersion: f.datasetVersion,
          metrics: f.metrics,
          enabledPanels: [...f.enabledPanels],
        }
    const b = await updateBenchmark(props.b.id, patch)
    toast('评测基准已保存')
    emit('saved', b)
    open.value = false
  } catch (e) {
    toast(e instanceof ApiError ? e.message : '保存失败', 'error')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <Modal v-model:open="open" :title="`编辑评测基准 · ${b.name}`" width="max-w-2xl">
    <form id="edit-bench" class="space-y-4" @submit.prevent="save">
      <div v-if="frozen" class="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-800 dark:border-amber-900/60 dark:bg-amber-950/40 dark:text-amber-300">
        <Lock class="mt-0.5 size-3.5 shrink-0" />
        <span>该基准已有成功评测记录，影响排名的测试集版本与指标配置已冻结；你仍可修改显示名称、说明以及可视化面板勾选。</span>
      </div>

      <div class="grid gap-3 sm:grid-cols-[1fr_160px]">
        <div>
          <label class="label" for="eb-name">显示名称</label>
          <input id="eb-name" v-model="f.displayName" class="input" required maxlength="20" placeholder="简短即可，不必写「评测基准」" />
        </div>
        <div>
          <label class="label" for="eb-ver">测试集版本</label>
          <select id="eb-ver" v-model="f.datasetVersion" class="input" :disabled="frozen">
            <option v-for="v in testVersions" :key="v" :value="v">{{ v }}</option>
          </select>
        </div>
      </div>

      <div>
        <label class="label" for="eb-desc">一句话说明 <span class="font-normal text-gray-400">（可选，最多 40 字）</span></label>
        <input id="eb-desc" v-model="f.description" class="input" maxlength="40" placeholder="显示在评测基准卡片上；不填则显示数据集名称" />
      </div>

      <!-- 可视化面板勾选（不受冻结限制） -->
      <div v-if="std?.panels?.length">
        <p class="label">展示的可视化面板 <span class="font-normal text-gray-400">（随时可调整）</span></p>
        <div class="grid gap-2 sm:grid-cols-2">
          <label
            v-for="p in std.panels"
            :key="p.id"
            class="flex cursor-pointer items-center gap-2 rounded-lg border border-gray-200 px-2.5 py-2 text-xs hover:bg-gray-50 dark:border-gray-700 dark:hover:bg-gray-800/40"
          >
            <input type="checkbox" class="size-3.5 accent-brand-600" :checked="f.enabledPanels.includes(p.id)" @change="togglePanel(p.id)" />
            <span class="truncate text-gray-800 dark:text-gray-200">{{ p.title }}</span>
            <span v-if="p.exposes_test_data" class="ml-auto shrink-0 text-[10px] text-amber-600">厂商不可见</span>
          </label>
        </div>
      </div>

      <div>
        <p class="label">指标<span v-if="frozen" class="ml-1.5 text-xs font-normal text-gray-400">（已冻结）</span></p>
        <div class="overflow-x-auto rounded-lg border border-gray-200 dark:border-gray-700" :class="{ 'opacity-65': frozen }">
          <table class="table-base">
            <thead><tr><th>主指标</th><th>键</th><th>名称</th><th>单位</th><th>方向</th></tr></thead>
            <tbody>
              <tr v-for="m in f.metrics" :key="m.key">
                <td><input type="radio" name="eb-primary" :checked="m.primary" :disabled="frozen" class="accent-amber-500" @change="setPrimary(m.key)" /></td>
                <td class="mono text-xs">{{ m.key }}</td>
                <td><input v-model="m.label" class="input py-1" :disabled="frozen" /></td>
                <td><input v-model="m.unit" class="input w-16 py-1" :disabled="frozen" /></td>
                <td>
                  <select v-model="m.higherIsBetter" class="input py-1" :disabled="frozen">
                    <option :value="true">越高越好</option>
                    <option :value="false">越低越好</option>
                  </select>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </form>
    <template #footer>
      <button type="button" class="btn-default" @click="open = false">取消</button>
      <button type="submit" form="edit-bench" class="btn-brand" :disabled="saving">{{ saving ? '保存中…' : '保存' }}</button>
    </template>
  </Modal>
</template>
