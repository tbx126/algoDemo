"""上传数据集的校验、分片存储与样本读取。"""
from __future__ import annotations

from pathlib import Path
import csv
import io
import shutil
import tempfile

from PIL import Image

from app.paths import OCR_DATA_DIR, CUSTOM_DATA_ROOT, DATA_DIR as CATDOG_DATA_DIR, DEHAZE_DATA_DIR
from app.upload_state import (
    UPLOAD_LOCK,
    iso_now,
    safe_slug,
    load_custom_state,
    save_custom_state,
)
from services.packages import (
    SERIES_TASKS,
    NON_IMAGE_TASKS,
    SERIES_STANDARDS,
    SERIES_UPLOAD_NOTICE,
    REQUIRED_COLUMNS_BY_TASK,
    sha256_bytes,
    extract_package,
)
from standards import power_forecast as pstd


def validate_dataset_zip(
    zip_bytes: bytes,
    task: str,
    part: str,
    classes: list[str] | None = None,
    expected_columns: list[str] | None = None,
) -> dict:
    checks: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        try:
            extract_package(zip_bytes, tmp)
        except Exception as exc:
            return {
                "ok": False,
                "checks": [{"level": "error", "text": f"ZIP 解压失败：{exc}"}],
                "header": [],
                "previewRows": [],
                "rows": 0,
                "files": 0,
                "classCounts": {},
                "sizeBytes": len(zip_bytes),
                "contentHash": sha256_bytes(zip_bytes),
            }

        csv_path = tmp / "labels.csv"
        if not csv_path.exists():
            return {
                "ok": False,
                "checks": [{"level": "error", "text": "压缩包中未找到 labels.csv（需位于根目录或单层子目录下）"}],
                "header": [],
                "previewRows": [],
                "rows": 0,
                "files": 0,
                "classCounts": {},
                "sizeBytes": len(zip_bytes),
                "contentHash": sha256_bytes(zip_bytes),
            }

        raw_csv = csv_path.read_bytes()
        had_bom = raw_csv.startswith(b"\xef\xbb\xbf")
        try:
            text = raw_csv.decode("utf-8-sig")
        except UnicodeDecodeError:
            return {
                "ok": False,
                "checks": [{"level": "error", "text": "labels.csv 不是有效的 UTF-8 编码，请另存为 UTF-8 CSV"}],
                "header": [],
                "previewRows": [],
                "rows": 0,
                "files": 0,
                "classCounts": {},
                "sizeBytes": len(zip_bytes),
                "contentHash": sha256_bytes(zip_bytes),
            }

        checks.append({
            "level": "ok",
            "text": f"找到 labels.csv，UTF-8 编码{'（带 BOM，已自动兼容）' if had_bom else ''}",
        })

        reader = csv.reader(io.StringIO(text))
        all_rows = [r for r in reader if any(c.strip() for c in r)]
        if len(all_rows) < 2:
            checks.append({"level": "error", "text": "labels.csv 至少需要表头和 1 行数据"})
            return {
                "ok": False,
                "checks": checks,
                "header": all_rows[0] if all_rows else [],
                "previewRows": [],
                "rows": 0,
                "files": 0,
                "classCounts": {},
                "sizeBytes": len(zip_bytes),
                "contentHash": sha256_bytes(zip_bytes),
            }

        header = [h.strip() for h in all_rows[0]]
        data_rows = [[c.strip() for c in r] for r in all_rows[1:]]
        req_cols = REQUIRED_COLUMNS_BY_TASK.get(task, ["file_name", "label"])
        missing_cols = [c for c in req_cols if c not in header]
        if missing_cols:
            checks.append({"level": "error", "text": f"labels.csv 缺少必需列：{', '.join(missing_cols)}"})
        else:
            checks.append({"level": "ok", "text": f"表头校验通过（必需列：{', '.join(req_cols)}）"})

        if expected_columns and header != expected_columns:
            checks.append({
                "level": "error",
                "text": f"表头需与另一分片一致：{','.join(expected_columns)}（当前：{','.join(header)}）",
            })

        # 校验引用的图片文件是否真实存在且可被 Pillow 打开
        fi = header.index("file_name") if "file_name" in header else -1
        ci = header.index("clear_file") if "clear_file" in header else -1
        li = header.index("label") if "label" in header else -1

        unique_files: set[str] = set()
        missing_files: list[str] = []
        broken_images: list[str] = []
        broken_series: list[str] = []
        missing_clears: list[str] = []
        class_counts: dict[str, int] = {}
        unknown_labels: set[str] = set()
        is_image_task = task not in NON_IMAGE_TASKS

        for r in data_rows:
            if fi >= 0 and fi < len(r):
                rel = r[fi].replace("\\", "/")
                if rel not in unique_files:
                    unique_files.add(rel)
                    fp = tmp / rel
                    if not fp.exists():
                        missing_files.append(rel)
                    elif task in SERIES_TASKS:
                        try:
                            SERIES_STANDARDS[task].read_series(fp)
                        except Exception:
                            broken_series.append(rel)
                    elif is_image_task:
                        try:
                            with Image.open(fp) as im:
                                im.verify()
                        except Exception:
                            broken_images.append(rel)
            if ci >= 0 and ci < len(r):
                crel = r[ci].replace("\\", "/")
                cp = tmp / crel
                if not cp.exists():
                    missing_clears.append(crel)
                else:
                    try:
                        with Image.open(cp) as im:
                            im.verify()
                    except Exception:
                        broken_images.append(crel)
            if li >= 0 and li < len(r) and r[li]:
                lbl = r[li]
                class_counts[lbl] = class_counts.get(lbl, 0) + 1
                if classes and lbl not in classes:
                    unknown_labels.add(lbl)

        if missing_files:
            checks.append({"level": "error", "text": f"有 {len(missing_files)} 个 file_name 文件在压缩包中不存在（如 {missing_files[0]}）"})
        else:
            checks.append({"level": "ok", "text": f"labels.csv 引用的 {len(unique_files)} 个数据文件均真实存在于压缩包中"})

        if ci >= 0:
            if missing_clears:
                checks.append({"level": "error", "text": f"有 {len(missing_clears)} 个 clear_file 真值图不存在（如 {missing_clears[0]}）"})
            else:
                checks.append({"level": "ok", "text": f"全部 {len(data_rows)} 组有雾/清晰配对真值图校验通过"})

        if broken_images:
            checks.append({"level": "error", "text": f"发现 {len(broken_images)} 张损坏图片（如 {broken_images[0]}）"})
        elif is_image_task and unique_files:
            checks.append({"level": "ok", "text": "全部图片通过 Pillow 完整性校验"})

        if task in SERIES_TASKS and unique_files:
            if broken_series:
                checks.append({"level": "error", "text": f"有 {len(broken_series)} 个时序 CSV 不符合标准格式（如 {broken_series[0]}），需要的列：{', '.join(SERIES_STANDARDS[task].SERIES_COLUMNS if task == 'server-fault' else pstd.CHANNELS)}"})
            else:
                checks.append({"level": "ok", "text": f"全部 {len(unique_files)} 个时序 CSV 符合标准格式"})
            checks.append({"level": "error", "text": SERIES_UPLOAD_NOTICE})

        if unknown_labels:
            checks.append({"level": "warn", "text": f"labels.csv 包含未在类别表中声明的标签：{', '.join(sorted(unknown_labels)[:5])}"})

        if task == "image-dehazing" and "beta" in header and not class_counts:
            bi = header.index("beta")
            for r in data_rows:
                try:
                    b = float(r[bi])
                    k = "轻雾 (β<1.3)" if b < 1.3 else ("中雾 (1.3≤β<1.75)" if b < 1.75 else "浓雾 (β≥1.75)")
                    class_counts[k] = class_counts.get(k, 0) + 1
                except Exception:
                    pass
        elif task == "ocr" and "category" in header and not class_counts:
            cati = header.index("category")
            for r in data_rows:
                if cati < len(r) and r[cati]:
                    class_counts[r[cati]] = class_counts.get(r[cati], 0) + 1

        ok = not any(c["level"] == "error" for c in checks)
        return {
            "ok": ok,
            "checks": checks,
            "header": header,
            "previewRows": data_rows[:12],
            "rows": len(data_rows),
            "files": len(unique_files),
            "classCounts": class_counts,
            "sizeBytes": len(zip_bytes),
            "contentHash": sha256_bytes(zip_bytes),
        }


