# 评测标准设计（草案 v0.1）

> **评测中心变更（2026-12-12）** 当前版本只在浏览器中模拟任务、指标、图表和排行榜。下文涉及后端评测接口、自动评测、评测器执行和相关测试的内容仅为历史设计。现行实现见 `src/mock/evals.ts`、`src/api/index.ts` 和 `tests/evaluation-demo.mjs`。

> 状态：草案 v0.2，第九节的决定已于 2026-11-27 确认，按第十节分阶段实施。相关文档：[eval-tasks.md](eval-tasks.md)（评测任务现状）。

## 一、要解决的问题

现在新增一个评测基准时，平台里有三处地方各自描述“这个评测算什么”，彼此没有约束：

| 位置 | 内容 | 问题 |
| --- | --- | --- |
| 后端 `server_fault_std.py` / `power_forecast_std.py` 的 `METRICS` | 时序标准的指标表 | 只有两个时序任务有；图像任务的指标写死在 `custom_registry.run_unified_evaluation` 的 if 分支里 |
| 前端 `mock/evaluators.ts`（`STD_SERIES_EVALUATORS` 等）与 `NewBenchmarkView` 的 `PRESETS` | 评测器“支持的指标” | 与后端重复维护；改了一边另一边不知道 |
| 创建基准表单里手填的 `metrics`（key / 名称 / 方向 / 单位 / 主指标） | 基准实际展示和排序的指标 | key 是自由文本，填错了排行榜那一列就是空的，平台不会报错 |

可视化同样是写死的：服务器故障、功率预测各有一个专用组件（`SfEvalViz`、`PfEvalViz`），后端结果里也各有一个专用字段（`vizServerFault`、`vizPowerForecast`）。自定义评测器（`evaluator.py`）只能返回数字，没有可视化，也没有样本展示。

## 二、核心原则

1. **“能算什么”由代码声明，“展示什么、怎么排”由表单配置。** 指标的计算方式千差万别，只能写在评测器代码里；但代码要同时**声明**自己能输出哪些指标、哪些可视化面板、哪些样本视图。基准表单只能在这些声明里做选择，不能手填 key。
2. **评测器只依赖标准，不依赖算法包的文件结构。** 每个标准规定一份算法接口；平台负责按接口调用算法、把输出整理成标准格式，评测器只拿到“标准化后的预测 + 真值”。所以任意符合标准的算法都能在任意符合标准的基准上评测（时序标准已经是这样做的）。
3. **单一来源。** 指标、面板、参数的定义只在后端标准里写一次，前端通过接口读取，不再各写一份。
4. **规则变化即新建基准。** 影响排名的配置（指标集合、主指标、评测参数）在基准有成绩后冻结；只影响展示的配置（显示名称、面板勾选）可以随时改。

## 三、三个概念

```
评测标准 EvalStandard（每个任务类型一个，有版本）
  ├─ 算法接口：算法要实现什么函数、输入输出长什么样
  ├─ 数据集格式：labels.csv 必需列、数据目录（images/ 或 series/）
  ├─ 指标目录 METRICS：能算出的全部指标（含方向、单位、精度）
  ├─ 面板目录 PANELS：能提供的全部可视化面板（含类型、所需数据）
  ├─ 样本视图 SAMPLES：能展示哪种样本（是否含测试集内容）
  ├─ 参数 PARAMS：评测时可调的参数及默认值
  └─ evaluate(ctx) -> EvalResult

评测基准 Benchmark = 数据集测试集@版本 + 标准@版本 + 基准配置 BenchmarkConfig
  └─ 基准配置：从标准的目录里勾选指标 / 主指标 / 排行榜规则 / 面板 / 样本展示 / 参数取值

评测任务 EvalRun = 算法@版本 × 基准 → EvalResult（按基准配置裁剪后展示）
```

“评测器”就是标准的 `evaluate` 实现。自定义评测器 = 一个遵守同一契约、自带声明的 Python 文件，用来覆盖或扩展内置实现。

## 四、标准的声明格式（后端）

每个标准是一个 Python 模块，放在 `backend/standards/` 下。以服务器故障检测为例（字段取自现有 `server_fault_std.py`）：

