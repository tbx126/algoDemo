"""评测标准的声明类型（设计见 docs/eval-standard-design.md）。

一个评测标准声明它「能算什么」：算法接口、数据集格式、指标目录、可视化面板目录、评测参数。
评测基准只能在这些声明里做选择。S1 阶段只有声明，计算逻辑仍在各自的模块里（见各标准的 evaluator 字段）。
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

ParamType = Literal["int", "float", "bool", "str", "select"]
PanelKind = Literal[
    "line", "bar", "cdf", "histogram", "confusion-matrix", "series-window", "image-compare", "image-boxes", "table", "composite"
]


@dataclass(frozen=True)
class Param:
    """评测参数，或带参数指标的参数。choices 不为空时只能取其中的值。"""

    key: str
    label: str
    type: ParamType
    default: Any
    min: float | None = None
    max: float | None = None
    choices: tuple[Any, ...] = ()
    desc: str = ""


@dataclass(frozen=True)
class Metric:
    """标准能输出的一个指标定义。

    带参数的指标（如 Top-K 准确率）用 params 声明参数，label 中用 {参数名} 占位；
    具体指标的 key 形如 `top_k_acc@k=1`。aliases 把历史 key 映射到具体参数，保证已有成绩不用重算。
    """

    key: str
    label: str
    higher_is_better: bool
    unit: str = ""
    digits: int = 2
    desc: str = ""
    primary_ok: bool = False
    requires_output: str | None = None
    params: tuple[Param, ...] = ()
    aliases: dict[str, dict[str, Any]] = field(default_factory=dict)
    known_issue: str = ""


@dataclass(frozen=True)
class Panel:
    """评测详情页的一个可视化面板。exposes_test_data=True 的面板含测试集内容，厂商账号不可见。"""

    id: str
    title: str
    kind: PanelKind
    data_key: str
    desc: str = ""
    exposes_test_data: bool = False
    source: Literal["evaluation", "algorithm"] = "evaluation"


@dataclass(frozen=True)
class SampleView:
    """评测结果中的样本列表（如错误样本）。样本都含测试集内容：管理员、演示账号可见，厂商不可见。"""

    kind: Literal["image-label", "image-compare", "image-boxes", "text"]
    title: str
    desc: str = ""


@dataclass(frozen=True)
class Standard:
    """一个任务类型的评测标准。"""

    task: str
    version: str
    title: str
    summary: str
    interface: dict[str, Any]
    dataset: dict[str, Any]
    metrics: tuple[Metric, ...]
    evaluator: str
    group_label: str = ""
    panels: tuple[Panel, ...] = ()
    samples: SampleView | None = None
    params: tuple[Param, ...] = ()
    self_service: bool = True
    notes: tuple[str, ...] = ()

    def metric(self, key: str) -> Metric | None:
        """按定义 key 或历史别名查找指标定义。"""
        for m in self.metrics:
            if m.key == key or key in m.aliases:
                return m
        return None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# 平台在所有通道上测量的性能指标（不由评测器计算）
PLATFORM_METRICS: tuple[Metric, ...] = (
    Metric("latency_ms", "单样本平均推理耗时", higher_is_better=False, unit="ms", digits=1,
           desc="平台计时：全部测试样本推理耗时的平均值"),
    Metric("peak_mem_gb", "峰值显存", higher_is_better=False, unit="GB", digits=2,
           desc="平台测量的评测期间显存峰值",
           known_issue="统一评测通道（自助上传的图像算法）目前固定写入 0.25 GB，并未实际测量"),
)
