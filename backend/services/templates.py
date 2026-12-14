"""生成算法与数据集示例压缩包。"""
from __future__ import annotations

import csv
import io
import json
import zipfile

from PIL import Image, ImageDraw

from app.paths import OCR_DATA_DIR, DATA_ROOT, DATA_DIR as CATDOG_DATA_DIR, DEHAZE_DATA_DIR
from services.packages import SERIES_TASKS, SERIES_STANDARDS, SERIES_UPLOAD_NOTICE


_SERIES_SAMPLE_DIRS = {
    "power-forecast": DATA_ROOT / "wind-solar-power-dataset",
    "server-fault": DATA_ROOT / "server-telemetry-sim",
}


def build_template_dataset_zip(task: str, part: str = "train") -> bytes:
    """生成可直接上传的标准数据集 ZIP 模板"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if task == "image-dehazing" and (DEHAZE_DATA_DIR / "test" / "labels.csv").exists():
            src = DEHAZE_DATA_DIR / "test"
            with (src / "labels.csv").open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            # train 取前 8 组，test 取第 9-14 组，保证零重叠
            slice_rows = rows[:8] if part == "train" else rows[8:14]
            csv_buf = io.StringIO()
            w = csv.writer(csv_buf)
            w.writerow(["file_name", "clear_file", "beta", "airlight"])
            for r in slice_rows:
                hf = r["file_name"]
                cf = r["clear_file"]
                zf.writestr(hf, (src / hf).read_bytes())
                zf.writestr(cf, (src / cf).read_bytes())
                w.writerow([hf, cf, r["beta"], r["airlight"]])
            zf.writestr("labels.csv", csv_buf.getvalue().encode("utf-8"))
        elif task == "image-classification" and (CATDOG_DATA_DIR / "test" / "labels.csv").exists():
            src = CATDOG_DATA_DIR / "test"
            with (src / "labels.csv").open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            cats = [r for r in rows if r["label"] == "猫"]
            dogs = [r for r in rows if r["label"] == "狗"]
            pick = (cats[:5] + dogs[:5]) if part == "train" else (cats[5:9] + dogs[5:9])
            csv_buf = io.StringIO()
            w = csv.writer(csv_buf)
            w.writerow(["file_name", "label"])
            for r in pick:
                hf = r["file_name"]
                zf.writestr(hf, (src / hf).read_bytes())
                w.writerow([hf, r["label"]])
            zf.writestr("labels.csv", csv_buf.getvalue().encode("utf-8"))
        elif task == "ocr" and (OCR_DATA_DIR / "test" / "labels.csv").exists():
            src = OCR_DATA_DIR / "test"
            with (src / "labels.csv").open("r", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            slice_rows = rows[:10] if part == "train" else rows[10:18]
            csv_buf = io.StringIO()
            w = csv.writer(csv_buf)
            w.writerow(["file_name", "text", "category", "source_receipt"])
            for r in slice_rows:
                hf = r["file_name"]
                zf.writestr(hf, (src / hf).read_bytes())
                w.writerow([hf, r["text"], r.get("category", ""), r.get("source_receipt", "")])
            zf.writestr("labels.csv", csv_buf.getvalue().encode("utf-8"))
        elif task in SERIES_TASKS and (_SERIES_SAMPLE_DIRS[task] / "train" / "labels.csv").exists():
            std = SERIES_STANDARDS[task]
            src = _SERIES_SAMPLE_DIRS[task] / "train"
            rows = std.read_labels(_SERIES_SAMPLE_DIRS[task], "train")
            slice_rows = rows[:8] if part == "train" else rows[8:14]
            csv_buf = io.StringIO()
            w = csv.DictWriter(csv_buf, fieldnames=list(std.LABEL_COLUMNS))
            w.writeheader()
            for r in slice_rows:
                zf.writestr(r["file_name"], (src / r["file_name"]).read_bytes())
                w.writerow({k: r[k] for k in std.LABEL_COLUMNS})
            zf.writestr("labels.csv", csv_buf.getvalue().encode("utf-8"))
            meta = std.read_meta(_SERIES_SAMPLE_DIRS[task]) or {}
            spec_key = "stations" if task == "power-forecast" else "machines"
            zf.writestr("meta.example.json", json.dumps({"task": task, spec_key: meta.get(spec_key, {})}, ensure_ascii=False, indent=2).encode("utf-8"))
        else:
            # 通用合成标准图像包（支持 object-detection / classification / custom）
            csv_buf = io.StringIO()
            w = csv.writer(csv_buf)
            if task == "object-detection":
                w.writerow(["file_name", "label", "x_min", "y_min", "x_max", "y_max"])
            else:
                w.writerow(["file_name", "label"])
            offset = 0 if part == "train" else 20
            for i in range(1, 9):
                im = Image.new("RGB", (320, 240), (30 + (i * 25) % 180, 60 + (i * 35) % 160, 110))
                dr = ImageDraw.Draw(im)
                dr.rectangle([60, 50, 220, 180], fill=(230, 180, 60), outline=(255, 255, 255), width=3)
                ib = io.BytesIO()
                im.save(ib, format="JPEG", quality=90)
                rel = f"images/{part}_{offset + i:04d}.jpg"
                zf.writestr(rel, ib.getvalue())
                lbl = "安全帽" if i % 2 == 1 else "人员"
                if task == "object-detection":
                    w.writerow([rel, lbl, 60, 50, 220, 180])
                else:
                    w.writerow([rel, lbl])
            zf.writestr("labels.csv", csv_buf.getvalue().encode("utf-8"))
    return buf.getvalue()


_SERIES_ALGO_TEMPLATES = {
    "power-forecast": '''"""新能源功率预测标准（power_forecast_std）算法接口模板

