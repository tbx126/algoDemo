"""把内置资产的状态与元数据转换成前端使用的算法/数据集卡片结构。"""
from __future__ import annotations

import csv
from typing import Literal

from fastapi import HTTPException

from app.paths import OCR_DATA_DIR, DATA_DIR, DEHAZE_DATA_DIR
from app.registry import CLASSES, DEHAZE_ALGOS, CAT, CATALOG, VERSIONS, default
from app.device import hardware_label


def read_cat_dog_rows(part: Literal["train", "test"], limit: int | None = None) -> list[dict]:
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


def _image_card(key, versions, samples):
    info = CATALOG[key]
    folder = default(key).directory.parents[1]
    readme = (folder / "README.md").read_text(encoding="utf8")
    return {
        **{k: v for k, v in info.items() if k not in ("defaultVersion", "order")},
        "readme": readme.replace("{{hardware}}", hardware_label()),
        "algoYaml": (folder / "algo.yaml").read_text(encoding="utf8"),
        "versions": versions,
        "files": [file for v in versions for file in VERSIONS[key][v["version"]].files()],
        "sampleImages": samples,
    }


def _examples(limit):
    train_rows = read_cat_dog_rows("train", limit=limit)
    # 挑 3 张真实图片（猫、狗各取）作为在线推理示例
    cats = [r["url"] for r in train_rows if r["label"] == "猫"][:2]
    dogs = [r["url"] for r in train_rows if r["label"] == "狗"][:1]
    return [cats[0], dogs[0], cats[1]] if len(cats) >= 2 and dogs else [r["url"] for r in train_rows[:3]]


def build_cat_dog_algorithm(state: dict) -> dict:
    return _image_card(CAT, state["versions"], _examples(24))


def build_random_algorithm() -> dict:
    key = "Admin/random"
    return _image_card(key, [default(key).load_state()], _examples(12))


def build_cat_dog_dataset(meta: dict) -> dict:
    tr = meta["train"]
    te = meta["test"]
    train_rows = read_cat_dog_rows("train", limit=24)
    test_rows = read_cat_dog_rows("test", limit=6)

    readme = f"""# cat-dog-dataset

来源于官方 **Microsoft Dogs vs. Cats**（`kagglecatsanddogs_5340.zip`，原始 25,000 张图片），经 Pillow 逐张完整性校验并按图片 SHA-256 去重后，按 80% / 20% 切分为互不重叠的训练集与测试集。仅包含图片与类别标签（`file_name,label`），不含额外场景条件列。

## 组成

| 部分 | 图片数 | 大小 | 说明 |
| --- | --- | --- | --- |
| 训练集 | {tr["files"]} | {tr["sizeBytes"] / (1024 * 1024):.2f} MB | 所有账号可在线浏览与真实打包下载 |
| 测试集 | {te["files"]} | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于算法模拟评测 |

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
    test_rows = read_dehaze_part_rows("test", limit=12)
    ver_tag = (dmeta or {}).get("test", {}).get("contentHash", "")[7:15]
    suffix = f"?v={ver_tag}" if ver_tag else ""
    sample_images = [f"{r['url']}{suffix}" for r in test_rows[:3]]

    return [
        _image_card(key, algo_versions_map[key], sample_images)
        for key in DEHAZE_ALGOS if algo_versions_map.get(key)
    ]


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
| 测试集 | {te["files"]} 对 | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于 PSNR/SSIM 模拟评测 |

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
| 测试集 (`test`) | {te["files"]:,} | {te.get("receipts", "-")} | {te["sizeBytes"] / (1024 * 1024):.2f} MB | **仅管理员可查看与下载**，用于 OCR 算法模拟评测（CER / 整行准确率） |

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