def read_custom_dataset_rows(org: str, name: str, part: str, limit: int | None = None) -> list[dict]:
    ds_dir = CUSTOM_DATA_ROOT / safe_slug(org, name) / part
    csv_path = ds_dir / "labels.csv"
    if not csv_path.exists():
        return []
    rows: list[dict] = []
    with csv_path.open("r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, [])
        fi = header.index("file_name") if "file_name" in header else 0
        li = header.index("label") if "label" in header else -1
        for raw_row in reader:
            if not any(c.strip() for c in raw_row):
                continue
            fn = raw_row[fi].replace("\\", "/") if fi < len(raw_row) else ""
            short = fn.split("/")[-1]
            lbl = raw_row[li] if (li >= 0 and li < len(raw_row)) else (raw_row[1] if len(raw_row) > 1 else "")
            rows.append({
                "file_name": fn,
                "label": lbl,
                "url": f"/real-api/datasets/{org}/{name}/files/{part}/{short}",
                "row": raw_row,
            })
            if limit is not None and len(rows) >= limit:
                break
    return rows


def save_custom_dataset_part(
    org: str,
    name: str,
    task: str,
    part: str,
    zip_bytes: bytes,
    note: str,
    created_by: str,
    summary: str = "",
    classes: list[str] | None = None,
    is_new: bool = False,
) -> dict:
    ds_id = f"{org}/{name}"
    slug = safe_slug(org, name)

    with UPLOAD_LOCK:
        st = load_custom_state()
        existing = next((d for d in st["datasets"] if d["id"] == ds_id), None)
        if is_new and existing:
            raise ValueError(f"数据集 {ds_id} 已存在")
        if not is_new and not existing:
            raise ValueError(f"数据集 {ds_id} 不存在")

        other_part = None
        if existing:
            other_part = existing["test"] if part == "train" else existing["train"]
        expected_cols = other_part["columns"] if other_part else None
        use_classes = classes if is_new else existing["classes"]
        use_task = task if is_new else existing["task"]

        val = validate_dataset_zip(zip_bytes, use_task, part, use_classes, expected_cols)
        if not val["ok"]:
            err_msg = "; ".join(c["text"] for c in val["checks"] if c["level"] == "error")
            raise ValueError(f"数据集校验未通过：{err_msg}")

        ds_root = CUSTOM_DATA_ROOT / slug
        part_dir = ds_root / part
        if part_dir.exists():
            shutil.rmtree(part_dir)
        part_dir.mkdir(parents=True, exist_ok=True)
        extract_package(zip_bytes, part_dir)

        prev_part = existing[part] if existing else None
        next_num = int(prev_part["versions"][0]["version"].lstrip("v").split(".")[0]) + 1 if prev_part else 1
        ver_str = f"v{next_num}.0"

        zip_out = ds_root / f"{name}-{part}-{ver_str}.zip"
        zip_out.write_bytes(zip_bytes)
        # 同时维护最新软别名，便于固定 URL 下载
        latest_zip = ds_root / f"{name}-{part}-latest.zip"
        latest_zip.write_bytes(zip_bytes)

        ver_obj = {
            "version": ver_str,
            "createdAt": iso_now(),
            "createdBy": created_by,
            "contentHash": val["contentHash"],
            "sizeBytes": val["sizeBytes"],
            "note": note or ("首个版本" if next_num == 1 else "增量更新"),
            "files": val["files"],
            "rows": val["rows"],
        }

        if is_new:
            final_classes = list(use_classes or sorted(val["classCounts"].keys()))
            part_obj = {
                "name": part,
                "columns": val["header"],
                "versions": [ver_obj],
                "classCounts": val["classCounts"],
            }
            readme = f"""# {name}

{summary}

> 通过平台标准化上传流程真实落盘，支持在线预览、流式下载。

## labels.csv

```
{",".join(val["header"])}
```
"""
            ds_obj = {
                "id": ds_id,
                "org": org,
                "name": name,
                "task": use_task,
                "tags": ["标准化上传", "真实数据集"],
                "summary": summary,
                "readme": readme,
                "classes": final_classes,
                "train": part_obj,
                "test": None,
                "likes": 0,
                "downloads": 0,
                "updatedAt": ver_obj["createdAt"],
                "previewSeed": abs(hash(ds_id)) % 5000,
                "realPreview": {
                    "train": read_custom_dataset_rows(org, name, "train", limit=6),
                    "test": [],
                },
            }
            st["datasets"].insert(0, ds_obj)
            save_custom_state(st)
            return ds_obj
        else:
            assert existing is not None
            if prev_part:
                prev_part["versions"].insert(0, ver_obj)
                prev_part["classCounts"] = val["classCounts"]
            else:
                existing[part] = {
                    "name": part,
                    "columns": val["header"],
                    "versions": [ver_obj],
                    "classCounts": val["classCounts"],
                }
            existing["updatedAt"] = ver_obj["createdAt"]
            existing.setdefault("realPreview", {"train": [], "test": []})
            existing["realPreview"][part] = read_custom_dataset_rows(org, name, part, limit=6)
            save_custom_state(st)
            return existing


def resolve_test_dataset(dataset_id: str) -> tuple[Path, str]:
    """返回 (test_dir, url_prefix)"""
    if dataset_id == "Admin/cat-dog-dataset":
        return CATDOG_DATA_DIR / "test", "/real-api/datasets/Admin/cat-dog-dataset/files/test"
    if dataset_id == "Admin/dehaze-dataset":
        return DEHAZE_DATA_DIR / "test", "/real-api/datasets/Admin/dehaze-dataset/files/test"
    if dataset_id == "Admin/sroie-ocr-dataset":
        return OCR_DATA_DIR / "test", "/real-api/datasets/Admin/sroie-ocr-dataset/files/test"
    org, name = dataset_id.split("/", 1)
    d = CUSTOM_DATA_ROOT / safe_slug(org, name) / "test"
    if not d.exists():
        raise FileNotFoundError(f"数据集 {dataset_id} 尚未上传真实测试集")
    return d, f"/real-api/datasets/{org}/{name}/files/test"