平台调用方式：predict_batch(raw, specs)
  raw   : numpy 数组 [N, 24, 9]，列顺序为
          hour, wind_speed_ms, irradiance_wm2, temp_c, humidity_pct, pressure_hpa, nwp_wind_ms, nwp_irr_wm2, power_mw
          第 h 行 = 前一天 h 时实测 + 次日 h 时 NWP 预报
  specs : 长度 N 的列表，每项 {"kind": "wind" | "solar", "capacity_mw": float}
返回    : numpy 数组 [N, 24]，次日 0~23 时逐小时功率（MW）
算法拿不到真值。
"""
import numpy as np


def predict_batch(raw: np.ndarray, specs: list[dict]) -> np.ndarray:
    raw = np.asarray(raw, dtype=np.float32)
    out = np.zeros(raw.shape[:2], dtype=np.float32)
    for i, sp in enumerate(specs):
        cap = sp["capacity_mw"]
        if sp["kind"] == "wind":
            v = raw[i, :, 6]
            p = np.where((v < 3) | (v > 25), 0.0, np.where(v >= 12, 1.0, ((np.clip(v, 3, 12) - 3) / 9.0) ** 3))
        else:
            p = np.clip(raw[i, :, 7] / 1000.0 * 0.9, 0.0, 1.0)
        out[i] = cap * p  # 示例：NWP 代入名义功率曲线
    return out
''',
    "server-fault": '''"""服务器故障检测标准（server_fault_std）算法接口模板

平台调用方式：predict_batch(raw, specs)
  raw   : numpy 数组 [N, 60, 8]，列顺序为
          cpu_pct, cpu_temp_c, mem_pct, gpu_pct, gpu_temp_c, gpu_mem_pct, disk_io_mbps, net_mbps
  specs : 长度 N 的列表，每项至少含 {"disk_max_mbps": float, "net_max_mbps": float}
返回    : {"fault_prob": [N, 60], 可选 "state": [N, 60] 标准状态码, 可选 "warn_prob": [N, 60]}
第 t 分钟的输出只能使用第 0..t 分钟的数据。
"""
import numpy as np


def predict_batch(raw: np.ndarray, specs: list[dict]) -> dict:
    raw = np.asarray(raw, dtype=np.float32)
    cpu = raw[:, :, 0] / 100.0
    return {"fault_prob": np.clip((cpu - 0.85) / 0.15, 0.0, 1.0)}  # 示例：只看当前分钟的 CPU 利用率
''',
}


def build_template_algorithm_zip(task: str) -> bytes:
    """生成符合平台统一 S6 算法包契约（algo.yaml + standard + predictor.py）的算法包 ZIP"""
    std_ver = "2.0.0" if task == "power-forecast" else "1.0.0"
    if task in _SERIES_ALGO_TEMPLATES:
        yaml_txt = f"""name: template-{task}
