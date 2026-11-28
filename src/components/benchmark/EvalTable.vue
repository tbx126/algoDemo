<script setup lang="ts">
import type { EvalRun } from '@/types'
import { algorithms } from '@/mock/algorithms'
import { benchmarks } from '@/mock/benchmarks'
import { fmtDuration, fmtMetric, timeAgo } from '@/utils/format'
import { algoFullLabel, algoName } from '@/utils/display'
import OrgAvatar from '@/components/ui/OrgAvatar.vue'
import StatusBadge from '@/components/ui/StatusBadge.vue'
import StateView from '@/components/ui/StateView.vue'

defineProps<{ runs: EvalRun[]; hideAlgo?: boolean; hideBench?: boolean }>()

const bench = (id: string) => benchmarks.find((b) => b.id === id)
const benchLabel = (id: string) => bench(id)?.displayName || id
const algoOrg = (id: string) => algorithms.find((x) => x.id === id)?.org ?? (id.includes('/') ? id.split('/')[0] : '')

function primary(r: EvalRun) {
  const b = bench(r.benchmarkId)
  const m = b?.metrics.find((x) => x.primary)
  if (!m || r.metrics[m.key] == null) return null
  return { label: m.label, v: fmtMetric(r.metrics[m.key], m.unit) + (m.unit === '%' ? '%' : '') }
}
</script>

<template>
  <StateView :empty="!runs.length" empty-text="暂无评测记录">
    <div class="card overflow-x-auto">
      <table class="table-base">
        <thead>
          <tr>
            <th class="w-px whitespace-nowrap">任务 ID</th>
            <th v-if="!hideAlgo" class="whitespace-nowrap">算法</th>
            <th class="w-px whitespace-nowrap">版本</th>
            <th v-if="!hideBench" class="whitespace-nowrap">评测基准</th>
            <th class="w-px whitespace-nowrap">状态</th>
            <th class="w-px whitespace-nowrap">主指标</th>
            <th class="w-px whitespace-nowrap">耗时</th>
            <th class="w-px whitespace-nowrap">提交</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in runs" :key="r.id" class="hover:bg-gray-50 dark:hover:bg-gray-900">
            <td class="w-px whitespace-nowrap">
              <RouterLink :to="`/evals/${r.id}`" class="mono text-brand-600 hover:underline dark:text-brand-500">{{ r.id }}</RouterLink>
            </td>
            <td v-if="!hideAlgo" class="whitespace-nowrap" :title="algoFullLabel(r.algorithmId)">
              <RouterLink
                :to="`/algorithms/${r.algorithmId}`"
                class="flex items-center gap-1.5 whitespace-nowrap hover:text-brand-600 hover:underline dark:hover:text-brand-400"
                :class="hideBench ? 'max-w-[240px] sm:max-w-[360px] xl:max-w-[460px]' : 'max-w-[220px] sm:max-w-[260px] lg:max-w-[280px] xl:max-w-[300px]'"
                :title="algoFullLabel(r.algorithmId)"
              >
                <OrgAvatar v-if="algoOrg(r.algorithmId)" :org="algoOrg(r.algorithmId)" :size="16" />
                <span class="min-w-0 truncate">{{ algoName(r.algorithmId) }}</span>
              </RouterLink>
            </td>
            <td class="mono w-px whitespace-nowrap">{{ r.algoVersion }}</td>
            <td v-if="!hideBench" class="whitespace-nowrap" :title="benchLabel(r.benchmarkId)">
              <RouterLink
                :to="`/benchmarks/${r.benchmarkId}`"
                class="block truncate whitespace-nowrap hover:text-brand-600 hover:underline dark:hover:text-brand-400"
                :class="hideAlgo ? 'max-w-[240px] sm:max-w-[360px] xl:max-w-[460px]' : 'max-w-[200px] sm:max-w-[240px] lg:max-w-[260px] xl:max-w-[300px]'"
                :title="benchLabel(r.benchmarkId)"
              >{{ benchLabel(r.benchmarkId) }}</RouterLink>
            </td>
            <td class="w-px whitespace-nowrap">
              <div class="flex items-center gap-2 whitespace-nowrap">
                <StatusBadge :status="r.status" kind="eval" />
                <div v-if="r.status === 'running'" class="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-gray-100 dark:bg-gray-800">
                  <div class="h-full bg-sky-500" :style="{ width: r.progress + '%' }" />
                </div>
                <span v-if="r.status === 'succeeded' && !r.isLatestValid" class="shrink-0 text-[10px] text-gray-400" title="同一算法版本×基准已有更新的有效结果">已被覆盖</span>
              </div>
            </td>
            <td class="w-px whitespace-nowrap">
              <template v-if="primary(r)"><span class="mono font-medium">{{ primary(r)!.v }}</span> <span class="text-xs text-gray-500">{{ primary(r)!.label }}</span></template>
              <span v-else class="text-gray-400">—</span>
            </td>
            <td class="w-px whitespace-nowrap text-gray-500">{{ fmtDuration(r.durationSec) }}</td>
            <td class="w-px whitespace-nowrap text-gray-500">{{ r.submittedBy }} · {{ timeAgo(r.submittedAt) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </StateView>
</template>