```python
# backend/standards/server_fault.py
TASK = "server-fault"
VERSION = "1.0.0"
TITLE = "服务器运行故障检测标准"

INTERFACE = {
    "style": "batch",                         # batch：一次给整批窗口；per_sample：逐条调用
    "entry": "predict_batch(raw: [N, 60, 8], specs: list[dict]) -> dict",
    "outputs": {
        "fault_prob": {"shape": "[N, 60]", "range": [0, 1], "required": True},
        "state":      {"shape": "[N, 60]", "required": False},
        "warn_prob":  {"shape": "[N, 60]", "range": [0, 1], "required": False},
    },
}

DATASET = {
    "data_dir": "series",                     # images/ 或 series/
    "label_columns": ["file_name", "label", "server", "role", "onset_min", "state_seq", "warn_seq"],
    "meta_required": ["machines"],
}

METRICS = [
    # key, 名称, 方向, 单位, 小数位, 说明, 是否可作主指标, 依赖哪个可选输出
    Metric("fault_f1", "逐分钟故障检测 F1", higher_is_better=True, unit="%", digits=1, primary_ok=True,
           desc="连续 ≥3 分钟判为故障后按分钟计算 F1"),
    Metric("fault_auc", "故障检测 AUC", True, "%", 1),
    Metric("state_macro_f1", "故障类型 Macro-F1", True, "%", 1, requires_output="state"),
    Metric("event_recall", "故障事件检出率", True, "%", 1),
    Metric("false_alarm_rate", "正常窗口误报率", False, "%", 1),
    Metric("detect_delay_min", "平均检测时延", False, "分钟", 2),
    Metric("warn_auc", "10 分钟预警 AUC", True, "%", 1, requires_output="warn_prob"),
]

PANELS = [
    # id, 标题, 类型, 说明, 是否含测试集内容（厂商不可见）
    Panel("case_windows", "典型样本逐分钟预测", kind="series-window", exposes_test_data=True),  # 管理员、演示账号可见
    Panel("onset_aligned", "故障起点对齐曲线", kind="line"),
    Panel("threshold_sweep", "阈值扫描与误报率", kind="line"),
    Panel("delay_cdf", "检测时延 CDF", kind="cdf"),
    Panel("training_curve", "训练曲线", kind="line", source="algorithm"),  # 来自算法训练记录，不是评测
]

SAMPLES = None                                 # 时序标准用 case_windows 面板代替样本列表
PARAMS = [Param("min_fault_run", "故障最短持续分钟", type="int", default=3, min=1, max=10)]

def evaluate(ctx: EvalContext) -> EvalResult: ...
```

`Metric` / `Panel` / `Param` / `EvalContext` / `EvalResult` 定义在 `backend/standards/base.py`，所有标准共用。

### 4.1 评测结果契约 EvalResult

```python
EvalResult(
    metrics={"fault_f1": 86.7, ...},           # 必须覆盖基准选中的全部指标，值必须是有限数
    groups=[{"group": "CPU过载", "metrics": {...}}],   # 分组结果，取代现在的 perClass / perClassLabel
    group_label="按故障类型",
    panels={"onset_aligned": {...}, ...},       # 只需返回基准勾选的面板，键必须在 PANELS 里
    samples=[...],                              # 样本列表（图像任务的错误样本等），按 SAMPLES 声明的视图渲染
)
```

平台在写回评测记录前统一校验：

- 选中的指标缺失、为 NaN/Inf → 评测判为 failed，错误信息写明是哪个指标（同时解决 BACKLOG B6：算法输出含 NaN 导致指标虚高）。
- 返回了未声明的指标或面板 → 记一条 `[warn]` 日志并丢弃，不写入结果。
- 耗时、单样本延迟、显存峰值、硬件仍由平台测量，不由评测器自报。

### 4.2 带参数的指标

有些指标本身带参数，同一个定义按参数取值得到不同的具体指标，例如：

| 指标定义 | 参数 | 具体指标示例 |
| --- | --- | --- |
| Top-K 准确率（分类） | `k`：取概率最高的 K 个标签，真值在其中即算对 | `top_k_acc@k=1`（即现在的 `top1`）、`top_k_acc@k=5` |
| mAP（检测） | `iou`：判为命中的 IoU 阈值 | `map@iou=0.5`（现在的 `map50`）、`map@iou=0.75` |
| 故障检测 F1（时序） | `threshold`：故障概率判定阈值 | `fault_f1@threshold=0.5` |

声明方式：

```python
Metric("top_k_acc", "Top-{k} 准确率", True, "%", 1, primary_ok=True,
       params=[Param("k", "K", type="int", default=1, min=1, max=10)])
```

- 基准配置里同一个指标定义可以按不同参数选多次（例如同时展示 Top-1 和 Top-5），每个具体指标有稳定的 key（`top_k_acc@k=5`），排行榜列名按模板生成（“Top-5 准确率”）。
- 评测器收到的是基准选中的具体指标列表（含参数），按需计算；返回值以具体 key 为键。
- 现有 key 保持兼容：`top1` 等同 `top_k_acc@k=1`，`map50` 等同 `map@iou=0.5`，已有成绩不需要重算。
- 指标参数属于影响排名的配置，基准有成绩后冻结。

