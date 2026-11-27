"""把内置资产的状态与元数据转换成前端使用的算法/数据集/基准卡片结构。"""
from __future__ import annotations

import csv
from typing import Literal

from fastapi import HTTPException

from app_state import OCR_DATA_DIR, iso_now
from dehaze_registry import DEHAZE_ALGOS, DEHAZE_DATA_DIR, DEHAZE_MODELS_DIR
from model_registry import (
    CLASSES,
    DATA_DIR,
    MODELS_DIR,
    ROOT,
    VERSION_SPECS,
    hardware_label,
)


def read_part_rows(part: Literal["train", "test"], limit: int | None = None) -> list[dict]:
    csv_path = DATA_DIR / part / "labels.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail=f"{part} 不存在")
    rows: list[dict] = []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            fn = row["file_name"]
            short = fn.split("/")[-1]
            rows.append({
                "file_name": fn,
                "label": row["label"],
                "url": f"/real-api/datasets/Admin/cat-dog-dataset/files/{part}/{short}",
            })
            if limit is not None and len(rows) >= limit:
                break
    return rows


def build_real_algorithm(state: dict) -> dict:
    versions = state["versions"]
    evals = state["evals"]
    train_rows = read_part_rows("train", limit=24)
    # 挑 3 张真实图片（猫、狗各取）作为在线推理示例
    cats = [r["url"] for r in train_rows if r["label"] == "猫"][:2]
    dogs = [r["url"] for r in train_rows if r["label"] == "狗"][:1]
    sample_images = [cats[0], dogs[0], cats[1]] if len(cats) >= 2 and dogs else [r["url"] for r in train_rows[:3]]

    files = [
        {"path": "backend/model_registry.py", "size": (ROOT / "model_registry.py").stat().st_size, "kind": "code"},
        {"path": "backend/train_and_eval.py", "size": (ROOT / "train_and_eval.py").stat().st_size, "kind": "code"},
        {"path": "backend/server.py", "size": (ROOT / "server.py").stat().st_size, "kind": "code"},
    ]
    for v in versions:
        spec = VERSION_SPECS.get(v["version"])
        if spec:
            wf = MODELS_DIR / spec.weight_file
            files.append({
                "path": f"weights/{spec.weight_file}",
                "size": wf.stat().st_size if wf.exists() else v["weightsSize"],
                "kind": "weights",
            })

    evaluated_versions = {e["algoVersion"] for e in evals if e["status"] == "succeeded"}
    status_str = lambda v: "已评测" if v in evaluated_versions else "暂未评测"

    readme = f"""# 猫狗图像识别（cat-dog-classifier）

基于 PyTorch 真实训练与部署的猫狗二分类算法，在真实猫狗图像数据集 `Admin/cat-dog-dataset` 上训练，支持在线上传任意图片执行实时前向推理，并可在测试集上发起真实评测。

## 版本路线说明

| 版本 | 技术路线 | 输入尺寸 | 显存占用 | 评测状态 |
| --- | --- | --- | --- | --- |
| `v1.0.0` | ResNet-18 轻量级残差基线（冻结主干微调分类头） | 224×224 | 1.5 GB | {status_str("v1.0.0")} |
| `v2.0.0` | ResNet-50 深层残差网络（解冻顶层块 + 数据增强 + 标签平滑） | 224×224 | 3.2 GB | {status_str("v2.0.0")} |
| `v3.0.0` | ConvNeXt-Tiny 现代卷积主干（256×256 + 余弦退火 + 标签平滑） | 256×256 | 4.0 GB | {status_str("v3.0.0")} |

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/cat-dog-classifier/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0` / `v2.0.0` / `v3.0.0`）、`file`（JPG / PNG 图片）
- 运行设备：{hardware_label()}

```json
{{
  "predictions": [
    {{ "label": "猫", "score": 0.9912 }},
    {{ "label": "狗", "score": 0.0088 }}
  ]
}}
```
"""

    return {
        "id": "Admin/cat-dog-classifier",
        "org": "Admin",
        "name": "cat-dog-classifier",
        "task": "image-classification",
        "business": "other",
        "framework": "PyTorch",
        "selfDeveloped": True,
        "tags": ["真实部署", "基线算法"],
        "summary": "真实 PyTorch 猫狗二分类算法，包含 ResNet-18 (v1.0.0)、ResNet-50 (v2.0.0)、ConvNeXt-Tiny (v3.0.0) 三个真实训练版本，支持实时推理与真实评测。",
        "readme": readme,
        "likes": 12,
        "evalCount": len([e for e in evals if e["status"] == "succeeded"]),
        "updatedAt": state.get("updatedAt", iso_now()),
        "versions": versions,
        "files": files,
        "algoYaml": """name: cat-dog-classifier
version: 3.0.0
task: image-classification
business: other
framework: PyTorch
entry: backend/server.py
classes:
  - 猫
  - 狗
versions:
  v1.0.0: weights/v1.0.0_resnet18.pt
  v2.0.0: weights/v2.0.0_resnet50.pt
  v3.0.0: weights/v3.0.0_convnext_tiny.pt
""",
        "labels": CLASSES,
        "sampleImages": sample_images,
    }


