"""server_fault_std 评测指标的单元测试"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server_fault_std as sf  # noqa: E402


def _auc_bruteforce(scores, labels):
    """按定义计算 AUC：正负样本两两比较，正样本分数更高记 1，相等记 0.5"""
    pos = [s for s, y in zip(scores, labels) if y > 0.5]
    neg = [s for s, y in zip(scores, labels) if y <= 0.5]
    total = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return total / (len(pos) * len(neg))


class TestAuc:
    def test_perfect_separation(self):
        assert sf._auc(np.array([0.1, 0.2, 0.8, 0.9]), np.array([0, 0, 1, 1])) == pytest.approx(1.0)

    def test_inverted(self):
        assert sf._auc(np.array([0.9, 0.8, 0.2, 0.1]), np.array([0, 0, 1, 1])) == pytest.approx(0.0)

    def test_single_class_returns_none(self):
        assert sf._auc(np.array([0.1, 0.9]), np.array([1, 1])) is None
        assert sf._auc(np.array([0.1, 0.9]), np.array([0, 0])) is None

    @pytest.mark.parametrize("labels", [[1, 1, 0, 0], [0, 0, 1, 1], [1, 0, 1, 0]])
    def test_all_tied_scores_give_half(self, labels):
        # 分数全部相同时模型没有区分能力，AUC 必须为 0.5，且与样本顺序无关
        assert sf._auc(np.full(4, 0.5), np.array(labels)) == pytest.approx(0.5)

    def test_ties_are_order_independent(self):
        scores = np.array([0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 1.0])
        labels = np.array([1, 0, 0, 1, 0, 1, 1])
        perm = np.array([6, 2, 4, 0, 5, 1, 3])
        assert sf._auc(scores, labels) == pytest.approx(sf._auc(scores[perm], labels[perm]))

    def test_matches_bruteforce_with_heavy_ties(self):
        rng = np.random.default_rng(0)
        for _ in range(20):
            scores = rng.integers(0, 4, size=50) / 3.0
            labels = rng.integers(0, 2, size=50)
            if labels.min() == labels.max():
                continue
            assert sf._auc(scores, labels) == pytest.approx(_auc_bruteforce(scores, labels))


class TestDetectionMetricsKnownAnswers:
    """逐分钟 F1 / 事件检出率 / 误报率 / 检测时延的已知答案测试（参照基线与算法共用同一函数）"""

    @staticmethod
    def _truth():
        y = np.zeros((2, sf.WINDOW), dtype=np.int64)
        y[0, 10:20] = 1  # 窗口 0：第 10~19 分钟 CPU 过载；窗口 1：全程正常
        return y

    def test_完美预测满分(self):
        y = self._truth()
        m, delays, n = sf.detection_metrics((y > 0).astype(float), y)
        assert m == {"fault_f1": 100.0, "event_recall": 100.0, "false_alarm_rate": 0.0, "detect_delay_min": 0.0}
        assert delays == [0] and n == 1

    def test_全判正常为零分(self):
        m, delays, n = sf.detection_metrics(np.zeros((2, sf.WINDOW)), self._truth())
        assert m == {"fault_f1": 0.0, "event_recall": 0.0, "false_alarm_rate": 0.0, "detect_delay_min": 0.0}
        assert delays == [] and n == 1

    def test_晚检出且有误报(self):
        p = np.zeros((2, sf.WINDOW))
        p[0, 13:20] = 1.0  # 晚 3 分钟检出：TP 7、FN 3
        p[1, 0:3] = 1.0  # 正常窗口连续 3 分钟报警：FP 3，且计为窗口误报（达到 MIN_FAULT_RUN）
        # 逐分钟 P = 7/10、R = 7/10 → F1 = 70
        m, delays, _ = sf.detection_metrics(p, self._truth())
        assert m["fault_f1"] == pytest.approx(70.0)
        assert m["event_recall"] == 100.0
        assert m["detect_delay_min"] == 3.0
        assert m["false_alarm_rate"] == 100.0
        assert delays == [3]

    def test_孤立毛刺不计为误报(self):
        p = np.zeros((2, sf.WINDOW))
        p[1, 5:7] = 1.0  # 只连续 2 分钟，不足 MIN_FAULT_RUN
        assert sf.detection_metrics(p, self._truth())[0]["false_alarm_rate"] == 0.0


    def test_窗口开头即故障不计入事件(self):
        y = np.zeros((1, sf.WINDOW), dtype=np.int64)
        y[0, 0:5] = 2  # 窗口开始时故障已在进行，无法衡量检出时延
        m, delays, n = sf.detection_metrics((y > 0).astype(float), y)
        assert n == 0 and delays == [] and m["event_recall"] == 0.0
        assert m["fault_f1"] == 100.0

    def test_有状态码时窗口误报按状态码判定(self):
        y = np.zeros((1, sf.WINDOW), dtype=np.int64)
        p = np.zeros((1, sf.WINDOW))  # 故障概率从不报警
        s = np.zeros((1, sf.WINDOW), dtype=np.int64)
        s[0, 10:14] = 1  # 但状态码连续 4 分钟判为 CPU 过载 → 窗口误报
        assert sf.detection_metrics(p, y, s)[0]["false_alarm_rate"] == 100.0
        assert sf.detection_metrics(p, y)[0]["false_alarm_rate"] == 0.0


class TestThresholdRule:
    def test_阈值与容量规则(self):
        raw = np.zeros((2, sf.WINDOW, len(sf.CHANNELS)))
        raw[0, 3, sf.CHANNELS.index("cpu_pct")] = sf.RULE_THRESHOLDS["cpu_pct"]
        raw[0, 4, sf.CHANNELS.index("cpu_pct")] = sf.RULE_THRESHOLDS["cpu_pct"] - 0.1
        raw[1, 7, sf.CHANNELS.index("disk_io_mbps")] = 0.9 * 2000
        raw[1, 8, sf.CHANNELS.index("disk_io_mbps")] = 0.9 * 2000 - 1
        p = sf.threshold_rule(raw, [{}, {"disk_max_mbps": 2000, "net_max_mbps": 1000}])
        assert np.argwhere(p > 0).tolist() == [[0, 3], [1, 7]]

    def test_未提供规格时用参考容量(self):
        raw = np.zeros((1, sf.WINDOW, len(sf.CHANNELS)))
        raw[0, 0, sf.CHANNELS.index("net_mbps")] = 0.9 * sf.DEFAULT_SPEC["net_max_mbps"]
        assert sf.threshold_rule(raw, [{}])[0, 0] == 1.0

    def test_只看当前分钟满足因果性(self):
        rng = np.random.default_rng(1)
        raw = rng.uniform(0, 1200, size=(3, sf.WINDOW, len(sf.CHANNELS)))
        specs = [sf.DEFAULT_SPEC] * 3
        base = sf.threshold_rule(raw, specs)
        mixed = raw.copy()
        mixed[:, 31:] = rng.uniform(0, 1200, size=mixed[:, 31:].shape)
        assert np.array_equal(sf.threshold_rule(mixed, specs)[:, :31], base[:, :31])