## 五、算法包：所有任务用同一种结构

回答“是否需要根据算法材料的文件结构写评测器”：**不需要，也不应该。** 算法包的结构全平台统一，差异只在 `algo.yaml` 声明的标准和入口函数签名：

```
<算法>.zip
├─ algo.yaml                 必需：name / version / standard（如 server-fault@1） / entry / framework
├─ predictor.py              必需：实现所选标准的接口（文件名可由 entry 指定）
├─ weights/                  可选：权重、配置
├─ requirements.txt          可选：额外依赖（平台审核后安装）
├─ packageinfo.xml           《算法标准 1.0》描述文件，可由平台表单生成
├─ managementinfo.json       同上
└─ technicalinfo.json        同上
```

- 两种接口风格由标准决定：**逐条**（图像类：`Predictor(model_dir).predict(image_bytes, params) -> dict`）和**整批**（时序类：`predict_batch(inputs, specs) -> dict`）。
- 平台的“运行器”负责：加载包 → 按接口喂测试输入（不含真值）→ 校验输出形状和取值范围 → 交给评测器。评测器看不到算法包。
- 这也解决现在的两处不一致：图像模板入口叫 `predictor.py`、时序模板叫 `algorithm.py`；图像模板带 `algo.yaml`、时序模板不带。

## 六、基准配置（表单）

创建或编辑评测基准时，表单从所选标准的声明里生成，不再有自由填写的指标 key：

| 配置项 | 来源 / 规则 | 冻结 |
| --- | --- | --- |
| 数据集测试集 @版本 | 只列出与标准任务类型一致、已上传测试集的数据集 | 是 |
| 标准 @版本 | 由数据集任务类型确定；同一任务有多个版本时可选 | 是 |
| 评测器 | 默认用标准内置实现；也可上传自定义评测器（见第七节） | 是 |
| 指标 | 从 `METRICS` 勾选并拖动排序；带参数的指标（Top-K、mAP@IoU 等）填写参数，可按不同参数选多次；依赖可选输出的指标会注明“算法未输出该项时显示 —” | 是 |
| 主指标 | 只能从已勾选、`primary_ok` 的指标里选；方向随指标定义 | 是 |
| 并列规则 | 主指标相同时按哪几个指标依次比较（默认按指标顺序） | 是 |
| 参数 | 由 `PARAMS` 生成输入控件，带默认值和范围 | 是 |
| 可视化面板 | 从 `PANELS` 勾选，显示每个面板的说明；`exposes_test_data` 的面板标注“厂商不可见” | 否 |
| 样本展示 | 开 / 关；开启时管理员与演示账号可见，厂商账号永远看不到测试集样本 | 否 |
| 显示名称、说明 | 自由填写 | 否 |

“冻结”指基准有成功评测后不能再改；要改就新建基准（或新版本），旧榜单保留。

## 七、自定义评测器

自定义评测器用于标准内置实现满足不了的场景（例如行业特定指标）。规则：

- 文件仍是 `evaluator.py`，但必须声明 `METRICS`（可选 `PANELS`、`PARAMS`）并实现 `evaluate(ctx) -> EvalResult`，与内置标准相同。
- 上传时平台做三项检查：能导入、声明格式正确、用标准的样例数据跑一次且输出与声明一致。三项都过才能被基准选用。
- 只有管理员能上传（评测器在服务器上执行任意 Python，需要人工把关）。
- 自定义评测器只能在已有标准内使用，不能定义新的算法接口；新任务类型需要新增标准（开发者工作）。

## 八、前端

- 新增 `GET /real-api/standards`（标准目录：接口说明、指标、面板、参数、样本视图）和 `GET /real-api/standards/{task}`。前端删除 `PRESETS`、`STD_SERIES_EVALUATORS` 里重复的指标定义，统一从接口读取。
- 可视化改为**按面板渲染**：平台提供一组通用面板组件，按 `Panel.kind` 渲染：`line`、`bar`、`cdf`、`histogram`、`confusion-matrix`、`series-window`、`image-compare`（去雾前后对比）、`image-boxes`（检测框）、`table`。现有 `SfEvalViz`、`PfEvalViz` 第一步作为“组合面板”整体注册，之后逐步拆成通用面板。
- 评测详情页只显示基准勾选的指标与面板；排行榜列、指标方向、主指标、并列规则都来自基准配置（U2、U3 已经按 `MetricDef` 渲染，基本不用改）。

## 九、已确认的决定（2026-11-27）

