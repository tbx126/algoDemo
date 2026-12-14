import { computed } from 'vue'
import { useSession } from '@/stores/session'
import type { Algorithm, Benchmark, EvalRun, QueueStatus } from '@/types'

export interface LeaderboardRow {
  rank: number
  run: EvalRun
  algorithm: Pick<Algorithm, 'id' | 'org' | 'name' | 'framework'>
}

interface Catalog {
  algorithms: Algorithm[]
  benchmarks: Benchmark[]
  evals: EvalRun[]
}

// 每个基准、算法、版本只保留最近一次有效成绩。保留插入顺序，确保同分时排名稳定。
function latestByBenchmark(runs: EvalRun[]) {
  const groups = new Map<string, Map<string, EvalRun>>()
  for (const run of runs) {
    if (!run.isLatestValid) continue
    let group = groups.get(run.benchmarkId)
    if (!group) {
      group = new Map()
      groups.set(run.benchmarkId, group)
    }
    const key = run.algorithmId + '@' + run.algoVersion
    const prev = group.get(key)
    if (!prev || (run.finishedAt ?? run.submittedAt) > (prev.finishedAt ?? prev.submittedAt)) group.set(key, run)
  }
  return groups
}

export function createEvaluationQueries(db: Catalog) {
  const { canSeeAlgo } = useSession()
  const byId = computed(() => new Map(db.algorithms.map((a) => [a.id, a])))
  const runs = computed(() => db.evals.filter((run) => {
    const algo = byId.value.get(run.algorithmId)
    return algo && canSeeAlgo(algo)
  }).sort((a, b) => b.submittedAt.localeCompare(a.submittedAt)))

  // 进度和日志变化无需重排榜单。只有有效成绩和排名条件变化才重新计算。
  const latest = computed(() => latestByBenchmark(db.evals))
  const boards = computed(() => {
    const result = new Map<string, LeaderboardRow[]>()
    for (const bench of db.benchmarks) {
      const metric = bench.metrics.find((m) => m.primary) ?? bench.metrics[0]
      const group = latest.value.get(bench.id)
      if (!group || !metric) continue
      const direction = metric.higherIsBetter ? 1 : -1
      const ranked = [...group.values()]
        .filter((r) => byId.value.has(r.algorithmId))
        .sort((a, b) => direction * ((b.metrics[metric.key] ?? 0) - (a.metrics[metric.key] ?? 0)))
      // 先按全平台成绩排名，再按身份过滤，厂商仍可看到自己的真实名次。
      const rows: LeaderboardRow[] = []
      ranked.forEach((run, i) => {
        const algo = byId.value.get(run.algorithmId)!
        if (!canSeeAlgo(algo)) return
        const { id, org, name, framework } = algo
        rows.push({ rank: i + 1, run, algorithm: { id, org, name, framework } })
      })
      result.set(bench.id, rows)
    }
    return result
  })

  const queue = computed<QueueStatus>(() => {
    let running = 0
    let queued = 0
    for (const run of db.evals) {
      if (run.status === 'running') running++
      if (run.status === 'queued') queued++
    }
    return { gpuName: 'RTX 4060 Laptop', gpuMemTotal: 8, gpuMemUsed: running ? 2 : 0, running, queued, warmContainers: [] }
  })
  return { runs, boards, queue, benchmarks: computed(() => db.benchmarks) }
}
