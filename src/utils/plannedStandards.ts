/**
 * 尚未接入真实评测后端的任务类型的「规划标准」（前端说明，未实现评测器）。
 * 结构与后端 GET /real-api/standards/{task} 返回的 EvalStandard 一致，评测规则页直接复用同一套展示；
 * 页面上必须标注「规划标准 · 未接入真实评测器」：未上传自定义评测器脚本的基准，评测结果为前端模拟。
 * 数据集列与 src/utils/labels.ts 的 labelSpec 保持一致。
 */
import type { EvalStandard, StandardMetric, TaskType } from '@/types'

const metric = (
  key: string,
  label: string,
  desc: string,
  opts: { unit?: string; higher?: boolean; primary?: boolean } = {},
): StandardMetric => ({
  key,
  label,
  desc,
  unit: opts.unit ?? '%',
  higher_is_better: opts.higher ?? true,
  digits: 2,
  primary_ok: opts.primary ?? false,
  requires_output: null,
  params: [],
  aliases: {},
  known_issue: '',
})

const PLATFORM: StandardMetric[] = [
  metric('latency_ms', '单样本耗时', '预热后逐样本推理耗时的平均值', { unit: 'ms', higher: false }),
  metric('peak_mem_gb', '峰值显存', '推理期间显存占用峰值；CPU 运行时不计', { unit: 'GB', higher: false }),
]

const DIR_NOTE = '目前数据集上传对非时序任务统一使用 images/ 目录存放样本文件（此处为信号 CSV 或算例文件），与图像任务相同'
const NOTE = '规划标准：该任务类型的内置评测器尚未接入真实后端（评测器列表中同类内置评测器为前端模拟）。基准若上传了自定义评测器脚本（evaluator.py），由后端真实执行该脚本；否则评测结果为前端模拟。以下为规划中的接口与指标口径'

const perSample = (entry: string, outputs: EvalStandard['interface']['outputs']): EvalStandard['interface'] => ({
  style: 'per_sample',
  entry,
  outputs,
})

export const PLANNED_STANDARDS: Partial<Record<TaskType, EvalStandard>> = {
  'semantic-segmentation': {
    title: '语义分割标准（规划）',
    version: '0.1.0',
    summary: '逐像素预测类别，按类别统计交并比',
    self_service: false,
    notes: [NOTE],
    interface: perSample('predict(image: H×W×3 uint8) -> {"mask": H×W int}', {
      mask: { shape: 'H×W', required: true, desc: '逐像素类别序号，与真值 PNG 同尺寸；255 表示忽略' },
    }),
    dataset: { data_dir: 'images', label_columns: ['file_name', 'mask_file'] },
    metrics: [
      metric('miou', 'mIoU', '每个类别 IoU = TP ÷ (TP + FP + FN)，在全部测试图的像素上累计后计算，再对出现过的类别取平均；真值为 255 的像素不计', { primary: true }),
      metric('pixel_acc', '像素准确率', '预测类别与真值一致的像素占全部有效像素的比例；类别不均衡时偏高，只作参考'),
    ],
    platformMetrics: PLATFORM,
  },
  'instance-segmentation': {
    title: '实例分割标准（规划）',
    version: '0.1.0',
    summary: '逐实例输出掩码、类别与置信度，按 COCO 口径计算掩码 AP',
    self_service: false,
    notes: [NOTE],
    interface: perSample('predict(image) -> {"instances": [{"label", "score", "mask"}]}', {
      instances: { shape: '[K]', required: true, desc: '每个实例的类别、置信度与二值掩码（RLE 或 H×W）' },
    }),
    dataset: { data_dir: 'images', label_columns: ['file_name', 'mask_file'] },
    metrics: [
      metric('mask_map', 'Mask mAP@[.5:.95]', '按掩码 IoU 匹配，IoU 阈值 0.50~0.95（步长 0.05）下各类别 AP 的平均', { primary: true }),
      metric('mask_map50', 'Mask mAP@0.5', '掩码 IoU ≥ 0.5 记为命中时各类别 AP 的平均'),
    ],
    platformMetrics: PLATFORM,
  },
  'keypoint-detection': {
    title: '关键点检测标准（规划）',
    version: '0.1.0',
    summary: '输出目标框与关键点坐标，按 OKS 计算关键点 AP',
    self_service: false,
    notes: [NOTE, '数据集在目标检测列的基础上，规划增加 keypoints 列：JSON 数组 [x, y, v] × K（v：0 未标注 / 1 遮挡 / 2 可见）'],
    interface: perSample('predict(image) -> {"detections": [{"label", "score", "box", "keypoints"}]}', {
      detections: { shape: '[K]', required: true, desc: '每个目标的类别、置信度、框（归一化 xywh）与关键点 [x, y, score] × K' },
    }),
    dataset: { data_dir: 'images', label_columns: ['file_name', 'label', 'x_min', 'y_min', 'x_max', 'y_max'] },
    metrics: [
      metric('oks_ap', 'OKS AP@[.5:.95]', '按目标关键点相似度 OKS 匹配预测与真值，OKS 阈值 0.50~0.95 下 AP 的平均（COCO 关键点口径）', { primary: true }),
      metric('pck', 'PCK@0.2', '与真值距离不超过目标框对角线 20% 的可见关键点占比'),
    ],
    platformMetrics: PLATFORM,
  },
  'signal-processing': {
    title: '信号处理标准（规划）',
    version: '0.1.0',
    summary: '输入一段多通道采样信号，输出状态类别（如设备故障诊断）',
    self_service: false,
    notes: [NOTE, DIR_NOTE],
    interface: {
      style: 'batch',
      entry: 'predict_batch(signals: [N, T, C], meta: list[dict]) -> [N]',
      outputs: { label: { shape: '[N]', required: true, desc: '每段信号的类别名，须在训练集出现过的类别内' } },
    },
    dataset: { data_dir: 'images', label_columns: ['file_name', 'label'] },
    metrics: [
      metric('accuracy', '准确率', '预测类别与真值一致的信号段占比', { primary: true }),
      metric('macro_f1', 'Macro-F1', '各类别 F1 的算术平均，不受类别样本数影响'),
    ],
    platformMetrics: PLATFORM,
  },
  optimization: {
    title: '优化求解标准（规划）',
    version: '0.1.0',
    summary: '对每个算例给出可行解，平台复算目标值并与已知最优值比较',
    self_service: false,
    notes: [NOTE, '平台按算法给出的解复算目标值并检查约束，不采信算法自报的目标值', DIR_NOTE],
    interface: perSample('solve(instance: dict, time_limit_s: float) -> {"solution": ...}', {
      solution: { required: true, desc: '可行解（如车辆路径问题的各车路线）' },
    }),
    dataset: { data_dir: 'images', label_columns: ['file_name', 'best_known'] },
    metrics: [
      metric('gap', '最优间隙', '|复算目标值 − 已知最优值| ÷ |已知最优值| × 100%（最小化与最大化问题都按「离最优还差多少」计），不可行算例按 100% 计', { higher: false, primary: true }),
      metric('feasible_rate', '可行率', '满足全部约束的算例占比'),
      metric('solve_time_s', '平均求解时间', '每个算例从调用到返回的平均时长，超过时限按时限计', { unit: 's', higher: false }),
    ],
    platformMetrics: PLATFORM,
  },
}
