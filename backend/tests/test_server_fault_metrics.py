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
