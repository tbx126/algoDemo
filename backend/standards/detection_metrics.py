"""目标检测指标：按类别计算 AP，再求 mAP（与 PASCAL VOC 2010+ / COCO 的全点插值口径一致）。

框格式：[x, y, w, h]，均为相对图像宽高的 0–1 归一化值（与算法接口一致）。
"""
from __future__ import annotations

from dataclasses import dataclass

COCO_IOU_THRESHOLDS: tuple[float, ...] = tuple(round(0.5 + 0.05 * i, 2) for i in range(10))  # 0.50, 0.55, …, 0.95


@dataclass(frozen=True)
class Box:
    label: str
    box: tuple[float, float, float, float]
    score: float = 1.0


def iou_xywh(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = a[2] * a[3] + b[2] * b[3] - inter
    return inter / union if union > 1e-12 else 0.0


def _match(images: list[tuple[list[Box], list[Box]]], label: str, thr: float) -> tuple[list[bool], int]:
    """把某一类别的全部预测按置信度从高到低与真值贪心匹配。返回每个预测是否命中（按置信度排序后）与该类真值总数。"""
    preds = [(p.score, i, p) for i, (ps, _) in enumerate(images) for p in ps if p.label == label]
    preds.sort(key=lambda t: -t[0])
    gts_by_img = {i: [g for g in gs if g.label == label] for i, (_, gs) in enumerate(images)}
    used = {i: [False] * len(g) for i, g in gts_by_img.items()}
    n_gt = sum(len(g) for g in gts_by_img.values())
    hits: list[bool] = []
    for _, i, p in preds:
        best, best_j = thr, -1
        for j, g in enumerate(gts_by_img[i]):
            if used[i][j]:
                continue
            v = iou_xywh(p.box, g.box)
            if v >= best:
                best, best_j = v, j
        if best_j >= 0:
            used[i][best_j] = True
            hits.append(True)
        else:
            hits.append(False)
    return hits, n_gt


def average_precision(hits: list[bool], n_gt: int) -> float:
    """全点插值 AP：精确率取右侧最大值形成单调包络后，对召回率积分。"""
    if n_gt == 0:
        return 0.0
    tp = fp = 0
    recalls: list[float] = []
    precisions: list[float] = []
    for h in hits:
        tp += h
        fp += not h
        recalls.append(tp / n_gt)
        precisions.append(tp / (tp + fp))
    r = [0.0, *recalls, 1.0]
    p = [0.0, *precisions, 0.0]
    for k in range(len(p) - 2, -1, -1):
        p[k] = max(p[k], p[k + 1])
    return sum((r[k + 1] - r[k]) * p[k + 1] for k in range(len(r) - 1))


def mean_ap(images: list[tuple[list[Box], list[Box]]], thr: float) -> float:
    """某一 IoU 阈值下的 mAP：只对测试集中出现过真值的类别求平均（无真值的类别不计入，与 COCO 一致）。"""
    labels = sorted({g.label for _, gs in images for g in gs})
    if not labels:
        return 0.0
    return sum(average_precision(*_match(images, c, thr)) for c in labels) / len(labels)


def detection_metrics(images: list[tuple[list[Box], list[Box]]]) -> dict[str, float]:
    """返回百分制指标：map50（mAP@0.5）、map（mAP@[.5:.95]）、precision / recall（IoU 0.5，全部预测框）。"""
    tp = n_pred = n_gt = 0
    for c in sorted({b.label for ps, gs in images for b in (*ps, *gs)}):
        hits, gt_c = _match(images, c, 0.5)
        tp += sum(hits)
        n_pred += len(hits)
        n_gt += gt_c
    return {
        "map": round(sum(mean_ap(images, t) for t in COCO_IOU_THRESHOLDS) / len(COCO_IOU_THRESHOLDS) * 100, 2),
        "map50": round(mean_ap(images, 0.5) * 100, 2),
        "precision": round(tp / n_pred * 100, 2) if n_pred else 0.0,
        "recall": round(tp / n_gt * 100, 2) if n_gt else 0.0,
    }