def build_real_dataset(meta: dict) -> dict:
    tr = meta["train"]
    te = meta["test"]
    train_rows = read_part_rows("train", limit=24)
    test_rows = read_part_rows("test", limit=6)

    readme = f"""# cat-dog-dataset

来源于官方 **Microsoft Dogs vs. Cats**（`kagglecatsanddogs_5340.zip`，原始 25,000 张图片），经 Pillow 逐张完整性校验并按图片 SHA-256 去重后，按 80% / 20% 切分为互不重叠的训练集与测试集。仅包含图片与类别标签（`file_name,label`），不含额外场景条件列。

## 组成

| 部分 | 图片数 | 大小 | 说明 |
| --- | --- | --- | --- |
| 训练集 | {tr["files"]} | {tr["sizeBytes"] / (1024 * 1024):.2f} MB | 所有账号可在线浏览与真实打包下载 |
| 测试集 | {te["files"]} | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于算法真实评测 |

## 文件结构

```
train/
├── images/          # 真实 JPEG 照片
└── labels.csv       # file_name,label
test/
├── images/          # 真实 JPEG 照片
└── labels.csv       # file_name,label
```

## labels.csv

一张图一行，`label` 为类别名（`猫` / `狗`）。表头：

```
file_name,label
```
"""

    return {
        "id": "Admin/cat-dog-dataset",
        "org": "Admin",
        "name": "cat-dog-dataset",
        "task": "image-classification",
        "tags": ["猫狗识别", "图像分类", "真实数据集"],
        "summary": f"真实猫狗二分类图像数据集（训练集 {tr['files']} 张 + 测试集 {te['files']} 张），仅保留图片与猫/狗标签，支持真实浏览与 ZIP 下载。",
        "readme": readme,
        "classes": CLASSES,
        "train": {
            "name": "train",
            "columns": ["file_name", "label"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-18T15:00:00+08:00",
                    "createdBy": "admin",
                    "contentHash": tr["contentHash"],
                    "sizeBytes": tr["sizeBytes"],
                    "note": "真实猫狗照片训练集（SHA-256 去重）",
                    "files": tr["files"],
                    "rows": tr["rows"],
                }
            ],
            "classCounts": tr["classCounts"],
        },
        "test": {
            "name": "test",
            "columns": ["file_name", "label"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-18T15:05:00+08:00",
                    "createdBy": "admin",
                    "contentHash": te["contentHash"],
                    "sizeBytes": te["sizeBytes"],
                    "note": "真实猫狗照片测试集（与训练集零重叠）",
                    "files": te["files"],
                    "rows": te["rows"],
                }
            ],
            "classCounts": te["classCounts"],
        },
        "likes": 8,
        "downloads": 24,
        "updatedAt": "2026-11-18T15:05:00+08:00",
        "previewSeed": 1000,
        "realPreview": {
            "train": train_rows[:6],
            "test": test_rows[:6],
        },
    }


def build_real_benchmark(meta: dict) -> dict:
    te = meta["test"]
    return {
        "id": "cat-dog-cls-bench",
        "name": "cat-dog-cls-bench",
        "displayName": "猫狗图像识别评测基准",
        "description": f"基于真实数据集 Admin/cat-dog-dataset 测试集 v1.0（{te['files']} 张真实猫狗照片），执行真实 PyTorch 推理并计算准确率与 Macro F1。",
        "task": "image-classification",
        "datasetId": "Admin/cat-dog-dataset",
        "datasetVersion": "v1.0",
        "split": "test",
        "evaluator": "pytorch-cls-evaluator",
        "evaluatorVersion": "v1.2.0",
        "metrics": [
            {"key": "top1", "label": "准确率", "higherIsBetter": True, "unit": "%", "primary": True},
            {"key": "f1", "label": "Macro F1", "higherIsBetter": True, "unit": "%"},
            {"key": "precision", "label": "精确率", "higherIsBetter": True, "unit": "%"},
            {"key": "recall", "label": "召回率", "higherIsBetter": True, "unit": "%"},
        ],
        "createdAt": "2026-11-18T15:30:00+08:00",
        "org": "Admin",
    }


