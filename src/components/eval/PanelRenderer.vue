<script setup lang="ts">
import { computed } from 'vue'
import { Lock } from 'lucide-vue-next'
import type { EvalBarPanel, EvalCdfPanel, EvalConfusionMatrixPanel, EvalLinePanel, EvalPanel } from '@/types'

const props = withDefaults(
  defineProps<{
    panels: EvalPanel[]
    canSeeTestData?: boolean
  }>(),
  { canSeeTestData: true },
)

const PALETTE = ['#2563eb', '#10b981', '#f59e0b', '#ec4899', '#8b5cf6', '#06b6d4']

const KIND_LABELS: Record<EvalPanel['kind'], string> = {
  table: '对比表',
  line: '折线图',
  bar: '柱状图',
  cdf: '累计分布',
  'confusion-matrix': '混淆矩阵',
}

const visiblePanels = computed(() =>
  props.panels.map((p) => ({
    panel: p,
    masked: Boolean(p.exposesTestData && !props.canSeeTestData),
  })),
)

// ==================== Line Chart SVG 计算 ====================
const W = 520
const H = 210
const PAD = { top: 16, right: 18, bottom: 32, left: 46 }
const INNER_W = W - PAD.left - PAD.right
const INNER_H = H - PAD.top - PAD.bottom

function buildLineChart(panel: EvalLinePanel) {
  const allPts = panel.series.flatMap((s) => s.points)
  const xs = allPts.map((p) => p.x)
  const ys = allPts.map((p) => p.y)
  const minX = xs.length ? Math.min(...xs) : 0
  const maxX = xs.length ? Math.max(...xs) : 1
  const rawMinY = ys.length ? Math.min(...ys) : 0
  const rawMaxY = ys.length ? Math.max(...ys) : 100
  const ySpan = Math.max(1e-6, rawMaxY - rawMinY)
  const minY = Math.max(0, rawMinY - ySpan * 0.1)
  const maxY = rawMaxY + ySpan * 0.1
  const xSpan = Math.max(1e-6, maxX - minX)

  const sx = (x: number) => PAD.left + ((x - minX) / xSpan) * INNER_W
  const sy = (y: number) => PAD.top + INNER_H - ((y - minY) / Math.max(1e-6, maxY - minY)) * INNER_H

  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minY + (maxY - minY) * t
    return { y: sy(val), label: Math.abs(val) >= 10 ? val.toFixed(0) : val.toFixed(1) }
  })
  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minX + xSpan * t
    return { x: sx(val), label: Number.isInteger(val) ? String(val) : val.toFixed(1) }
  })

  const lines = panel.series.map((s, idx) => ({
    name: s.name,
    color: s.color ?? PALETTE[idx % PALETTE.length],
    dashed: Boolean(s.dashed),
    d: s.points.map((pt, i) => `${i === 0 ? 'M' : 'L'}${sx(pt.x).toFixed(1)},${sy(pt.y).toFixed(1)}`).join(' '),
  }))

  return { yTicks, xTicks, lines }
}

// ==================== CDF Chart SVG 计算 ====================
function buildCdfChart(panel: EvalCdfPanel) {
  const xs = panel.points.map((p) => p.x)
  const minX = xs.length ? Math.min(...xs) : 0
  const maxX = xs.length ? Math.max(...xs) : 1
  const xSpan = Math.max(1e-6, maxX - minX)
  const sx = (x: number) => PAD.left + ((x - minX) / xSpan) * INNER_W
  const sy = (y: number) => PAD.top + INNER_H - (Math.max(0, Math.min(100, y)) / 100) * INNER_H

  const d = panel.points.map((pt, i) => `${i === 0 ? 'M' : 'L'}${sx(pt.x).toFixed(1)},${sy(pt.y).toFixed(1)}`).join(' ')
  const area = panel.points.length
    ? `${d} L${sx(panel.points[panel.points.length - 1].x).toFixed(1)},${sy(0).toFixed(1)} L${sx(panel.points[0].x).toFixed(1)},${sy(0).toFixed(1)} Z`
    : ''

  const yTicks = [0, 25, 50, 75, 100].map((v) => ({ y: sy(v), label: `${v}%` }))
  const xTicks = [0, 0.25, 0.5, 0.75, 1].map((t) => {
    const val = minX + xSpan * t
    return { x: sx(val), label: val >= 10 ? val.toFixed(0) : val.toFixed(1) }
  })

  return {
    d,
    area,
    yTicks,
    xTicks,
    p50X: panel.p50 != null ? sx(panel.p50) : null,
    p90X: panel.p90 != null ? sx(panel.p90) : null,
    y50: sy(50),
    y90: sy(90),
  }
}

// ==================== Bar Chart 辅助 ====================
function barMax(panel: EvalBarPanel): number {
  if (panel.maxValue && panel.maxValue > 0) return panel.maxValue
  const m = Math.max(...panel.items.map((x) => x.value), 1)
  return panel.unit === '%' ? Math.max(100, m) : m * 1.1
}

