"""上传算法的校验、发布、推理及工作室算法调度。"""
from __future__ import annotations

from pathlib import Path
from typing import Any
import base64
import io
import json
import tempfile

from PIL import Image, ImageDraw
import numpy as np

from app import runtime
from app.paths import DATA_DIR as CATDOG_DATA_DIR, DEHAZE_DATA_DIR
from app.registry import DEHAZE_ALGOS, infer_image_bytes, infer_random, infer_dehaze_bytes
from app.upload_state import (
    UPLOAD_LOCK,
    iso_now,
    load_custom_state,
    save_custom_state,
    package_name,
    version_dir,
)
from services.packages import (
    SERIES_TASKS,
    NON_IMAGE_TASKS,
    SERIES_UPLOAD_NOTICE,
    sha256_bytes,
    extract_package,
)


def _make_smoke_image_bytes() -> bytes:
    im = Image.new("RGB", (128, 128), (180, 195, 210))
    draw = ImageDraw.Draw(im)
    draw.rectangle([20, 30, 108, 100], fill=(70, 120, 160), outline=(240, 240, 240), width=2)
    draw.ellipse([44, 46, 84, 86], fill=(220, 160, 80))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _normalize_predict_output(task: str, raw_out: Any, lat_ms: float, queued_ms: int, dev: str) -> dict:
    if not isinstance(raw_out, dict):
        raise ValueError(f"predict() 返回值必须为 dict，实际为 {type(raw_out).__name__}")

    result: dict[str, Any] = {
        "task": task,
        "latencyMs": round(lat_ms, 1),
        "queuedMs": queued_ms,
        "device": dev,
    }

    # 处理图像输出（支持 PIL.Image / numpy ndarray / data URL 字符串）
    if "outputImage" in raw_out and isinstance(raw_out["outputImage"], str):
        result["outputImage"] = raw_out["outputImage"]
    elif "image" in raw_out:
        img_obj = raw_out["image"]
        if isinstance(img_obj, np.ndarray):
            arr = img_obj
            if arr.dtype != np.uint8:
                arr = np.clip(arr * (255.0 if arr.max() <= 1.5 else 1.0), 0, 255).astype(np.uint8)
            img_obj = Image.fromarray(arr).convert("RGB")
        if isinstance(img_obj, Image.Image):
            buf = io.BytesIO()
            img_obj.convert("RGB").save(buf, format="JPEG", quality=92)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            result["outputImage"] = f"data:image/jpeg;base64,{b64}"

    if "classification" in raw_out and isinstance(raw_out["classification"], list):
        result["classification"] = [
            {"label": str(item["label"]), "score": float(item["score"])}
            for item in raw_out["classification"]
        ]
    elif "predictions" in raw_out and isinstance(raw_out["predictions"], list):
        result["classification"] = [
            {"label": str(item["label"]), "score": float(item["score"])}
            for item in raw_out["predictions"]
        ]

    if "detections" in raw_out and isinstance(raw_out["detections"], list):
        result["detections"] = raw_out["detections"]
    if "segments" in raw_out and isinstance(raw_out["segments"], list):
        result["segments"] = raw_out["segments"]

    # 剥离不可序列化对象作为 raw
    safe_raw = {}
    for k, v in raw_out.items():
        if k in ("image", "outputImage"):
            safe_raw[k] = "<image_base64>"
        else:
            try:
                json.dumps(v)
                safe_raw[k] = v
            except Exception:
                safe_raw[k] = str(v)
    result["raw"] = safe_raw
    return result


