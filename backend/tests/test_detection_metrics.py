"""目标检测 mAP 计算的已知答案测试（框为归一化 xywh）。"""
import pytest

from standards.detection_metrics import Box, average_precision, detection_metrics, iou_xywh, mean_ap

A = (0.1, 0.1, 0.2, 0.2)


def test_iou_重合为1_不相交为0_半重叠():
    assert iou_xywh(A, A) == pytest.approx(1.0)
    assert iou_xywh(A, (0.5, 0.5, 0.2, 0.2)) == 0.0
    # 宽度方向错开一半：交集 0.1×0.2，并集 0.04+0.04-0.02
    assert iou_xywh(A, (0.2, 0.1, 0.2, 0.2)) == pytest.approx(0.02 / 0.06)


def test_AP_全部命中为1_全部未命中为0_无真值为0():
    assert average_precision([True, True], 2) == pytest.approx(1.0)
    assert average_precision([False, False], 2) == 0.0
    assert average_precision([], 0) == 0.0


def test_AP_全点插值的已知答案():
    # 置信度从高到低：命中、未命中、命中，真值共 3 个
    # P/R 点：(1/3, 1), (1/3, 1/2), (2/3, 2/3)；包络后 AP = 1/3×1 + 1/3×2/3 = 5/9
    assert average_precision([True, False, True], 3) == pytest.approx(5 / 9)


def test_置信度决定匹配顺序_高分误检排在前面会降低AP():
    gt = [Box("人", A)]
    good_first = [([Box("人", A, 0.9), Box("人", (0.6, 0.6, 0.2, 0.2), 0.1)], gt)]
    bad_first = [([Box("人", A, 0.1), Box("人", (0.6, 0.6, 0.2, 0.2), 0.9)], gt)]
    assert mean_ap(good_first, 0.5) == pytest.approx(1.0)
    assert mean_ap(bad_first, 0.5) == pytest.approx(0.5)


def test_类别不同不算命中_mAP只平均有真值的类别():
    images = [
        ([Box("人", A, 0.9), Box("车", (0.5, 0.5, 0.2, 0.2), 0.8)], [Box("人", A), Box("车", (0.5, 0.5, 0.2, 0.2))]),
        ([Box("狗", A, 0.7)], []),  # 测试集里没有「狗」的真值：只算误检，不计入 mAP 的类别平均
    ]
    m = detection_metrics(images)
    assert m["map50"] == 100.0
    assert m["precision"] == pytest.approx(round(2 / 3 * 100, 2))
    assert m["recall"] == 100.0


def test_同一真值只能被命中一次_重复框记为误检():
    images = [([Box("人", A, 0.9), Box("人", A, 0.8)], [Box("人", A)])]
    m = detection_metrics(images)
    assert m["map50"] == 100.0  # 第一个框已达到 R=1、P=1
    assert m["precision"] == 50.0


def test_mAP_5到95_框略偏时低于mAP50():
    shifted = (0.11, 0.1, 0.2, 0.2)  # 交集 0.19×0.2=0.038，并集 0.042，IoU≈0.905：0.50–0.90 共 9 个阈值命中，0.95 未命中
    assert iou_xywh(shifted, A) == pytest.approx(0.038 / 0.042)
    images = [([Box("人", shifted, 0.9)], [Box("人", A)])]
    m = detection_metrics(images)
    assert m["map50"] == 100.0
    assert m["map"] == pytest.approx(90.0)


def test_没有真值也没有预测时全部为0():
    assert detection_metrics([([], [])]) == {"map": 0.0, "map50": 0.0, "precision": 0.0, "recall": 0.0}