version: v1.0.0
task: {task}
standard: {task}@{std_ver}
framework: PyTorch
entry: predictor.py
"""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("algo.yaml", yaml_txt.encode("utf-8"))
            zf.writestr("predictor.py", _SERIES_ALGO_TEMPLATES[task].encode("utf-8"))
            zf.writestr(
                "README.md",
                (f"# {task} 标准算法模板\n\n实现 `predictor.py` 中的 `predict_batch` 标准接口。\n\n" + SERIES_UPLOAD_NOTICE + "\n").encode("utf-8"),
            )
        return buf.getvalue()
    if task == "image-dehazing":
        code = '''"""标准图像去雾算法模板（可直接上传并通过冒烟测试）"""
import io
import numpy as np
from PIL import Image


class Predictor:
    def __init__(self, model_dir: str):
        self.model_dir = model_dir

    def predict(self, image_bytes: bytes, params: dict | None = None) -> dict:
        with Image.open(io.BytesIO(image_bytes)) as im:
            arr = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0

        # 示例：基于自适应对比度拉伸 + 轻微伽马校正的轻量物理去雾基线
        p_low = np.percentile(arr, 2, axis=(0, 1), keepdims=True)
        p_high = np.percentile(arr, 98, axis=(0, 1), keepdims=True)
        stretched = np.clip((arr - p_low) / np.maximum(p_high - p_low, 1e-3), 0.0, 1.0)
        out = np.power(0.65 * stretched + 0.35 * arr, 1.08)
        out_u8 = np.clip(out * 255.0, 0, 255).astype(np.uint8)
        return {"image": Image.fromarray(out_u8), "method": "adaptive-contrast-dehaze"}
'''
    elif task == "object-detection":
        code = '''"""标准目标检测算法模板（可直接上传并通过冒烟测试）"""
import io
import numpy as np
from PIL import Image


class Predictor:
    def __init__(self, model_dir: str):
        self.model_dir = model_dir

    def predict(self, image_bytes: bytes, params: dict | None = None) -> dict:
        with Image.open(io.BytesIO(image_bytes)) as im:
            arr = np.asarray(im.convert("RGB"), dtype=np.float32)
        mean_r = float(arr[:, :, 0].mean())
        label = "安全帽" if mean_r > 120 else "人员"
        return {
            "detections": [
                {"label": label, "score": 0.88, "box": [0.18, 0.20, 0.50, 0.55]},
            ]
        }
'''
    else:
        code = '''"""标准图像识别算法模板（可直接上传并通过冒烟测试）"""
import io
import numpy as np
from PIL import Image


class Predictor:
    def __init__(self, model_dir: str):
        self.model_dir = model_dir

    def predict(self, image_bytes: bytes, params: dict | None = None) -> dict:
        with Image.open(io.BytesIO(image_bytes)) as im:
            arr = np.asarray(im.convert("RGB"), dtype=np.float32) / 255.0
        # 示例：基于图像颜色统计输出归一化类别概率
        warmth = float(np.clip(arr[:, :, 0].mean() - arr[:, :, 2].mean() + 0.5, 0.05, 0.95))
        return {
            "classification": [
                {"label": "猫", "score": round(warmth, 4)},
                {"label": "狗", "score": round(1.0 - warmth, 4)},
            ]
        }
'''

    yaml_txt = f"""name: template-{task}
version: v1.0.0
task: {task}
standard: {task}@{std_ver}
framework: PyTorch
entry: predictor.py
"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("predictor.py", code.encode("utf-8"))
        zf.writestr("algo.yaml", yaml_txt.encode("utf-8"))
    return buf.getvalue()
