import type { EvalStandard, StandardMetric, TaskType } from '@/types'
import { PLANNED_STANDARDS } from './plannedStandards'

const m = (
  key: string,
  label: string,
  desc: string,
  opts: { unit?: string; higher?: boolean; primary?: boolean; digits?: number; requires?: string | null } = {},
): StandardMetric => ({
  key,
  label,
  desc,
  unit: opts.unit ?? '%',
  higher_is_better: opts.higher ?? true,
  digits: opts.digits ?? 2,
  primary_ok: opts.primary ?? false,
  requires_output: opts.requires ?? null,
  params: [],
  aliases: {},
  known_issue: '',
})

const PLATFORM: StandardMetric[] = [
  m('latency_ms', '单样本平均推理耗时', '平台计时：全部测试样本推理耗时的平均值', { unit: 'ms', higher: false, digits: 1 }),
  m('peak_mem_gb', '峰值显存', '评测期间 CUDA 显存峰值；无 GPU 或 CPU 推理时不记录', { unit: 'GB', higher: false, digits: 2 }),
]

/**
 * 离线 Demo 模式下的内置标准快照（与 backend/standards/ 保持一致）。
 * 当后端在线时，getStandard() 优先从 GET /real-api/standards/{task} 读取；后端离线时自动回退至此。
 */
