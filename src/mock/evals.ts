import type { Algorithm, Benchmark, Dataset, EvalRun } from '@/types'
import { hashStr, rng } from '@/utils/format'
import { buildDemoPanels } from '@/utils/demoPanels'
import { algoFullLabel } from '@/utils/display'

export function synthesizeDemoMetric(m: Benchmark['metrics'][number], r: () => number, isRandom: boolean): number {
  if (isRandom) {
    if (m.key === 'psnr') return +(11 + r() * 6).toFixed(2)
    if (m.key === 'ssim') return +(0.35 + r() * 0.25).toFixed(4)
    if (m.key === 'cer' || m.key === 'false_alarm_rate') return +(45 + r() * 35).toFixed(2)
    if (m.key === 'detect_delay_min') return +(8 + r() * 12).toFixed(2)
    if (m.key === 'night_mw' || m.key === 'peak_err_mw') return +(12 + r() * 18).toFixed(2)
    if (m.unit === 'ms') return +(0.5 + r() * 2).toFixed(1)
    if (m.unit === 'GB') return 0.1
    return m.unit === '%' ? +(18 + r() * 38).toFixed(2) : +(r() * 40).toFixed(2)
  }
  if (m.key === 'psnr') return +(23.5 + r() * 7.5).toFixed(2)
  if (m.key === 'ssim') return +(0.82 + r() * 0.14).toFixed(4)
  if (m.key === 'accuracy_rate') return +(81 + r() * 11).toFixed(2)
  if (m.key === 'nrmse' || m.key === 'nmae' || m.key === 'cer') return +(6 + r() * 11).toFixed(2)
  if (m.key === 'rmse') return +(14 + r() * 8).toFixed(2)
  if (m.key === 'mae') return +(9 + r() * 5).toFixed(2)
  if (m.key === 'false_alarm_rate') return +(1.2 + r() * 5.5).toFixed(2)
  if (m.key === 'detect_delay_min') return +(1.4 + r() * 3.8).toFixed(2)
  if (m.key === 'night_mw') return +(0.05 + r() * 0.45).toFixed(2)
  if (m.key === 'peak_err_mw') return +(2.5 + r() * 5.5).toFixed(2)
  if (m.key === 'skill') return +(14 + r() * 24).toFixed(2)
  if (m.key === 'latency_ms' || m.unit === 'ms') return +(4.5 + r() * 18).toFixed(1)
  if (m.key === 'peak_mem_gb' || m.unit === 'GB') return +(0.6 + r() * 2.4).toFixed(2)
  if (m.unit === '%') return m.higherIsBetter ? +(79 + r() * 16).toFixed(2) : +(4 + r() * 12).toFixed(2)
  return m.higherIsBetter ? +(0.78 + r() * 0.18).toFixed(3) : +(5 + r() * 12).toFixed(2)
}

/** 仅补齐缺失的演示数据，保留用户重跑后的最新成绩。 */
export function restoreDemoRuns(saved: EvalRun[], algorithms: Algorithm[], datasets: Dataset[], benchmarks: Benchmark[]): EvalRun[] {
  const runs = saved.filter((e) => /^ev-(demo|rand)-/.test(e.id))
  const ids = new Set(runs.map((run) => run.id))
  const latest = new Set<string>()
  for (const run of runs) {
    if (run.isLatestValid) latest.add([run.benchmarkId, run.algorithmId, run.algoVersion].join('|'))
    if (run.status === 'queued' || run.status === 'running') {
      run.status = 'canceled'
      run.logs.push('[demo] 页面刷新，模拟已停止')
    }
  }

  // 按原始顺序分配时间，跳过缓存项也不会改变后续示例的时间和分数。
  let index = 0
  for (const bench of benchmarks) {
    const ds = datasets.find((d) => d.id === bench.datasetId)
    if (!ds) continue
    for (const algo of algorithms) {
      const isRandom = algo.id === 'Admin/random'
      if (algo.task !== bench.task && !isRandom) continue
      for (const version of algo.versions.filter((v) => v.status === 'ready')) {
        const id = ['ev-demo-seed', bench.id, algo.name, version.version].join('-')
        const start = Date.UTC(2026, 11, 1, 2, index++ * 4)
        if (ids.has(id) || latest.has([bench.id, algo.id, version.version].join('|'))) continue
        const r = rng(hashStr(id))
        const metrics = Object.fromEntries(bench.metrics.map((m) => [m.key, synthesizeDemoMetric(m, r, isRandom)]))
        runs.push({
          id, algorithmId: algo.id, algoVersion: version.version, benchmarkId: bench.id,
          status: 'succeeded', progress: 100, submittedBy: 'admin',
          submittedAt: new Date(start).toISOString(), startedAt: new Date(start).toISOString(),
          finishedAt: new Date(start + 2000).toISOString(), durationSec: 2,
          metrics, isLatestValid: true, evaluatorVersion: bench.evaluatorVersion,
          imageDigest: 'demo-image-' + algo.name, weightsHash: 'demo-weights-' + version.version,
          hardware: '模拟节点', params: { seed: 42 }, latencyMs: +(r() * 15 + 2).toFixed(1),
          peakGpuMemGB: isRandom ? 0 : +(r() * 2 + 1).toFixed(2),
          panels: buildDemoPanels({ bench, ds, algoLabel: algoFullLabel(algo), metrics, r, isRandom }),
          logs: ['[demo] 已加载示例配置', '[demo] 已生成模拟指标和可视化图表'],
        })
      }
    }
  }
  return runs
}