1. **标准升级：** 修计算 bug（如 AUC 并列分数）时，在原基准上用新版标准重跑全部成绩，日志写明标准版本；改变指标定义必须新建基准。
2. **Top-K：** 指“带参数的指标”（第 4.2 节），例如 Top-1 / Top-5 准确率，不是排行榜或卡片显示几名。卡片上的前 3 名保持现状，不做配置。
3. **样本与含测试集内容的面板：** 管理员和演示账号可见，厂商账号不可见。这放宽了原角色规则中“测试集内容仅管理员可见”的一条，只针对评测结果里的样本与面板；测试集的浏览与下载仍仅管理员。
4. **综合分：** 暂不做。
5. **时序标准自助上传：** 暂不开放，继续由管理员接入；S6 只统一算法包结构。

## 十、分阶段实施

每阶段独立提交，现有 57 个后端测试必须一直通过，并为新增部分补测试。

| 阶段 | 内容 | 用户可见变化 |
| --- | --- | --- |
| S1 ✅ | `backend/standards/` 包：`base.py`（Metric/Panel/Param/EvalResult，Metric 支持参数）+ 注册表；把 `server_fault_std`、`power_forecast_std` 的 `METRICS` 和图像任务内置指标迁成声明（计算逻辑不动，现有 key 通过别名兼容）；`GET /real-api/standards` | 无 |
| S2 ✅ | 统一结果校验（缺失、NaN/Inf、未声明键），接入 5 条评测通道 | 含 NaN 的算法评测会失败并说明原因 |
| S3 | `BenchmarkConfig` 数据模型；现有基准按当前 `metrics` 自动生成配置；创建基准时后端校验 | 无 |
| S4 | 前端基准表单改为勾选式；删除前端重复的指标定义 | 新建基准不再手填指标 |
| S5 | 通用面板组件；`vizServerFault`/`vizPowerForecast` 改为 `panels`（保留旧字段兼容一版）；面板勾选生效 | 基准可选择展示哪些图表 |
| S6 | 自定义评测器声明与上传校验；算法包统一结构（`algo.yaml` + `standard` 字段），时序模板改名；时序自助上传不开放 | 自定义评测器可以有图表；算法模板统一 |

## 十一、实施记录

- **S1（2026-11-27 完成）**：`backend/standards/`（`base.py` 声明类型、`series.py` 时序标准、`image.py` 图像标准、`registry.py`、`api.py`），`GET /real-api/standards` 与 `GET /real-api/standards/{task}`。时序标准的指标直接读取 `*_std.METRICS`（单一来源）；图像标准的声明由测试在最小测试集上真实运行 `run_unified_evaluation` 校验，输出 key 必须与声明完全一致。
- S1 盘点时发现两处**指标名不副实**（已在声明的 `known_issue` 中如实标注，修复会改变排行榜数值，待决定）：
  1. 目标检测的 `map50` 实为 IoU@0.5 下的 F1，`map` 是 F1 × 0.88 的占位数，都没有计算真正的 mAP；
  2. 统一评测通道的 `peakGpuMemGB` / `peak_mem_gb` 固定写 0.25 GB，并未测量。
- **H6、H7 已修复（2026-11-27）**：检测指标改由 `standards/detection_metrics.py` 计算——按置信度排序贪心匹配、按类别全点插值求 AP，`map50` = mAP@0.5，`map` = mAP@[.5:.95]（COCO 口径），precision / recall 为 IoU 0.5 下全部预测框的统计；统一评测通道的显存峰值改用 `torch.cuda.max_memory_allocated` 实测，无 GPU 或 CPU 推理时不记录（详情页显示「—」）。修复时现有状态中没有检测评测记录、也没有写入 0.25 的记录，因此无需重跑。同时更正 S1 声明中检测框格式：`[x, y, w, h]` 归一化，而不是 `[x_min, y_min, x_max, y_max]`。
- **S2（2026-11-27 完成）**：`standards/validation.py` 的 `validate_metrics`，接入全部 5 条通道（`evals/runners.py` 三个执行函数、`server_fault_api._run_eval`、`power_forecast_api._run_eval`），在写回成功结果之前执行：缺少标准要求的指标、或任何指标为 NaN/Inf/非数值 → 评测判为 failed，错误信息写明指标名；依赖可选输出的指标允许缺失或为 None；未声明的 key 丢弃并在完成日志前写一条 `[warn]`；自定义评测器（S6 前）只检查数值有限。上线前用现有全部 20 条成功记录做了演练：全部通过、无丢弃，现有成绩不受影响。BACKLOG B6（算法输出含 NaN 导致指标虚高）由此在平台层兜底。
