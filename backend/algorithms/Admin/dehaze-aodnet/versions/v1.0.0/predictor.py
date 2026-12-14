from __future__ import annotations

import base64
import io
import time

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

from app.device import device_label, get_device
from pathlib import Path
from types import SimpleNamespace
import json

HERE = Path(__file__).resolve().parent
SPEC = SimpleNamespace(**json.loads((HERE / "manifest.json").read_text(encoding="utf8"))["config"])


class AODNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.Conv2d(3, 3, kernel_size=1, padding=0)
        self.conv2 = nn.Conv2d(3, 3, kernel_size=3, padding=1)
        self.conv3 = nn.Conv2d(6, 3, kernel_size=5, padding=2)
        self.conv4 = nn.Conv2d(6, 3, kernel_size=7, padding=3)
        self.conv5 = nn.Conv2d(12, 3, kernel_size=3, padding=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x1 = F.relu(self.conv1(x))
        x2 = F.relu(self.conv2(x1))
        c1 = torch.cat([x1, x2], dim=1)
        x3 = F.relu(self.conv3(c1))
        c2 = torch.cat([x2, x3], dim=1)
        x4 = F.relu(self.conv4(c2))
        c3 = torch.cat([x1, x2, x3, x4], dim=1)
        k = F.relu(self.conv5(c3))
        return torch.clamp(k * x - k + 1.0, 0.0, 1.0)


def build_model():
    return AODNet()


_model = None


def load_model():
    global _model
    if _model is not None:
        return _model, True
    device = get_device()
    model = build_model()
    ckpt = torch.load(HERE / "weights" / SPEC.weight_file, map_location=device, weights_only=True)
    model.load_state_dict(ckpt["state_dict"] if "state_dict" in ckpt else ckpt)
    _model = model.to(device).eval()
    return _model, False


def _run_one_array(rgb_f32):
    t_load0 = time.perf_counter()
    model, warm = load_model()
    queued_ms = 0 if warm else int((time.perf_counter() - t_load0) * 1000)
    device = get_device()
    x = torch.from_numpy(rgb_f32.transpose(2, 0, 1)).unsqueeze(0).to(device)
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    with torch.no_grad():
        with torch.amp.autocast("cuda", enabled=torch.cuda.is_available()):
            y = model(x)
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    lat = round((time.perf_counter() - t0) * 1000, 1)
    out = y[0].float().clamp(0.0, 1.0).cpu().numpy().transpose(1, 2, 0)
    return out, lat, queued_ms, device_label()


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
