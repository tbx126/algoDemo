<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowRight, FlaskConical, LoaderCircle } from 'lucide-vue-next'
import report from '@/data/inspection-report.json'

const props = defineProps<{ name: string; locked: string }>()
const groups: Record<string, string[]> = {
  lightningmetermechnicalcount: ['lightningmeter', 'mechnicalcount'],
  openandcloseknob: ['openandcloseknob', 'knobwithwhite', 'keyholeknobwithsilver', 'knobwithred', 'keyholeknob'],
}
const names: Record<string, string> = {
  LEDmeter:'红色数显', lightningmeter:'电流表', mechnicalcount:'放电计数', terminalblock:'柱状压板',
  LEDlight:'状态灯', openandcloseknob:'开合旋钮', knobwithwhite:'白色旋钮', keyholeknobwithsilver:'银色锁孔',
  knobwithred:'红色旋钮', keyholeknob:'锁孔旋钮', outsideliquid:'主变油位',
}
const sources: Record<string,string> = { fixture:'可控合成', meters:'公开电表照片', gauges:'公开合成表盘' }
const services = groups[props.name] ?? [props.name]
const service = ref(services[0]!)
const runs = computed(() => report.runs.filter(r => r.service === service.value))
const modes = ['white','black'] as const
const label = { white:'白盒', black:'黑盒' }
const file = ref<File>()
const box = ref('both')
const knob = ref(2)
const region = ref('')
const truth = ref('')
const tolerance = ref(0)
const loading = ref(false)
const error = ref('')
type Measurement = { ok:boolean; value:string|null; ms:number; status:number }
const result = ref<{sample:Partial<Record<'white'|'black',Measurement>>;metrics:Partial<Record<'white'|'black',{hits:number;labelled:number}>>}>()
const delta = (b:number,w:number) => ((b-w)>0?'+':'')+(b-w).toFixed(2)
function clear() { result.value = undefined; error.value = '' }
async function test() {
  if (!file.value || props.locked || loading.value) return
  clear()
  const fd = new FormData()
  fd.set('file',file.value)
  for (const [k,v] of Object.entries({service:service.value,box:box.value,knob:knob.value,region:region.value,truth:truth.value,tolerance:tolerance.value})) fd.set(k,String(v))
  loading.value = true
  try {
    const res = await fetch('/real-api/inspection/'+props.name+'/compare',{method:'POST',body:fd})
    const body = await res.json()
    if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : '请检查图片及参数')
    result.value = body
  } catch(e) { error.value = e instanceof SyntaxError ? '无法连接评测服务，请检查 FastAPI 和本机 Docker。' : String(e) }
  finally { loading.value = false }
}
</script>