def build_random_algorithm(state: dict) -> dict:
    evals = [e for e in state["evals"] if e["algorithmId"] == "Admin/random"]
    train_rows = read_part_rows("train", limit=12)
    cats = [r["url"] for r in train_rows if r["label"] == "猫"][:2]
    dogs = [r["url"] for r in train_rows if r["label"] == "狗"][:1]
    sample_images = [cats[0], dogs[0], cats[1]] if len(cats) >= 2 and dogs else [r["url"] for r in train_rows[:3]]

    return {
        "id": "Admin/random",
        "org": "Admin",
        "name": "random",
        "task": "custom",
        "business": "other",
        "framework": "NumPy",
        "tags": ["基线算法"],
        "summary": "全任务通用随机基线算法：无论输入任何内容，按目标任务类型独立随机生成对应格式的输出，可参与任意任务类型的评测基准作为下界对照。",
        "readme": """# 全任务通用随机基线（Admin/random）

无论输入任何内容，输出永远独立随机生成，不依赖输入特征，也不需要 GPU，支持平台全部任务类型。

## 支持的任务输出格式

- **图像识别 / 信号处理**：每次独立随机生成归一化类别概率分布；
- **目标检测 / 关键点 / OCR**：随机生成 2–6 个边界框坐标、类别/文本与置信度；
- **语义分割 / 实例分割**：随机生成多边形掩码区域与类别；
- **功率预测**：随机生成未来 24 小时功率预测序列（MW）；
- **优化求解 / 自定义任务**：随机生成数值与决策输出 JSON。

## 基准评测兼容性

- 可在**任意任务分类的评测基准**上发起评测（不限图像识别）；
- 在 `cat-dog-cls-bench` 上会真实遍历全部 4,993 张测试图逐张随机猜测（理论准确率约 50%），作为各模型版本的下界对照。
""",
        "likes": 0,
        "evalCount": len([e for e in evals if e["status"] == "succeeded"]),
        "updatedAt": "2026-11-20T15:10:00+08:00",
        "versions": [
            {
                "version": "v1.0.0",
                "status": "ready",
                "createdAt": "2026-11-20T15:10:00+08:00",
                "createdBy": "admin",
                "changelog": "初始版本：忽略所有输入，输出完全随机（CPU 零显存）",
                "imageDigest": "sha256:random0000000000000000000000000000000000000000000000000000000001",
                "weightsHash": "sha256:none000000000000000000000000000000000000000000000000000000000000",
                "weightsSize": 0,
                "baseImage": "python:3.12-slim",
                "gpuMem": 0,
                "buildLog": [
                    "[build] 管理员提交 Admin/random v1.0.0（无权重，纯 CPU 随机基线）",
                    "[build] 冒烟测试 …… OK，版本已就绪",
                ],
            }
        ],
        "files": [
            {"path": "algo.yaml", "size": 216, "kind": "config"},
            {"path": "predictor.py", "size": 198, "kind": "code"},
        ],
        "algoYaml": """name: random
version: 1.0.0
task: image-classification
business: other
framework: NumPy
entry: predictor:RandomPredictor
resources:
  gpu_mem: 0GB
  cpu: 1
""",
        "labels": CLASSES,
        "sampleImages": sample_images,
    }


def read_dehaze_part_rows(part: Literal["train", "test"], limit: int | None = None) -> list[dict]:
    csv_path = DEHAZE_DATA_DIR / part / "labels.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail=f"去雾数据集 {part} 不存在")
    rows: list[dict] = []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            fn = row["file_name"]
            short = fn.split("/")[-1]
            beta = float(row.get("beta", 1.5))
            fog_level = "轻雾" if beta < 1.35 else ("中雾" if beta < 1.75 else "浓雾")
            rows.append({
                "file_name": fn,
                "label": f"{fog_level} (β={row.get('beta', '-')}, A={row.get('airlight', '-')})",
                "url": f"/real-api/datasets/Admin/dehaze-dataset/files/{part}/{short}",
                "row": [fn, row["clear_file"], row.get("beta", ""), row.get("airlight", "")],
            })
            if limit is not None and len(rows) >= limit:
                break
    return rows


