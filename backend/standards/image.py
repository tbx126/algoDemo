"""图像类标准（自助上传可评测）的声明。

计算逻辑在 custom_registry.run_unified_evaluation 中按任务分支实现；这里如实描述它现在输出什么。
数据集格式见 custom_registry.REQUIRED_COLUMNS_BY_TASK（images/ + labels.csv）。
"""
from __future__ import annotations

from custom_registry import REQUIRED_COLUMNS_BY_TASK
from standards.base import Metric, Param, SampleView, Standard

_PER_SAMPLE = "Predictor(model_dir).predict(image_bytes: bytes, params: dict | None) -> dict"
_EVALUATOR = "custom_registry.run_unified_evaluation"
_ERROR_SAMPLES = SampleView("image-label", "错误样本", "测试图片、真值与算法输出；含测试集内容，厂商账号不可见")


def _dataset(task: str) -> dict:
    return {"data_dir": "images", "label_columns": list(REQUIRED_COLUMNS_BY_TASK[task])}


IMAGE_CLASSIFICATION = Standard(
    task="image-classification",
    version="1.0.0",
    title="图像识别标准",
    summary="逐张图片输出类别概率，按 labels.csv 的 label 列评测",
    interface={
        "style": "per_sample",
        "entry": _PER_SAMPLE,
        "outputs": {"classification": {"required": True, "desc": "[{label, score}]，按 score 从高到低"}},
    },
    dataset=_dataset("image-classification"),
    metrics=(
        Metric("top_k_acc", "Top-{k} 准确率", True, "%", 2, primary_ok=True,
               desc="概率最高的 K 个标签中包含真值即算正确",
               params=(Param("k", "K", "int", 1, choices=(1,),
                             desc="目前只计算 K=1；支持 Top-5 需要评测器读取算法输出的前 K 个标签（S2 之后）"),),
               aliases={"top1": {"k": 1}}),
        Metric("f1", "Macro-F1", True, "%", 2, desc="各类别 F1 的算术平均"),
        Metric("precision", "宏平均精确率", True, "%", 2, desc="各类别精确率（预测为该类的样本中真值也是该类的比例）的算术平均"),
        Metric("recall", "宏平均召回率", True, "%", 2, desc="各类别召回率（真值为该类的样本中被预测为该类的比例）的算术平均"),
    ),
    evaluator=_EVALUATOR,
    group_label="各类别召回率",
    samples=_ERROR_SAMPLES,
)


IMAGE_DEHAZING = Standard(
    task="image-dehazing",
    version="1.0.0",
    title="图像去雾标准",
    summary="逐张有雾图片输出去雾结果，与 clear_file 对应的清晰图计算 PSNR / SSIM",
    interface={
        "style": "per_sample",
        "entry": _PER_SAMPLE,
        "outputs": {"image": {"required": True, "desc": "去雾后的图片（PIL Image 或 data URL）"}},
    },
    dataset=_dataset("image-dehazing"),
    metrics=(
        Metric("psnr", "PSNR", True, "dB", 2, primary_ok=True, desc="峰值信噪比 10·log10(1 ÷ MSE)（像素归一化到 0–1），全部测试图片取平均；与真值完全一致的图片记为上限 50 dB"),
        Metric("ssim", "SSIM", True, "", 4, desc="结构相似度（11×11 窗口，RGB 三通道平均），取值 0–1，全部测试图片取平均"),
    ),
    evaluator=_EVALUATOR,
    group_label="按雾浓度（β）的 PSNR",
    samples=SampleView("image-label", "效果最差的样本", "按 PSNR 从低到高；含测试集内容，厂商账号不可见"),
)


OBJECT_DETECTION = Standard(
    task="object-detection",
    version="1.0.0",
    title="目标检测标准",
    summary="逐张图片输出检测框，IoU ≥ 0.5 且类别一致记为命中",
    interface={
        "style": "per_sample",
        "entry": _PER_SAMPLE,
        "outputs": {"detections": {"required": True, "desc": "[{label, score, box: [x, y, w, h]（相对图像宽高 0–1 归一化）}]；score 缺省按 1.0"}},
    },
    dataset=_dataset("object-detection"),
    metrics=(
        Metric("map", "mAP@[.5:.95]", True, "%", 2, primary_ok=True,
               desc="IoU 阈值 0.50–0.95（步长 0.05）下 mAP 的平均（COCO 口径）"),
        Metric("map50", "mAP@50", True, "%", 2, primary_ok=True,
               desc="IoU ≥ 0.5 时各类别 AP 的平均；AP 按置信度排序后全点插值计算"),
        Metric("precision", "精确率@IoU0.5", True, "%", 2, desc="全部检测框中命中的比例"),
        Metric("recall", "召回率@IoU0.5", True, "%", 2, desc="全部真值框中被命中的比例"),
    ),
    evaluator=_EVALUATOR,
    params=(Param("iou", "命中 IoU 阈值", "float", 0.5, choices=(0.5,), desc="目前固定 0.5"),),
    notes=("检测任务目前没有错误样本与分组结果",),
)


OCR = Standard(
    task="ocr",
    version="1.0.0",
    title="OCR 文字识别标准",
    summary="逐张图片输出识别文本，与 labels.csv 的 text 列按编辑距离比较",
    interface={
        "style": "per_sample",
        "entry": _PER_SAMPLE,
        "outputs": {"text": {"required": True, "desc": "识别出的文本"}},
    },
    dataset=_dataset("ocr"),
    metrics=(
        Metric("char_acc", "字符准确率", True, "%", 2, primary_ok=True, desc="(1 − CER) × 100%，低于 0 记为 0"),
        Metric("exact_acc", "整行准确率", True, "%", 2, desc="识别文本与真值完全一致的比例"),
        Metric("cer", "字符错误率 CER", False, "%", 2, desc="全部样本的编辑距离之和 ÷ 真值字符总数；识别结果比真值长很多时可超过 100%"),
    ),
    evaluator=_EVALUATOR,
    group_label="按文本类别的字符准确率",
    samples=_ERROR_SAMPLES,
)