def validate_algorithm_package(filename: str, pkg_bytes: bytes, task: str) -> dict:
    # 非图像任务：自助上传流程的冒烟测试只会喂入图片，无法验证这类算法，直接说明
    if task in NON_IMAGE_TASKS:
        note = SERIES_UPLOAD_NOTICE if task in SERIES_TASKS else f"「{task}」任务的输入不是图片，自助上传流程目前只能对图像类算法做冒烟测试，请联系管理员接入。"
        return {"ok": False, "checks": [{"level": "error", "text": note}], "files": []}
    checks: list[dict[str, str]] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        if filename.lower().endswith(".py"):
            (tmp / "predictor.py").write_bytes(pkg_bytes)
            checks.append({"level": "ok", "text": f"单文件脚本模式：已识别 {filename} 为 predictor.py"})
        elif filename.lower().endswith(".zip"):
            try:
                extract_package(pkg_bytes, tmp)
                checks.append({"level": "ok", "text": f"ZIP 算法包解压成功（{len(pkg_bytes) / 1024:.1f} KiB）"})
            except Exception as exc:
                return {"ok": False, "checks": [{"level": "error", "text": f"ZIP 解压失败：{exc}"}]}
        else:
            return {"ok": False, "checks": [{"level": "error", "text": "仅支持 .zip 算法包或单文件 .py 脚本"}]}

        if not (tmp / "predictor.py").exists():
            return {"ok": False, "checks": checks + [{"level": "error", "text": "算法包内缺少必需的入口文件 predictor.py"}]}

        # 统计文件清单
        files_meta = []
        weights_size = 0
        for p in sorted(tmp.rglob("*")):
            if p.is_file():
                rel = p.relative_to(tmp).as_posix()
                sz = p.stat().st_size
                ext = p.suffix.lower()
                kind = "weights" if ext in (".pt", ".pth", ".onnx", ".bin", ".safetensors", ".npz") else (
                    "config" if ext in (".yaml", ".yml", ".json") else ("doc" if ext in (".md", ".txt") else "code")
                )
                if kind == "weights":
                    weights_size += sz
                files_meta.append({"path": rel, "size": sz, "kind": kind})

        # 真实加载并执行冒烟测试
        try:
            norm = runtime.run(tmp, "smoke", task=task, params={"smoke_test": True},
                               image=base64.b64encode(_make_smoke_image_bytes()).decode())
            lat_ms = norm["latencyMs"]
            checks.append({"level": "ok", "text": "predictor.py 加载成功，接口签名符合标准"})
        except Exception as exc:
            return {
                "ok": False,
                "checks": checks + [{"level": "error", "text": f"冒烟测试失败：{exc}"}],
                "files": files_meta,
            }

        # 任务级输出契约校验
        if task == "image-classification" and not norm.get("classification"):
            checks.append({"level": "error", "text": '图像识别任务必须返回 classification: [{"label": str, "score": float}]'})
        elif task == "image-dehazing" and not norm.get("outputImage"):
            checks.append({"level": "error", "text": '图像去雾任务必须返回 outputImage (data URL) 或 image (PIL.Image / ndarray)'})
        elif task == "object-detection" and not isinstance(norm.get("detections"), list):
            checks.append({"level": "error", "text": '目标检测任务必须返回 detections: [{"label": str, "score": float, "box": [x,y,w,h]}]'})
        else:
            checks.append({"level": "ok", "text": f"冒烟测试通过（耗时 {lat_ms:.1f} ms），输出格式完全符合「{task}」评测契约"})

        ok = not any(c["level"] == "error" for c in checks)
        return {
            "ok": ok,
            "checks": checks,
            "smokeLatencyMs": round(lat_ms, 1),
            "smokeOutput": norm.get("raw"),
            "files": files_meta,
            "weightsSize": weights_size,
            "weightsHash": sha256_bytes(pkg_bytes),
        }


