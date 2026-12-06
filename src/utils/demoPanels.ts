import type { Benchmark, Dataset, EvalPanel } from '@/types'

function fmtVal(v: number | undefined, unit?: string): string {
  if (v == null || !Number.isFinite(v)) return '—'
  const s = Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2)
  if (!unit) return s
  return unit === '%' ? `${s}%` : `${s} ${unit}`
}

/**
 * 为前端 Demo 评测生成按任务类型定制的标准可视化面板（EvalPanel[]），
 * 验证“统一 PanelRenderer + 数据驱动”无需为每个任务编写专用前端页面。
 */
export function buildDemoPanels(opts: {
  bench: Benchmark
  ds?: Dataset
  algoLabel: string
  metrics: Record<string, number>
  r: () => number
  isRandom: boolean
}): EvalPanel[] {
  const { bench, ds, algoLabel, metrics, r, isRandom } = opts
  const primary = bench.metrics.find((m) => m.primary) ?? bench.metrics[0]
  const pVal = primary ? (metrics[primary.key] ?? 80) : 80
  const task = bench.task

  // 1. 图像分类：基线对比表 + 混淆矩阵 + 置信度校准曲线
  if (task === 'image-classification') {
    const classes = (ds?.classes?.filter((c) => !c.startsWith('……')).slice(0, 4) ?? []).length >= 2
      ? ds!.classes.filter((c) => !c.startsWith('……')).slice(0, 4)
      : ['猫', '狗']
    const acc = Math.max(0.25, Math.min(0.98, pVal / 100))
    const matrix = classes.map((_, ri) => {
      const total = 120 + Math.floor(r() * 40)
      const diag = Math.round(total * Math.max(0.2, Math.min(0.98, acc + (r() - 0.5) * 0.08)))
      let rem = total - diag
      return classes.map((__, ci) => {
        if (ri === ci) return diag
        if (ci === classes.length - 1 || (ri === classes.length - 1 && ci === classes.length - 2)) {
          const v = rem
          rem = 0
          return v
        }
        const v = Math.floor(rem / Math.max(1, classes.length - 1))
        rem -= v
        return v
      })
    })

    return [
      {
        id: 'baselines',
        title: '参照基线对比',
        desc: '同一测试集口径下，当前算法与随机基线及通用基线的核心指标对比',
        kind: 'table',
        columns: [
          { key: 'name', label: '方法' },
          ...bench.metrics.slice(0, 4).map((m) => ({ key: m.key, label: m.label, align: 'right' as const })),
        ],
        rows: [
          {
            name: `${algoLabel}（当前）`,
            highlight: true,
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(metrics[m.key], m.unit)])),
          },
          {
            name: '平台通用基线（ResNet-18）',
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(Math.max(55, (metrics[m.key] ?? 80) - 4.2), m.unit)])),
          },
          {
            name: '均匀随机基线',
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(100 / classes.length, m.unit)])),
          },
        ],
      },
      {
        id: 'cm',
        title: '测试集混淆矩阵',
        desc: '对角线为正确分类样本数，非对角线为误判分布（含测试集统计，厂商不可见）',
        kind: 'confusion-matrix',
        exposesTestData: true,
        labels: classes,
        matrix,
      },
      {
        id: 'calibration',
        title: '置信度阈值 — 准确率 / 覆盖率曲线',
        desc: '提高置信度拒识阈值时，保留样本的准确率与覆盖率变化',
        kind: 'line',
        xLabel: '置信度阈值',
        yLabel: '比例',
        yUnit: '%',
        series: [
          {
            name: '准确率',
            points: [0.1, 0.3, 0.5, 0.7, 0.85, 0.95].map((x) => ({
              x,
              y: +Math.min(99.5, pVal + x * (isRandom ? 3 : 8)).toFixed(1),
            })),
          },
          {
            name: '样本覆盖率',
            dashed: true,
            points: [0.1, 0.3, 0.5, 0.7, 0.85, 0.95].map((x) => ({
              x,
              y: +Math.max(18, 100 - Math.pow(x, 2.2) * (isRandom ? 80 : 42)).toFixed(1),
            })),
          },
        ],
      },
    ]
  }

  // 2. 图像去雾：基线表 + 雾浓度分档 PSNR + PSNR CDF
  if (task === 'image-dehazing') {
    const psnr = metrics.psnr ?? pVal
    const ssim = metrics.ssim ?? 0.88
    return [
      {
        id: 'baselines',
        title: '参照基线对比',
        desc: '同测试集上与经典物理先验（DCP）和轻量网络（AOD-Net）对比',
        kind: 'table',
        columns: [
          { key: 'name', label: '方法' },
          { key: 'psnr', label: 'PSNR (dB)', align: 'right' },
          { key: 'ssim', label: 'SSIM', align: 'right' },
        ],
        rows: [
          { name: `${algoLabel}（当前）`, highlight: true, psnr: psnr.toFixed(2), ssim: ssim.toFixed(4) },
          { name: 'AOD-Net 基线', psnr: (22.4).toFixed(2), ssim: '0.8510' },
          { name: '暗通道先验 (DCP)', psnr: (18.9).toFixed(2), ssim: '0.7940' },
        ],
      },
      {
        id: 'by-haze',
        title: '按雾浓度（β）的 PSNR 表现',
        desc: '不同散射系数下的图像复原质量对比',
        kind: 'bar',
        unit: ' dB',
        maxValue: 35,
        items: [
          { label: '轻雾 (β<1.3)', value: +(psnr + 2.6).toFixed(2), highlight: true },
          { label: '中雾 (1.3≤β<1.75)', value: +psnr.toFixed(2) },
          { label: '浓雾 (β≥1.75)', value: +Math.max(10, psnr - 3.1).toFixed(2) },
        ],
      },
      {
        id: 'psnr-cdf',
        title: '单图 PSNR 累计分布 (CDF)',
        desc: '反映测试集图像复原质量的稳定性与尾部表现',
        kind: 'cdf',
        xLabel: 'PSNR',
        xUnit: ' dB',
        p50: +psnr.toFixed(1),
        p90: +(psnr + 3.4).toFixed(1),
        points: [0, 1, 2, 3, 4, 5, 6, 7, 8].map((i) => ({
          x: +(Math.max(8, psnr - 6) + i * 1.6).toFixed(1),
          y: +[2, 9, 22, 41, 62, 79, 91, 97, 100][i],
        })),
      },
    ]
  }

  // 3. 目标检测：基线表 + PR 曲线 + 不同 IoU 阈值 AP
  if (task === 'object-detection') {
    const map50 = metrics.map50 ?? pVal
    const map = metrics.map ?? +(map50 * 0.72).toFixed(2)
    return [
      {
        id: 'baselines',
        title: '检测基线对比',
        kind: 'table',
        columns: [
          { key: 'name', label: '方法' },
          ...bench.metrics.slice(0, 4).map((m) => ({ key: m.key, label: m.label, align: 'right' as const })),
        ],
        rows: [
          {
            name: `${algoLabel}（当前）`,
            highlight: true,
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(metrics[m.key], m.unit)])),
          },
          {
            name: 'YOLOv8s 通用基线',
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(Math.max(45, (metrics[m.key] ?? 75) - 3.8), m.unit)])),
          },
        ],
      },
      {
        id: 'pr-curve',
        title: 'Precision-Recall 曲线（IoU@0.5）',
        desc: '不同置信度阈值下的精确率与召回率权衡',
        kind: 'line',
        xLabel: 'Recall',
        xUnit: '%',
        yLabel: 'Precision',
        yUnit: '%',
        series: [
          {
            name: `${algoLabel}（当前）`,
            points: [10, 25, 40, 55, 70, 82, 92].map((x, idx) => ({
              x,
              y: +Math.max(15, Math.min(99, map50 + 10 - idx * idx * 0.9)).toFixed(1),
            })),
          },
          {
            name: '基线模型',
            dashed: true,
            points: [10, 25, 40, 55, 70, 82, 92].map((x, idx) => ({
              x,
              y: +Math.max(12, Math.min(96, map50 + 4 - idx * idx * 1.1)).toFixed(1),
            })),
          },
        ],
      },
      {
        id: 'iou-bars',
        title: '不同 IoU 阈值下的 mAP',
        desc: '检验检测框定位精度随阈值收紧的衰减情况',
        kind: 'bar',
        unit: '%',
        maxValue: 100,
        items: [
          { label: 'IoU = 0.50', value: +map50.toFixed(1), highlight: true },
          { label: 'IoU = 0.65', value: +Math.max(10, map50 * 0.86).toFixed(1) },
          { label: 'IoU = 0.75', value: +Math.max(8, map50 * 0.74).toFixed(1) },
          { label: 'IoU = 0.85', value: +Math.max(5, map50 * 0.52).toFixed(1) },
          { label: 'mAP@[.5:.95]', value: +map.toFixed(1) },
        ],
      },
    ]
  }

  // 4. 服务器故障检测：基线表 + 阈值扫描 + 检测时延 CDF
  if (task === 'server-fault') {
    const f1 = metrics.fault_f1 ?? pVal
    const delay = metrics.detect_delay_min ?? 2.3
    return [
      {
        id: 'baselines',
        title: '参照基线（同测试集、同口径）',
        desc: '与不报警基线及静态阈值告警对比，验证算法是否带来真实增益',
        kind: 'table',
        columns: [
          { key: 'name', label: '方法' },
          ...bench.metrics.slice(0, 4).map((m) => ({ key: m.key, label: m.label, align: 'right' as const })),
        ],
        rows: [
          {
            name: `${algoLabel}（当前）`,
            highlight: true,
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(metrics[m.key], m.unit)])),
          },
          {
            name: '静态阈值告警（规则基线）',
            ...Object.fromEntries(
              bench.metrics.slice(0, 4).map((m) => [
                m.key,
                fmtVal(m.higherIsBetter ? Math.max(35, (metrics[m.key] ?? 65) - 18) : (metrics[m.key] ?? 4) + 6, m.unit),
              ]),
            ),
          },
          {
            name: '全判正常（不报警）',
            ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, m.key === 'false_alarm_rate' ? '0.00%' : '0.00'])),
          },
        ],
      },
      {
        id: 'threshold-sweep',
        title: '阈值扫描（逐分钟故障概率）',
        desc: '不同报警阈值下的故障检测 F1 与正常窗口误报率变化',
        kind: 'line',
        xLabel: '报警阈值',
        yLabel: '比例',
        yUnit: '%',
        series: [
          {
            name: '故障检测 F1',
            points: [0.1, 0.25, 0.4, 0.5, 0.65, 0.8, 0.9].map((x) => ({
              x,
              y: +Math.max(20, f1 - Math.abs(x - 0.5) * 48).toFixed(1),
            })),
          },
          {
            name: '误报率',
            dashed: true,
            points: [0.1, 0.25, 0.4, 0.5, 0.65, 0.8, 0.9].map((x) => ({
              x,
              y: +Math.max(0.4, 38 * Math.pow(1 - x, 2.1)).toFixed(1),
            })),
          },
        ],
      },
      {
        id: 'delay-cdf',
        title: '故障检测时延累计分布 (CDF)',
        desc: '从故障起点到首次触发报警的分钟数分布（越靠左越快）',
        kind: 'cdf',
        xLabel: '检测时延',
        xUnit: ' 分钟',
        p50: +delay.toFixed(1),
        p90: +(delay * 2.1).toFixed(1),
        points: [0, 1, 2, 3, 5, 8, 12, 18].map((x, idx) => ({
          x,
          y: +[14, 34, 52, 68, 82, 91, 97, 100][idx],
        })),
      },
    ]
  }

  // 5. 新能源功率预测：基线表 + 24h 日内出力对齐曲线 + 误差 CDF
  if (task === 'power-forecast') {
    const acc = metrics.accuracy_rate ?? pVal
    const nrmse = metrics.nrmse ?? +(100 - acc).toFixed(2)
    return [
      {
        id: 'baselines',
        title: '参照基线（同考核口径）',
        desc: '按装机容量归一化，与「NWP + 名义功率曲线」及「持续法」对比',
        kind: 'table',
        columns: [
          { key: 'name', label: '方法' },
          { key: 'acc', label: '考核准确率', align: 'right' },
          { key: 'nrmse', label: 'NRMSE', align: 'right' },
        ],
        rows: [
          { name: `${algoLabel}（当前）`, highlight: true, acc: `${acc.toFixed(2)}%`, nrmse: `${nrmse.toFixed(2)}%` },
          { name: 'NWP + 名义功率曲线', acc: `${Math.max(55, acc - 6.8).toFixed(2)}%`, nrmse: `${(nrmse + 6.8).toFixed(2)}%` },
          { name: '持续法（次日 = 前一天）', acc: `${Math.max(48, acc - 12.4).toFixed(2)}%`, nrmse: `${(nrmse + 12.4).toFixed(2)}%` },
        ],
      },
      {
        id: 'diurnal',
        title: '24 小时日内平均出力对齐曲线',
        desc: '测试集各时段真实出力与算法预测曲线对比',
        kind: 'line',
        xLabel: '时刻',
        xUnit: 'h',
        yLabel: '归一化出力',
        yUnit: '%',
        series: [
          {
            name: '实测出力',
            points: [0, 3, 6, 9, 12, 15, 18, 21, 23].map((h) => ({
              x: h,
              y: +(18 + 52 * Math.sin((h / 24) * Math.PI)).toFixed(1),
            })),
          },
          {
            name: `${algoLabel} 预测`,
            points: [0, 3, 6, 9, 12, 15, 18, 21, 23].map((h) => ({
              x: h,
              y: +(18 + 52 * Math.sin((h / 24) * Math.PI) + (r() - 0.5) * (isRandom ? 18 : 6)).toFixed(1),
            })),
          },
          {
            name: 'NWP 名义曲线基线',
            dashed: true,
            points: [0, 3, 6, 9, 12, 15, 18, 21, 23].map((h) => ({
              x: h,
              y: +(21 + 46 * Math.sin((h / 24) * Math.PI)).toFixed(1),
            })),
          },
        ],
      },
      {
        id: 'err-cdf',
        title: '逐小时绝对误差累计分布 (CDF)',
        desc: '归一化绝对误差分布（越靠左代表误差越小）',
        kind: 'cdf',
        xLabel: '归一化误差',
        xUnit: '%',
        p50: +(nrmse * 0.65).toFixed(1),
        p90: +(nrmse * 1.75).toFixed(1),
        points: [0, 2, 4, 7, 10, 15, 22, 30].map((x, idx) => ({
          x,
          y: +[8, 26, 48, 69, 83, 93, 98, 100][idx],
        })),
      },
    ]
  }

  // 6. 通用兜底（OCR / 分割 / 信号处理 / 优化求解 / 自定义）
  return [
    {
      id: 'baselines',
      title: '基线对比',
      kind: 'table',
      columns: [
        { key: 'name', label: '方法' },
        ...bench.metrics.slice(0, 4).map((m) => ({ key: m.key, label: m.label, align: 'right' as const })),
      ],
      rows: [
        {
          name: `${algoLabel}（当前）`,
          highlight: true,
          ...Object.fromEntries(bench.metrics.slice(0, 4).map((m) => [m.key, fmtVal(metrics[m.key], m.unit)])),
        },
        {
          name: '默认参考基线',
          ...Object.fromEntries(
            bench.metrics.slice(0, 4).map((m) => [
              m.key,
              fmtVal(m.higherIsBetter ? Math.max(20, (metrics[m.key] ?? 75) - 6.5) : (metrics[m.key] ?? 10) + 4.5, m.unit),
            ]),
          ),
        },
      ],
    },
    {
      id: 'score-cdf',
      title: `单样本 ${primary?.label ?? '得分'} 分布 (CDF)`,
      desc: '测试集样本表现的累计分布统计',
      kind: 'cdf',
      xLabel: primary?.label ?? '得分',
      xUnit: primary?.unit ?? '',
      p50: +pVal.toFixed(1),
      p90: +Math.min(100, pVal + 8.5).toFixed(1),
      points: [0, 1, 2, 3, 4, 5, 6].map((i) => ({
        x: +(Math.max(0, pVal - 15) + i * 4.5).toFixed(1),
        y: +[5, 16, 36, 58, 79, 93, 100][i],
      })),
    },
  ]
}