def build_dehaze_algorithms(dstate: dict, dmeta: dict | None = None) -> list[dict]:
    algo_versions_map = dstate.get("algorithms", {})
    all_evals = dstate.get("evals", [])
    test_rows = read_dehaze_part_rows("test", limit=12)
    ver_tag = (dmeta or {}).get("test", {}).get("contentHash", "")[7:15]
    suffix = f"?v={ver_tag}" if ver_tag else ""
    sample_images = [f"{r['url']}{suffix}" for r in test_rows[:3]]

    results: list[dict] = []
    for algo_id, spec in DEHAZE_ALGOS.items():
        versions = algo_versions_map.get(algo_id, [])
        if not versions:
            continue
        evals = [e for e in all_evals if e["algorithmId"] == algo_id and e["status"] == "succeeded"]

        files = [
            {"path": "backend/dehaze_registry.py", "size": (ROOT / "dehaze_registry.py").stat().st_size, "kind": "code"},
            {"path": "backend/train_dehaze.py", "size": (ROOT / "train_dehaze.py").stat().st_size, "kind": "code"},
        ]
        if spec.weight_file:
            wf = DEHAZE_MODELS_DIR / spec.weight_file
            files.append({
                "path": f"weights/dehaze/{spec.weight_file}",
                "size": wf.stat().st_size if wf.exists() else versions[0]["weightsSize"],
                "kind": "weights",
            })

        hw_desc = "纯 CPU（NumPy + 积分图导向滤波，0 GB 显存）" if spec.arch == "dcp" else f"{hardware_label()}（声明显存 {spec.gpu_mem} GB）"
        weight_line = f"  v1.0.0: weights/dehaze/{spec.weight_file}" if spec.weight_file else "  v1.0.0: none (CPU physical prior)"
        readme = f"""# {spec.display_name}（{algo_id}）

{spec.summary}

## 算法与论文信息

- **技术路线**：{spec.title}
- **代表论文**：{spec.paper}
- **推理框架**：{spec.framework}
- **运行设备**：{hw_desc}
- **训练集 / 评测基准**：`Admin/dehaze-dataset@v1.0` / `dehaze-bench`（PSNR & SSIM）

## 在线推理接口

- 路由：`POST /real-api/algorithms/{algo_id}/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0`）、`file`（JPG / PNG 雾天图片）
- 返回：真实去雾后图像（`outputImage` Base64 Data URL）、耗时与设备信息
"""

        results.append({
            "id": algo_id,
            "org": "Admin",
            "name": spec.name,
            "displayName": spec.display_name,
            "task": "image-dehazing",
            "business": "other",
            "framework": spec.framework,
            "selfDeveloped": spec.arch == "dcp",
            "tags": list(spec.tags),
            "summary": spec.summary,
            "readme": readme,
            "likes": 12 if spec.arch == "deanet" else (9 if spec.arch == "ffanet" else 7),
            "evalCount": len(evals),
            "updatedAt": spec.created_at,
            "versions": versions,
            "files": files,
            "algoYaml": f"""name: {spec.name}
version: {spec.version}
task: image-dehazing
business: other
framework: {spec.framework}
entry: backend/dehaze_registry.py:{spec.arch}
versions:
{weight_line}
""",
            "labels": ["轻雾", "中雾", "浓雾"],
            "sampleImages": sample_images,
        })
    return results