export const LOCAL_STANDARDS: Partial<Record<TaskType, EvalStandard>> = {
  ...PLANNED_STANDARDS,
  'image-classification': {
    title: '图像识别标准',
    version: '1.0.0',
    summary: '逐张图片输出类别概率，按 labels.csv 的 label 列评测',
    self_service: true,
    notes: [],
    interface: {
      style: 'per_sample',
      entry: 'Predictor(model_dir).predict(image_bytes, params) -> dict',
      outputs: { classification: { required: true, desc: '[{label, score}]，按 score 从高到低' } },
    },
    dataset: { data_dir: 'images', label_columns: ['file_name', 'label'] },
    metrics: [
      m('top1', 'Top-1 准确率', '概率最高的标签与真值一致即算正确', { primary: true }),
      m('f1', 'Macro-F1', '各类别 F1 的算术平均'),
      m('precision', '宏平均精确率', '各类别精确率的算术平均'),
      m('recall', '宏平均召回率', '各类别召回率的算术平均'),
    ],
    panels: [
      { id: 'baselines', title: '参照基线对比', kind: 'table', desc: '与随机基线及通用基线的核心指标对比' },
      { id: 'cm', title: '测试集混淆矩阵', kind: 'confusion-matrix', exposes_test_data: true, desc: '按真实类别与预测类别统计样本分布' },
      { id: 'calibration', title: '置信度阈值 — 准确率 / 覆盖率曲线', kind: 'line', desc: '提高置信度阈值时的准确率与覆盖率变化' },
    ],
    params: [],
    platformMetrics: PLATFORM,
  },
  'image-dehazing': {
    title: '图像去雾标准',
    version: '1.0.0',
    summary: '逐张有雾图片输出去雾结果，与 clear_file 对应的清晰图计算 PSNR / SSIM',
    self_service: true,
    notes: [],
    interface: {
      style: 'per_sample',
      entry: 'Predictor(model_dir).predict(image_bytes, params) -> dict',
      outputs: { image: { required: true, desc: '去雾后的图片（PIL Image 或 data URL）' } },
    },
    dataset: { data_dir: 'images', label_columns: ['file_name', 'clear_file'] },
    metrics: [
      m('psnr', 'PSNR', '峰值信噪比 10·log10(1 ÷ MSE)，全部测试图片取平均', { unit: 'dB', primary: true }),
      m('ssim', 'SSIM', '结构相似度（11×11 窗口，RGB 三通道平均），取值 0–1', { unit: '', digits: 4 }),
    ],
    panels: [
      { id: 'baselines', title: '参照基线对比', kind: 'table', desc: '与 DCP / AOD-Net 基线对比' },
      { id: 'by-haze', title: '按雾浓度（β）的 PSNR 表现', kind: 'bar', desc: '轻雾 / 中雾 / 浓雾三档复原质量' },
      { id: 'psnr-cdf', title: '单图 PSNR 累计分布 (CDF)', kind: 'cdf', desc: '测试集单图复原质量稳定性' },
    ],
    params: [],
    platformMetrics: PLATFORM,
  },
  'object-detection': {
    title: '目标检测标准',
    version: '1.0.0',
    summary: '逐张图片输出检测框，IoU ≥ 0.5 且类别一致记为命中',
    self_service: true,
    notes: [],
    interface: {
      style: 'per_sample',
      entry: 'Predictor(model_dir).predict(image_bytes, params) -> dict',
      outputs: { detections: { required: true, desc: '[{label, score, box: [x, y, w, h] 归一化}]' } },
    },
    dataset: { data_dir: 'images', label_columns: ['file_name', 'label', 'x_min', 'y_min', 'x_max', 'y_max'] },
    metrics: [
      m('map', 'mAP@[.5:.95]', 'IoU 阈值 0.50–0.95（步长 0.05）下 mAP 的平均（COCO 口径）', { primary: true }),
      m('map50', 'mAP@50', 'IoU ≥ 0.5 时各类别 AP 的平均', { primary: true }),
      m('precision', '精确率@IoU0.5', '全部检测框中命中的比例'),
      m('recall', '召回率@IoU0.5', '全部真值框中被命中的比例'),
    ],
    panels: [
      { id: 'baselines', title: '检测基线对比', kind: 'table' },
      { id: 'pr-curve', title: 'Precision-Recall 曲线（IoU@0.5）', kind: 'line' },
      { id: 'iou-bars', title: '不同 IoU 阈值下的 mAP', kind: 'bar' },
    ],
    params: [{ key: 'iou', label: '命中 IoU 阈值', type: 'float', default: 0.5, choices: [0.5], desc: '目前固定 0.5' }],
    platformMetrics: PLATFORM,
  },
  ocr: {
    title: 'OCR 文字识别标准',
    version: '1.0.0',
    summary: '逐张图片输出识别文本，与 labels.csv 的 text 列按编辑距离比较',
    self_service: true,
    notes: [],
    interface: {
      style: 'per_sample',
      entry: 'Predictor(model_dir).predict(image_bytes, params) -> dict',
      outputs: { text: { required: true, desc: '识别出的文本' } },
    },
    dataset: { data_dir: 'images', label_columns: ['file_name', 'text'] },
    metrics: [
      m('char_acc', '字符准确率', '(1 − CER) × 100%，低于 0 记为 0', { primary: true }),
      m('exact_acc', '整行准确率', '识别文本与真值完全一致的比例'),
      m('cer', '字符错误率 CER', '全部样本的编辑距离之和 ÷ 真值字符总数', { higher: false }),
    ],
    panels: [
      { id: 'baselines', title: '基线对比', kind: 'table' },
      { id: 'score-cdf', title: '单样本字符准确率分布 (CDF)', kind: 'cdf' },
    ],
    params: [],
    platformMetrics: PLATFORM,
  },
  'server-fault': {
    title: '服务器运行故障检测标准',
    version: '1.0.0',
    summary: '60 分钟 × 8 通道遥测窗口，逐分钟判断故障并预警未来 10 分钟内的故障',
    self_service: false,
    notes: ['时序标准暂不开放厂商自助上传，由管理员接入'],
    interface: {
      style: 'batch',
      entry: 'predict_batch(raw: [N, 60, 8], specs: list[dict]) -> dict',
      outputs: {
        fault_prob: { shape: '[N, 60]', required: true, desc: '逐分钟故障概率' },
        state: { shape: '[N, 60]', required: false, desc: '逐分钟状态码' },
        warn_prob: { shape: '[N, 60]', required: false, desc: '未来 10 分钟内发生故障的概率' },
      },
    },
    dataset: { data_dir: 'series', label_columns: ['file_name', 'label', 'server', 'onset_min'], meta_required: ['machines'] },
    metrics: [
      m('fault_f1', '逐分钟故障检测 F1', '逐分钟故障概率 ≥ 0.5 判为故障后计算 F1', { primary: true, digits: 1 }),
      m('fault_auc', '故障检测 AUC', '逐分钟故障概率 ROC AUC', { digits: 1 }),
      m('state_macro_f1', '故障类型 Macro-F1', '需算法输出 state', { digits: 1, requires: 'state' }),
      m('event_recall', '故障事件检出率', '窗口内新发故障事件的检出比例', { digits: 1 }),
      m('false_alarm_rate', '正常窗口误报率', '全程正常窗口中被连续误报的比例', { higher: false, digits: 1 }),
      m('detect_delay_min', '平均检测时延', '已检出故障事件从起点到首次报警的平均分钟数', { unit: '分钟', higher: false }),
      m('warn_auc', '10 分钟预警 AUC', '需算法输出 warn_prob', { digits: 1, requires: 'warn_prob' }),
    ],
    panels: [
      { id: 'baselines', title: '参照基线（全判正常 / 静态阈值告警）', kind: 'table' },
      { id: 'cases', title: '典型样本：Ground Truth vs 算法预测', kind: 'series-window', exposes_test_data: true },
      { id: 'onset_aligned', title: '故障起点对齐曲线', kind: 'line' },
      { id: 'threshold_sweep', title: '阈值扫描（逐分钟故障概率）', kind: 'line' },
      { id: 'delay_cdf', title: '检测时延累计分布', kind: 'cdf' },
      { id: 'training_curve', title: '训练曲线', kind: 'line', source: 'algorithm' },
    ],
    params: [{ key: 'min_fault_run', label: '故障最短持续分钟', type: 'int', default: 3, min: 1, max: 10 }],
    platformMetrics: PLATFORM,
  },
  'power-forecast': {
    title: '新能源短期功率预测标准',
    version: '2.0.0',
    summary: '输入前 24 小时实测与气象、NWP 预报，预测次日 24 小时出力，按装机容量归一化考核',
    self_service: false,
    notes: ['时序标准暂不开放厂商自助上传，由管理员接入'],
    interface: {
      style: 'batch',
      entry: 'predict_batch(raw: [N, 24, 9], specs: list[dict]) -> [N, 24]',
      outputs: { power_mw: { shape: '[N, 24]', required: true, desc: '逐小时出力预测（MW）' } },
    },
    dataset: { data_dir: 'series', label_columns: ['file_name', 'station', 'value', 'weather'], meta_required: ['stations'] },
    metrics: [
      m('accuracy_rate', '考核准确率', '(1 − NRMSE) × 100%，风电计全天，光伏只计 6:00–19:00', { primary: true, digits: 1 }),
      m('nrmse', '归一化均方根误差 NRMSE', '预测误差除以装机容量后的均方根', { higher: false, digits: 1 }),
      m('nmae', '归一化平均绝对误差 NMAE', '预测误差除以装机容量后的平均绝对值', { higher: false, digits: 1 }),
      m('r2', '决定系数 R²', '各场站考核时段内 R² 的平均值', { digits: 1 }),
      m('peak_err_mw', '日峰值误差', '预测日最大出力与实际最大出力之差的绝对值平均', { unit: 'MW', higher: false }),
      m('qualified_rate', '单日合格率', '单日考核准确率 ≥ 80% 的预测日占比', { digits: 1 }),
      m('skill', '相对 NWP 基线提升', '(1 − 算法 NRMSE ÷ NWP 名义曲线 NRMSE) × 100%', { digits: 1 }),
      m('night_mw', '光伏夜间误报出力', '光伏夜间预测出力绝对值的平均', { unit: 'MW', higher: false }),
    ],
    panels: [
      { id: 'baselines', title: '参照基线（持续法 / NWP 名义曲线）', kind: 'table' },
      { id: 'cases', title: '典型场站样本：Ground Truth vs 算法预测', kind: 'series-window', exposes_test_data: true },
      { id: 'horizon_curve', title: '各预测时刻的归一化 RMSE', kind: 'line' },
      { id: 'diurnal_curve', title: '24 小时日内平均出力对齐曲线', kind: 'line' },
      { id: 'error_cdf', title: '逐小时绝对误差累计分布', kind: 'cdf' },
      { id: 'training_curve', title: '训练与验证收敛曲线', kind: 'line', source: 'algorithm' },
    ],
    params: [{ key: 'qualified_accuracy', label: '单日合格线 (%)', type: 'float', default: 80, min: 0, max: 100 }],
    platformMetrics: PLATFORM,
  },
}
