// Run with node tests/evaluation-demo.mjs. No HTTP listener or backend needed.
import assert from 'node:assert/strict'
import { setTimeout as wait } from 'node:timers/promises'
import { createServer } from 'vite'
import { nextTick, reactive, watch } from 'vue'

const storage = new Map()
Object.defineProperty(globalThis, 'localStorage', { value: {
  getItem: (k) => storage.get(k) ?? null,
  setItem: (k, v) => storage.set(k, v),
} })
globalThis.document = { documentElement: { classList: { contains: () => false } } }
const requests = []
globalThis.fetch = async (url) => {
  requests.push(url)
  throw new Error('Unexpected request ' + url)
}

async function withApp(check) {
  const server = await createServer({ server: { middlewareMode: true, hmr: false, watch: null }, optimizeDeps: { noDiscovery: true } })
  try {
    await check(await server.ssrLoadModule('/src/api/index.ts'), server)
  } finally {
    await server.close()
  }
}

let completedId
await withApp(async (api, server) => {
  const { useEvalForm } = await server.ssrLoadModule('/src/components/eval/useEvalForm.ts')
  const { createEvaluationQueries } = await server.ssrLoadModule('/src/api/evaluation.ts')
  const { useSession } = await server.ssrLoadModule('/src/stores/session.ts')
  const { state, canSeeAlgo } = useSession()
  const sample = reactive({
    algorithms: [{ id: 'a', org: 'Other' }, { id: 'b', org: 'Admin' }],
    benchmarks: [{ id: 'test', metrics: [{ key: 'loss', primary: true, higherIsBetter: false }] }],
    evals: [['a', 2], ['b', 1], ['b', 3]].map(([algorithmId, loss], i) => ({
      id: String(i), algorithmId, algoVersion: 'v1', benchmarkId: 'test',
      submittedAt: String(i), isLatestValid: true, metrics: { loss },
    })),
  })
  const { boards, runs } = createEvaluationQueries(sample)
  const ranks = () => boards.value.get('test').map(({ rank, run }) => [rank, run.id])
  assert.deepEqual(ranks(), [[1, '0'], [2, '2']])
  state.role = 'vendor'
  assert.equal(canSeeAlgo(sample.algorithms[0]), false)
  assert.deepEqual(ranks(), [[2, '2']])
  assert.equal(runs.value.length, 2)
  state.role = 'admin'
  sample.benchmarks[0].metrics[0].higherIsBetter = true
  assert.deepEqual(ranks(), [[1, '2'], [2, '0']])
  const queries = api.useEvaluationData()
  const benches = await api.listBenchmarks()
  assert.equal(benches.length, 5)
  assert.ok((await api.listDemoAlgorithms()).items.length)
  assert.ok((await api.listDemoDatasets()).items.length)
  for (const b of benches) {
    assert.ok(await api.getStandard(b.task))
    const rows = await api.getLeaderboard(b.id)
    assert.ok(rows.length)
    for (const { run } of rows) {
      assert.match(run.id, /^ev-demo-/)
      assert.ok(run.panels.length)
    }
  }
  const { algorithmId, algoVersion, benchmarkId } = (await api.listEvals())[0]
  assert.equal(queries.runs.value.length, 21)
  const form = useEvalForm({ algo: algorithmId, bench: benchmarkId })
  assert.equal(form.ver.value.status, 'ready')
  form.form.algo = 'Admin/random'
  await nextTick()
  assert.equal(form.benchOptions.value.length, benches.length)
  form.form.algo = 'Admin/cat-dog-classifier'
  await nextTick()
  assert.ok(form.benchOptions.value.every((b) => b.task === 'image-classification'))

  // Public snapshots must not leak mutable references into the UI.
  const snapshot = await api.listEvals()
  snapshot[0].logs.push('only in the copy')
  assert.ok(!queries.runs.value[0].logs.includes('only in the copy'))
  const before = queries.boards.value.get(benchmarkId)
  const input = { algorithmId, algoVersion, benchmarkId, params: {} }
  const canceled = await api.createEval(input)
  await api.cancelEval(canceled.id)
  completedId = (await api.createEval(input)).id
  assert.equal((await api.getQueueStatus()).queued, 1)
  const live = await api.getLiveEval(completedId)
  const states = []
  const stop = watch(() => live.status, (s) => states.push(s), { immediate: true })
  await wait(2400)
  stop()
  assert.deepEqual(states, ['queued', 'running', 'succeeded'])
  assert.equal(queries.queue.value.running, 0)
  const after = queries.boards.value.get(benchmarkId)
  assert.equal(after.length, before.length)
  assert.ok(after.some(({ run }) => run.id === completedId))
  assert.equal((await api.getEval(canceled.id)).status, 'canceled')
  assert.equal((await api.getEval(completedId)).status, 'succeeded')
  assert.ok((await api.getLeaderboard(benchmarkId)).some(({ run }) => run.id === completedId))
  const b = await api.createBenchmark({ ...benches[0], name: 'local-copy' })
  await api.updateBenchmark(b.id, { displayName: 'Local copy' })
  await wait(400)
})

const saved = JSON.parse(storage.get('algohub-db-v6'))
saved.evals.push({ ...saved.evals[0], id: 'ev-real-1001' })
storage.set('algohub-db-v6', JSON.stringify(saved))
await withApp(async (api) => {
  assert.equal((await api.getBenchmark('local-copy')).displayName, 'Local copy')
  assert.equal((await api.getEval(completedId)).status, 'succeeded')
  await assert.rejects(api.getEval('ev-real-1001'))
  assert.equal((await api.listEvals()).length, 23)
  console.log('Offline demo verified:', (await api.listEvals()).length, 'runs')
})
assert.deepEqual(requests, [])