def build_dehaze_dataset(dmeta: dict) -> dict:
    tr = dmeta["train"]
    te = dmeta["test"]
    train_rows = read_dehaze_part_rows("train", limit=6)
    test_rows = read_dehaze_part_rows("test", limit=6)

    readme = f"""# dehaze-dataset（真实场景配对图像去雾数据集）

基于真实自然与城市摄影图像（Pillow 完整性校验 + SHA-256 去重，训练/测试零重叠），按 RESIDE 标准大气散射物理模型：

$$I(x) = J(x) e^{{-\\beta d(x)}} + A \\left(1 - e^{{-\\beta d(x)}}\\right)$$

结合平滑空间景深场 $d(x, y)$ 生成多浓度（轻雾 / 中雾 / 浓雾）有雾-清晰配对图。

## 组成

| 部分 | 配对数 | 大小 | 说明 |
| --- | --- | --- | --- |
| 训练集 | {tr["files"]} 对 | {tr["sizeBytes"] / (1024 * 1024):.2f} MB | 所有账号可在线浏览与真实打包下载 |
| 测试集 | {te["files"]} 对 | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于 PSNR/SSIM 真实评测 |

## labels.csv

```
file_name,clear_file,beta,airlight
```
"""

    return {
        "id": "Admin/dehaze-dataset",
        "org": "Admin",
        "name": "dehaze-dataset",
        "task": "image-dehazing",
        "tags": ["图像去雾", "配对数据集", "PSNR/SSIM", "真实数据集"],
        "summary": f"真实配对图像去雾数据集（训练集 {tr['files']} 对 + 测试集 {te['files']} 对，384×256 RGB），含大气散射系数 β 与大气光 A 标注，支持实时预览与 ZIP 下载。",
        "readme": readme,
        "classes": ["轻雾", "中雾", "浓雾"],
        "train": {
            "name": "train",
            "columns": ["file_name", "clear_file", "beta", "airlight"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-20T10:00:00+08:00",
                    "createdBy": "admin",
                    "contentHash": tr["contentHash"],
                    "sizeBytes": tr["sizeBytes"],
                    "note": f"真实配对图像去雾训练集（{tr['files']} 对有雾/清晰图）",
                    "files": tr["files"],
                    "rows": tr["rows"],
                }
            ],
            "classCounts": tr.get("classCounts", {}),
        },
        "test": {
            "name": "test",
            "columns": ["file_name", "clear_file", "beta", "airlight"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-20T10:05:00+08:00",
                    "createdBy": "admin",
                    "contentHash": te["contentHash"],
                    "sizeBytes": te["sizeBytes"],
                    "note": f"真实配对图像去雾测试集（{te['files']} 对有雾/清晰图，与训练集零重叠）",
                    "files": te["files"],
                    "rows": te["rows"],
                }
            ],
            "classCounts": te.get("classCounts", {}),
        },
        "likes": 9,
        "downloads": 18,
        "updatedAt": "2026-11-20T10:05:00+08:00",
        "previewSeed": 2000,
        "realPreview": {
            "train": train_rows[:6],
            "test": test_rows[:6],
        },
    }


def build_dehaze_benchmark(dmeta: dict) -> dict:
    te = dmeta["test"]
    return {
        "id": "dehaze-bench",
        "name": "dehaze-bench",
        "displayName": "图像去雾标准评测基准（PSNR / SSIM）",
        "description": f"基于真实配对数据集 Admin/dehaze-dataset 测试集 v1.0（{te['files']} 对轻/中/浓雾真实场景图），逐张执行真实去雾推理并计算峰值信噪比（PSNR）与结构相似度（SSIM）。",
        "task": "image-dehazing",
        "datasetId": "Admin/dehaze-dataset",
        "datasetVersion": "v1.0",
        "split": "test",
        "evaluator": "dehaze-psnr-ssim-evaluator",
        "evaluatorVersion": "v1.0.0",
        "metrics": [
            {"key": "psnr", "label": "PSNR", "higherIsBetter": True, "unit": "dB", "primary": True},
            {"key": "ssim", "label": "SSIM", "higherIsBetter": True, "unit": ""},
        ],
        "createdAt": "2026-11-20T10:10:00+08:00",
        "org": "Admin",
    }