<template>
  <section class="space-y-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h2 class="section-title">黑白盒实测对比</h2>
        <p class="mt-1 text-xs text-gray-500">{{ report.created.slice(0,10) }} · RTX 4060 Laptop · 同图同区域 · 每组预热后交替请求</p>
      </div>
      <span class="chip">v0.1 · admin 审核通过</span>
    </div>
    <div v-if="services.length > 1" class="flex flex-wrap gap-2">
      <button v-for="s in services" :key="s" :disabled="loading" :class="service === s ? 'btn-brand' : 'btn-default'" @click="service=s; clear(); truth=''">{{ names[s] }}</button>
    </div>
    <div class="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
      <div class="min-w-0 space-y-4">
        <article v-for="r in runs" :key="r.source" class="card p-5">
          <div class="flex flex-wrap items-center gap-2">
            <h3 class="font-semibold">{{ names[r.service] }}</h3>
            <span class="chip">{{ sources[r.source] }} · {{ r.pairs }} 组</span>
            <span class="ml-auto text-sm font-medium" :class="r.validPairs ? 'text-emerald-600':'text-amber-600'">{{ r.validPairs ? '有效主结果一致 '+r.equal+' / '+r.validPairs : '双方均无有效读数' }}</span>
          </div>
          <div class="mt-4 overflow-x-auto">
            <table class="table-base whitespace-nowrap tabular-nums">
              <thead><tr><th>交付</th><th>有效返回</th><th>真值命中</th><th>P50 · ms</th><th>P95 · ms</th></tr></thead>
              <tbody><tr v-for="m in modes" :key="m">
                <td><span class="mr-2 inline-block size-2 rounded-full" :class="m==='white'?'bg-sky-500':'bg-violet-500'"></span>{{ label[m] }}</td>
                <td>{{ r[m].returned }} / {{ r[m].total }}</td>
                <td>{{ r[m].labelled ? r[m].hits+' / '+r[m].labelled : '无对应真值' }}</td>
                <td>{{ r[m].p50.toFixed(2) }}</td><td>{{ r[m].p95.toFixed(2) }}</td>
              </tr></tbody>
            </table>
          </div>
          <div class="mt-4 space-y-2">
            <div v-for="m in modes" :key="m" class="flex items-center gap-3 text-xs">
              <span class="w-16">{{ label[m] }} P50</span>
              <div class="flex-1 rounded bg-gray-100 dark:bg-gray-800"><div class="h-2 rounded" :class="m==='white'?'bg-sky-500':'bg-violet-500'" :style="{width: 100*r[m].p50/Math.max(r.white.p95,r.black.p95,1)+'%'}"></div></div>
              <span class="mono w-20 text-right">{{ r[m].p50.toFixed(2) }} ms</span>
            </div>
          </div>
          <p class="mt-4 text-xs leading-5 text-gray-500">黑盒相对白盒的 P50 变化 {{ delta(r.black.p50,r.white.p50) }} ms，P95 变化 {{ delta(r.black.p95,r.white.p95) }} ms。返回状态差异 {{ r.statusDiff }} 组。</p>
          <p v-if="r.validPairs < r.pairs" class="mt-2 text-xs text-amber-700 dark:text-amber-400">{{ r.pairs-r.validPairs }} 组缺少有效结果，未计入一致率。延迟包含识别失败的请求。</p>
        </article>
        <p class="text-xs leading-6 text-gray-500">合成样本用于回归测试。公开电表图按标注数字串匹配，公开指针表与现场刻度不同，仅比较返回与耗时。未返回计为未命中，油位合成样本容差为 0.1。结果一致不代表识别正确。小样本结果不作为现场验收依据。</p>
      </div>
      <form class="card space-y-4 p-5" @submit.prevent="test" @input="clear">
        <h3 class="flex items-center gap-2 font-semibold"><FlaskConical class="size-4 text-brand-600" />单图复测</h3>
        <p v-if="locked" class="text-sm text-amber-600">{{ locked }}</p>
        <fieldset :disabled="loading || !!locked" class="space-y-3">
          <label class="block text-sm">运行版本<select v-model="box" class="input mt-1"><option value="both">黑白盒对比</option><option value="white">仅白盒</option><option value="black">仅黑盒</option></select></label>
          <label class="block text-sm">目标图片<input type="file" accept="image/jpeg,image/png" required class="input mt-1 text-xs" @change="file=($event.target as HTMLInputElement).files?.[0]" /></label>
          <label class="block text-sm">识别区域（像素）<input v-model.trim="region" class="input mt-1" placeholder="x1,y1,x2,y2 · 留空使用整图" /></label>
          <label v-if="name==='openandcloseknob'" class="block text-sm">档位规则<select v-model.number="knob" class="input mt-1"><option v-for="i in 7" :key="i" :value="i-1">knobtype {{ i-1 }}</option></select></label>
          <label class="block text-sm">预期结果（可选）<input v-model.trim="truth" class="input mt-1" placeholder="按设备刻度、数字串或状态填写" /></label>
          <label v-if="['lightningmeter','outsideliquid'].includes(service)" class="block text-sm">允许绝对误差<input v-model.number="tolerance" type="number" min="0" step="any" class="input mt-1" /></label>
          <button class="btn-brand w-full" :disabled="loading || !file"><LoaderCircle v-if="loading" class="size-4 animate-spin"/>{{ loading ? '识别中…':'运行实测' }}<ArrowRight class="size-4" /></button>
        </fieldset>
        <p class="text-xs leading-5 text-gray-500">仅调用本机已部署的对应服务。图片不存档，复测不覆盖历史报告。</p>
        <p v-if="error" class="text-xs text-gray-500">如未启动双版服务，请按 README 的本机复测步骤启动。</p>
        <p v-if="error" role="alert" class="text-sm text-rose-600">{{ error }}</p>
        <div v-if="result" aria-live="polite">
          <template v-for="m in modes" :key="m">
            <p v-if="result.sample[m]" class="border-t py-3 text-sm">{{ label[m] }} · {{ result.sample[m]?.value ?? '识别失败' }} · {{ result.sample[m]?.ms }} ms <b v-if="result.metrics[m]?.labelled">{{ result.metrics[m]?.hits ? '命中':'未命中' }}</b></p>
          </template>
        </div>
      </form>
    </div>
  </section>
</template>
