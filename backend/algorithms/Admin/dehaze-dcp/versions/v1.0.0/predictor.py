from __future__ import annotations

import base64
import io
import time

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from pathlib import Path
from types import SimpleNamespace
import json

HERE = Path(__file__).resolve().parent
SPEC = SimpleNamespace(**json.loads((HERE / "manifest.json").read_text(encoding="utf8"))["config"])


def _box_filter(img: np.ndarray, r: int) -> np.ndarray:
    """积分图 O(1) 均值滤波（支持 2D 灰度图）"""
    h, w = img.shape
    pad = np.pad(img, ((r, r), (r, r)), mode="reflect")
    cs = np.cumsum(pad, axis=0)
    cs = np.pad(cs, ((1, 0), (0, 0)), mode="constant")
    vert = cs[2 * r + 1 :, :] - cs[: -(2 * r + 1), :]
    cs2 = np.cumsum(vert, axis=1)
    cs2 = np.pad(cs2, ((0, 0), (1, 0)), mode="constant")
    horiz = cs2[:, 2 * r + 1 :] - cs2[:, : -(2 * r + 1)]
    return horiz / float((2 * r + 1) ** 2)


def _min_filter_2d(img: np.ndarray, size: int) -> np.ndarray:
    t = torch.from_numpy(img[None, None, :, :].astype(np.float32))
    p = size // 2
    out = -F.max_pool2d(-F.pad(t, (p, p, p, p), mode="reflect"), kernel_size=size, stride=1)
    return out[0, 0].numpy()


def _guided_filter(I: np.ndarray, p: np.ndarray, r: int = 24, eps: float = 1e-3) -> np.ndarray:
    mean_I = _box_filter(I, r)
    mean_p = _box_filter(p, r)
    mean_Ip = _box_filter(I * p, r)
    cov_Ip = mean_Ip - mean_I * mean_p
    mean_II = _box_filter(I * I, r)
    var_I = mean_II - mean_I * mean_I
    a = cov_Ip / (var_I + eps)
    b = mean_p - a * mean_I
    return _box_filter(a, r) * I + _box_filter(b, r)


def dcp_dehaze(rgb_f32: np.ndarray, patch_size: int = 15, omega: float = 0.92, t0: float = 0.12) -> np.ndarray:
    """He et al. CVPR 2009 暗通道先验 + 导向滤波去雾，输入/输出 [0,1] float32 (H,W,3)"""
    min_c = rgb_f32.min(axis=2)
    dark = _min_filter_2d(min_c, patch_size)

    # 估计大气光 A（取暗通道最亮前 0.1% 像素在原图中的最高亮度）
    flat_dark = dark.reshape(-1)
    flat_img = rgb_f32.reshape(-1, 3)
    k = max(1, int(flat_dark.size * 0.001))
    top_idx = np.argpartition(flat_dark, -k)[-k:]
    A = flat_img[top_idx].mean(axis=0)
    A = np.clip(A, 0.55, 0.98)

    normed = rgb_f32 / A[None, None, :]
    t_est = 1.0 - omega * _min_filter_2d(normed.min(axis=2), patch_size)
    gray = 0.299 * rgb_f32[:, :, 0] + 0.587 * rgb_f32[:, :, 1] + 0.114 * rgb_f32[:, :, 2]
    t_refined = np.clip(_guided_filter(gray, t_est, r=24, eps=1e-3), t0, 1.0)

    J = (rgb_f32 - A[None, None, :]) / t_refined[:, :, None] + A[None, None, :]
    return np.clip(J, 0.0, 1.0)


def _run_one_array(rgb_f32):
    t0 = time.perf_counter()
    out = dcp_dehaze(rgb_f32)
    lat = round((time.perf_counter() - t0) * 1000, 1)
    return out, lat, 0, "CPU (NumPy + Guided Filter)"


def predict(image_bytes: bytes) -> dict:
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = im.convert("RGB")
        # 推理限制最大边 1024px 防止超大上传图在 8GB 卡上 OOM
        if max(rgb.size) > 1024:
            rgb.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        arr = np.asarray(rgb, dtype=np.float32) / 255.0

    out_arr, lat_ms, queued_ms, dev = _run_one_array(arr)
    out_u8 = np.clip(out_arr * 255.0, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(out_u8).save(buf, format="JPEG", quality=92)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    spec = SPEC

    return {
        "task": "image-dehazing",
        "latencyMs": lat_ms,
        "queuedMs": queued_ms,
        "device": dev,
        "outputImage": f"data:image/jpeg;base64,{b64}",
        "raw": {
            "algorithm": spec.algo_id,
            "version": spec.version,
            "arch": spec.arch,
            "title": spec.title,
            "resolution": f"{out_u8.shape[1]}x{out_u8.shape[0]}",
            "latency_ms": lat_ms,
        },
    }