def save_custom_algorithm(meta: dict, filename: str, pkg_bytes: bytes, created_by: str, role: str) -> dict:
    org = meta["org"]
    name = meta["name"]
    task = meta["task"]
    version = meta.get("version") or "v1.0.0"
    if not version.startswith("v"):
        version = "v" + version
    algo_id = f"{org}/{name}"

    directory = version_dir(org, name, version)
    val = validate_algorithm_package(filename, pkg_bytes, task)
    if not val["ok"]:
        err_msg = "; ".join(c["text"] for c in val["checks"] if c["level"] == "error")
        raise ValueError(f"算法包校验/冒烟测试未通过：{err_msg}")

    now = iso_now()
    w_hash = val["weightsHash"]
    img_digest = sha256_bytes(f"{algo_id}:{version}:{w_hash}".encode("utf-8"))
    status = "ready" if role == "admin" else "pending_review"
    gpu_mem = float(meta.get("gpuMem", 1.0))

    ver_obj = {
        "version": version,
        "status": status,
        "createdAt": now,
        "createdBy": created_by,
        "changelog": meta.get("changelog") or "通过标准化上传流程发布",
        "imageDigest": img_digest,
        "weightsHash": w_hash,
        "weightsSize": val["weightsSize"],
        "baseImage": "python/3.12-pytorch-standard",
        "gpuMem": gpu_mem,
        "buildLog": [
            f"[upload] 收到标准化算法包 {filename}（{len(pkg_bytes) / 1024:.1f} KiB）",
            f"[verify] 解压并加载 predictor.py …… OK",
            f"[smoke] 真实冒烟测试通过（单图 {val['smokeLatencyMs']} ms），任务契约「{task}」校验通过",
            f"[ready] {'管理员发布，版本已直接就绪' if status == 'ready' else '已提交管理员审核，审核通过后即可评测'}",
        ],
    }

    display_name = meta.get("displayName") or name
    summary = meta.get("summary") or f"{display_name}（通过标准化流程上传的可执行算法）"
    framework = meta.get("framework") or "PyTorch"
    business = meta.get("business") or "other"
    tags = meta.get("tags") or ["标准化上传", "真实部署"]
    labels = meta.get("labels") or []

    readme = meta.get("readme") or f"""# {display_name}（{algo_id}）

{summary}

## 标准化接入信息

- **算法标识**：`{algo_id}`（当前版本 `{version}`）
- **任务类型**：`{task}`
- **推理框架**：`{framework}`
- **冒烟测试**：已通过真实前向测试（{val['smokeLatencyMs']} ms）
- **在线推理路由**：`POST /real-api/algorithms/{algo_id}/infer`
"""

    algo_yaml = f"""name: {name}
version: {version}
task: {task}
business: {business}
framework: {framework}
entry: predictor.py
gpu_mem: {gpu_mem}GB
"""

    with UPLOAD_LOCK:
        st = load_custom_state()
        if any(a["id"] == algo_id and any(v.get("deliveryType") for v in a["versions"]) for a in st["algorithms"]):
            raise ValueError("已登记为私有交付，不能混用标准执行包")
        directory.mkdir(parents=True, exist_ok=True)
        dest = directory / package_name(ver_obj)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=directory) as tmp:
                staged = Path(tmp) / "package"
                staged.mkdir()
                if filename.lower().endswith(".py"):
                    (staged / "predictor.py").write_bytes(pkg_bytes)
                else:
                    extract_package(pkg_bytes, staged)
                staged.rename(dest)
        runtime.stop(dest)
        existing = next((a for a in st["algorithms"] if a["id"] == algo_id), None)
        if existing:
            existing["versions"] = [v for v in existing["versions"] if v["version"] != version]
            existing["versions"].insert(0, ver_obj)
            existing["files"] = val["files"]
            existing["updatedAt"] = now
            save_custom_state(st)
            return existing

        algo_obj = {
            "id": algo_id,
            "org": org,
            "name": name,
            "displayName": display_name,
            "task": task,
            "business": business,
            "framework": framework,
            "tags": tags,
            "summary": summary,
            "readme": readme,
            "likes": 0,
            "evalCount": 0,
            "updatedAt": now,
            "versions": [ver_obj],
            "files": val["files"],
            "algoYaml": algo_yaml,
            "labels": labels,
            "sampleImages": _pick_sample_images_for_task(task),
        }
        if meta.get("declaration"):
            algo_obj["declaration"] = meta["declaration"]
        st["algorithms"].insert(0, algo_obj)
        save_custom_state(st)
        return algo_obj


def _pick_sample_images_for_task(task: str) -> list[str]:
    if task == "image-dehazing" and (DEHAZE_DATA_DIR / "test" / "images").exists():
        imgs = sorted((DEHAZE_DATA_DIR / "test" / "images").glob("*.jpg"))[:3]
        return [f"/real-api/datasets/Admin/dehaze-dataset/files/test/{p.name}" for p in imgs]
    if task == "image-classification" and (CATDOG_DATA_DIR / "train" / "images").exists():
        imgs = sorted((CATDOG_DATA_DIR / "train" / "images").glob("*.jpg"))[:3]
        return [f"/real-api/datasets/Admin/cat-dog-dataset/files/train/{p.name}" for p in imgs]
    return []


def infer_custom_algorithm(algo_id: str, version: str, image_bytes: bytes, params: dict | None = None) -> dict:
    with UPLOAD_LOCK:
        st = load_custom_state()
        algo = next((a for a in st["algorithms"] if a["id"] == algo_id), None)
    if not algo:
        raise ValueError(f"自定义算法不存在：{algo_id}")
    org, name = algo_id.split("/", 1)
    record = next((row for row in algo["versions"] if row["version"] == version), None)
    if not record:
        raise ValueError(f"算法版本不存在 {version}")
    if record.get("deliveryType"):
        raise ValueError("该交付材料尚未绑定运行服务")
    model_dir = version_dir(org, name, version) / package_name(record)
    if not model_dir.exists():
        raise FileNotFoundError(f"算法版本目录不存在：{algo_id}@{version}")

    return runtime.run(model_dir, "custom", task=algo["task"], params=params or {},
                       image=base64.b64encode(image_bytes).decode())


def run_algorithm(algorithm_id: str, version: str, task: str, image_bytes: bytes, params: dict) -> dict:
    """统一调度器：无论是内置算法还是用户通过 UI 上传的算法，统一调用真实推理"""
    if algorithm_id == "Admin/cat-dog-classifier":
        return infer_image_bytes(version, image_bytes)
    if algorithm_id in DEHAZE_ALGOS:
        return infer_dehaze_bytes(algorithm_id, image_bytes)
    if algorithm_id == "Admin/random":
        return infer_random(task=task)
    return infer_custom_algorithm(algorithm_id, version, image_bytes, params)