// ==================== Confusion Matrix 辅助 ====================
function cmCellStyle(panel: EvalConfusionMatrixPanel, rIdx: number, cIdx: number, val: number) {
  const rowSum = panel.matrix[rIdx]?.reduce((a, b) => a + b, 0) || 1
  const ratio = val / rowSum
  const isDiag = rIdx === cIdx
  const alpha = Math.max(0.08, Math.min(0.85, ratio))
  return {
    backgroundColor: isDiag ? `rgba(16, 185, 129, ${alpha.toFixed(2)})` : `rgba(244, 63, 94, ${(alpha * 0.75).toFixed(2)})`,
    color: ratio > 0.55 ? '#ffffff' : undefined,
  }
}
</script>

<template>
  <div class="grid gap-4 lg:grid-cols-2">
    <section
      v-for="{ panel, masked } in visiblePanels"
      :key="panel.id"
      class="card flex min-w-0 flex-col p-5"
      :class="{ 'lg:col-span-2': panel.kind === 'table' || panels.length === 1 }"
    >
      <div class="mb-3 flex items-start justify-between gap-2">
        <div class="min-w-0">
          <h3 class="section-title text-sm">{{ panel.title }}</h3>
          <p v-if="panel.desc" class="mt-0.5 text-xs text-gray-500 dark:text-gray-400">{{ panel.desc }}</p>
        </div>
        <span class="chip shrink-0 text-[10px]">{{ KIND_LABELS[panel.kind] }}</span>
      </div>

      <!-- 含测试集内容且当前角色无权查看时统一遮罩 -->
      <div
        v-if="masked"
        class="flex flex-1 flex-col items-center justify-center rounded-lg border border-dashed border-gray-200 bg-gray-50/70 px-4 py-8 text-center text-xs text-gray-500 dark:border-gray-800 dark:bg-gray-900/40 dark:text-gray-400"
      >
        <Lock class="mb-1.5 size-4 text-gray-400" />
        该面板包含测试集样例内容，厂商账号不可见。
      </div>

      <!-- 1. Table 面板 -->
      <div v-else-if="panel.kind === 'table'" class="overflow-x-auto">
        <table class="table-base text-xs">
          <thead>
            <tr>
              <th v-for="col in panel.columns" :key="col.key" :class="col.align === 'right' ? 'text-right' : 'text-left'">
                {{ col.label }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(row, ri) in panel.rows"
              :key="ri"
              :class="row.highlight ? 'bg-brand-50/50 font-medium text-gray-900 dark:bg-brand-950/30 dark:text-white' : ''"
            >
              <td
                v-for="col in panel.columns"
                :key="col.key"
                :class="col.align === 'right' ? 'mono text-right' : 'text-left'"
              >
                {{ row[col.key] ?? '—' }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 2. Line 面板 -->
      <div v-else-if="panel.kind === 'line'" class="min-w-0">
        <template v-for="chart in [buildLineChart(panel)]" :key="panel.id">
          <div class="mb-2 flex flex-wrap gap-3 text-xs">
            <span v-for="ln in chart.lines" :key="ln.name" class="inline-flex items-center gap-1.5 text-gray-600 dark:text-gray-300">
              <span class="inline-block h-0.5 w-4 rounded" :style="{ backgroundColor: ln.color, borderTop: ln.dashed ? `2px dashed ${ln.color}` : undefined }" />
              {{ ln.name }}
            </span>
          </div>
          <svg :viewBox="`0 0 ${W} ${H}`" class="h-auto w-full text-gray-400 dark:text-gray-500">
            <!-- 网格线与 Y 轴刻度 -->
            <g v-for="(tk, ti) in chart.yTicks" :key="ti">
              <line :x1="PAD.left" :x2="W - PAD.right" :y1="tk.y" :y2="tk.y" stroke="currentColor" stroke-opacity="0.16" />
              <text :x="PAD.left - 6" :y="tk.y + 3" text-anchor="end" fill="currentColor" font-size="10" class="mono">{{ tk.label }}</text>
            </g>
            <!-- X 轴刻度 -->
            <g v-for="(tk, ti) in chart.xTicks" :key="ti">
              <text :x="tk.x" :y="H - 12" text-anchor="middle" fill="currentColor" font-size="10" class="mono">
                {{ tk.label }}{{ panel.xUnit ?? '' }}
              </text>
            </g>
            <!-- 坐标轴标题 -->
            <text :x="PAD.left" :y="10" fill="currentColor" font-size="10">{{ panel.yLabel }}{{ panel.yUnit ? ` (${panel.yUnit})` : '' }}</text>
            <text :x="W - PAD.right" :y="H - 1" text-anchor="end" fill="currentColor" font-size="10">{{ panel.xLabel }}</text>
            <!-- 曲线 -->
            <path
              v-for="ln in chart.lines"
              :key="ln.name"
              :d="ln.d"
              fill="none"
              :stroke="ln.color"
              stroke-width="2"
              :stroke-dasharray="ln.dashed ? '5 4' : undefined"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </svg>
        </template>
      </div>

      <!-- 3. Bar 面板 -->
      <div v-else-if="panel.kind === 'bar'" class="space-y-2.5">
        <div v-for="item in panel.items" :key="item.label" class="flex items-center gap-3 text-xs">
          <span class="w-28 shrink-0 truncate text-gray-700 dark:text-gray-300" :title="item.label">{{ item.label }}</span>
          <div class="h-3.5 flex-1 overflow-hidden rounded bg-gray-100 dark:bg-gray-800">
            <div
              class="h-full rounded transition-all"
              :class="item.highlight ? 'bg-brand-600 dark:bg-brand-500' : 'bg-sky-500/80 dark:bg-sky-400/80'"
              :style="{ width: Math.max(2, Math.min(100, (item.value / barMax(panel)) * 100)) + '%' }"
            />
          </div>
          <span class="mono w-16 shrink-0 text-right font-medium text-gray-800 dark:text-gray-200">
            {{ item.value.toFixed(1) }}{{ panel.unit ?? '' }}
          </span>
        </div>
      </div>

      <!-- 4. CDF 面板 -->
      <div v-else-if="panel.kind === 'cdf'" class="min-w-0">
        <template v-for="chart in [buildCdfChart(panel)]" :key="panel.id">
          <div v-if="panel.p50 != null || panel.p90 != null" class="mb-2 flex flex-wrap gap-3 text-xs text-gray-500">
            <span v-if="panel.p50 != null">P50（中位）：<strong class="mono text-gray-800 dark:text-gray-200">{{ panel.p50 }}{{ panel.xUnit ?? '' }}</strong></span>
            <span v-if="panel.p90 != null">P90：<strong class="mono text-gray-800 dark:text-gray-200">{{ panel.p90 }}{{ panel.xUnit ?? '' }}</strong></span>
          </div>
          <svg :viewBox="`0 0 ${W} ${H}`" class="h-auto w-full text-gray-400 dark:text-gray-500">
            <g v-for="(tk, ti) in chart.yTicks" :key="ti">
              <line :x1="PAD.left" :x2="W - PAD.right" :y1="tk.y" :y2="tk.y" stroke="currentColor" stroke-opacity="0.16" />
              <text :x="PAD.left - 6" :y="tk.y + 3" text-anchor="end" fill="currentColor" font-size="10" class="mono">{{ tk.label }}</text>
            </g>
            <g v-for="(tk, ti) in chart.xTicks" :key="ti">
              <text :x="tk.x" :y="H - 12" text-anchor="middle" fill="currentColor" font-size="10" class="mono">
                {{ tk.label }}{{ panel.xUnit ?? '' }}
              </text>
            </g>
            <text :x="PAD.left" :y="10" fill="currentColor" font-size="10">累计占比</text>
            <text :x="W - PAD.right" :y="H - 1" text-anchor="end" fill="currentColor" font-size="10">{{ panel.xLabel }}</text>
            <path :d="chart.area" fill="#2563eb" fill-opacity="0.1" />
            <path :d="chart.d" fill="none" stroke="#2563eb" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" />
            <line v-if="chart.p50X != null" :x1="chart.p50X" :x2="chart.p50X" :y1="chart.y50" :y2="H - PAD.bottom" stroke="#10b981" stroke-dasharray="3 3" />
            <line v-if="chart.p90X != null" :x1="chart.p90X" :x2="chart.p90X" :y1="chart.y90" :y2="H - PAD.bottom" stroke="#f59e0b" stroke-dasharray="3 3" />
          </svg>
        </template>
      </div>

      <!-- 5. Confusion Matrix 面板 -->
      <div v-else-if="panel.kind === 'confusion-matrix'" class="overflow-x-auto">
        <table class="w-full border-separate border-spacing-1 text-center text-xs">
          <thead>
            <tr>
              <th class="px-2 py-1 text-left text-[11px] font-normal text-gray-400">真值 \ 预测</th>
              <th v-for="lbl in panel.labels" :key="lbl" class="px-2 py-1 font-medium text-gray-600 dark:text-gray-300">{{ lbl }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, rIdx) in panel.matrix" :key="panel.labels[rIdx]">
              <th class="px-2 py-1.5 text-left font-medium text-gray-600 dark:text-gray-300">{{ panel.labels[rIdx] }}</th>
              <td
                v-for="(val, cIdx) in row"
                :key="cIdx"
                class="mono rounded-md px-2 py-1.5 font-medium text-gray-800 dark:text-gray-100"
                :style="cmCellStyle(panel, rIdx, cIdx, val)"
              >
                {{ val }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