def read_ocr_part_rows(part: Literal["train", "test"], limit: int | None = None) -> list[dict]:
    csv_path = OCR_DATA_DIR / part / "labels.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail=f"OCR 数据集 {part} 不存在")
    rows: list[dict] = []
    with csv_path.open("r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            fn = row["file_name"]
            short = fn.split("/")[-1]
            text_gt = row["text"]
            cat = row.get("category", "")
            src_receipt = row.get("source_receipt", "")
            rows.append({
                "file_name": fn,
                "label": text_gt,
                "url": f"/real-api/datasets/Admin/sroie-ocr-dataset/files/{part}/{short}",
                "row": [fn, text_gt, cat, src_receipt],
            })
            if limit is not None and len(rows) >= limit:
                break
    return rows


def build_ocr_dataset(ometa: dict) -> dict:
    tr = ometa["train"]
    te = ometa["test"]
    total_imgs = tr["files"] + te["files"]
    total_receipts = tr.get("receipts", 0) + te.get("receipts", 0)
    train_pool = read_ocr_part_rows("train", limit=60)
    test_pool = read_ocr_part_rows("test", limit=30)

    # 挑选文字清晰、长度适中且覆盖多种语义类别的样本作为首屏预览
    def pick_preview(pool: list[dict], k: int = 6) -> list[dict]:
        chosen: list[dict] = []
        seen_cats: set[str] = set()
        for r in pool:
            txt = r["label"]
            cat = r["row"][2] if len(r.get("row", [])) > 2 else ""
            if 4 <= len(txt) <= 24 and cat not in seen_cats:
                chosen.append(r)
                seen_cats.add(cat)
                if len(chosen) >= k:
                    return chosen
        for r in pool:
            if r not in chosen and 3 <= len(r["label"]) <= 28:
                chosen.append(r)
                if len(chosen) >= k:
                    return chosen
        return pool[:k]

    train_preview = pick_preview(train_pool, 6)
    test_preview = pick_preview(test_pool, 6)

    readme = f"""# sroie-ocr-dataset（ICDAR-2019 SROIE 真实票据 OCR 文本行数据集）

来源于官方 **ICDAR-2019 SROIE**（Scanned Receipts OCR and Information Extraction）公开竞赛真实扫描票据集（共 {total_receipts} 张高分辨率扫描票据）。逐行按人工标注四点坐标裁剪出真实文本行图像（含 2px 上下文留白），经 Pillow 完整性校验、极小噪点过滤与图片 SHA-256 严格去重后，共保留 **{total_imgs:,} 张真实 OCR 文本行图片及其精确 Ground Truth 文字标注**。

训练与测试分片严格按**整张票据维度 80% / 20% 切分**，确保同一张票据不会同时出现在训练集与测试集中，零数据泄漏。

## 组成

| 部分 | 图片数 | 原始票据数 | 大小 | 说明 |
| --- | --- | --- | --- | --- |
| 训练集 (`train`) | {tr["files"]:,} | {tr.get("receipts", "-")} | {tr["sizeBytes"] / (1024 * 1024):.2f} MB | 所有账号可在线浏览与真实打包下载 |
| 测试集 (`test`) | {te["files"]:,} | {te.get("receipts", "-")} | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于 OCR 算法真实评测（CER / 整行准确率） |

## 文件结构

```
train/
├── images/          # 真实裁剪票据文本行 JPEG 图片
└── labels.csv       # file_name,text,category,source_receipt
test/
├── images/          # 真实裁剪票据文本行 JPEG 图片
└── labels.csv       # file_name,text,category,source_receipt
```

## labels.csv

一张裁剪文本行图片一行，`text` 为人工精标文字真值（Ground Truth），`category` 按文本内容分为 `数字与金额`、`日期与编号`、`文本与抬头` 三类，`source_receipt` 记录所属原始扫描票据编号。

```
file_name,text,category,source_receipt
```
"""

    return {
        "id": "Admin/sroie-ocr-dataset",
        "org": "Admin",
        "name": "sroie-ocr-dataset",
        "task": "ocr",
        "tags": ["OCR", "ICDAR-2019", "票据识别", "真实数据集"],
        "summary": f"ICDAR-2019 SROIE 真实扫描票据 OCR 文本行数据集（训练集 {tr['files']:,} 张 + 测试集 {te['files']:,} 张），含人工精标文字真值，支持在线预览与 ZIP 下载。",
        "readme": readme,
        "classes": ["数字与金额", "日期与编号", "文本与抬头"],
        "train": {
            "name": "train",
            "columns": ["file_name", "text", "category", "source_receipt"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-22T23:35:00+08:00",
                    "createdBy": "admin",
                    "contentHash": tr["contentHash"],
                    "sizeBytes": tr["sizeBytes"],
                    "note": f"ICDAR-2019 SROIE 真实文本行训练集（{tr['files']:,} 张，来自 {tr.get('receipts', 0)} 张扫描票据）",
                    "files": tr["files"],
                    "rows": tr["rows"],
                }
            ],
            "classCounts": tr.get("classCounts", {}),
        },
        "test": {
            "name": "test",
            "columns": ["file_name", "text", "category", "source_receipt"],
            "versions": [
                {
                    "version": "v1.0",
                    "createdAt": "2026-11-22T23:36:00+08:00",
                    "createdBy": "admin",
                    "contentHash": te["contentHash"],
                    "sizeBytes": te["sizeBytes"],
                    "note": f"ICDAR-2019 SROIE 真实文本行测试集（{te['files']:,} 张，按票据维度与训练集零重叠）",
                    "files": te["files"],
                    "rows": te["rows"],
                }
            ],
            "classCounts": te.get("classCounts", {}),
        },
        "likes": 11,
        "downloads": 15,
        "updatedAt": "2026-11-22T23:36:00+08:00",
        "previewSeed": 3000,
        "realPreview": {
            "train": train_preview,
            "test": test_preview,
        },
    }
