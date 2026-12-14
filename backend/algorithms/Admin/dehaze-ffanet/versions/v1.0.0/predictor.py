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


class PALayer(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.pa = nn.Sequential(
            nn.Conv2d(ch, ch // 4, 1, bias=True),
            nn.ReLU(inplace=True),
            nn.Conv2d(ch // 4, 1, 1, bias=True),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x * self.pa(x)


class CALayer(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.avg = nn.AdaptiveAvgPool2d(1)
        self.ca = nn.Sequential(
            nn.Conv2d(ch, ch // 4, 1, bias=True),
            nn.ReLU(inplace=True),
            nn.Conv2d(ch // 4, ch, 1, bias=True),
            nn.Sigmoid(),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x * self.ca(self.avg(x))


class FFABlock(nn.Module):
    def __init__(self, dim: int):
        super().__init__()
        self.conv1 = nn.Conv2d(dim, dim, 3, padding=1)
        self.conv2 = nn.Conv2d(dim, dim, 3, padding=1)
        self.ca = CALayer(dim)
        self.pa = PALayer(dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        res = F.relu(self.conv1(x))
        res = res + x
        res = self.conv2(res)
        res = self.ca(res)
        res = self.pa(res)
        return res + x


class FFAGroup(nn.Module):
    def __init__(self, dim: int, blocks: int = 3):
        super().__init__()
        self.body = nn.Sequential(*[FFABlock(dim) for _ in range(blocks)], nn.Conv2d(dim, dim, 3, padding=1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.body(x) + x


class FFANet(nn.Module):
    def __init__(self, dim: int = 32, blocks: int = 3):
        super().__init__()
        self.pre = nn.Conv2d(3, dim, 3, padding=1)
        self.g1 = FFAGroup(dim, blocks)
        self.g2 = FFAGroup(dim, blocks)
        self.g3 = FFAGroup(dim, blocks)
        self.ca = nn.Sequential(
            nn.AdaptiveAvgPool2d(1),
            nn.Conv2d(dim * 3, dim // 2, 1),
            nn.ReLU(inplace=True),
            nn.Conv2d(dim // 2, dim * 3, 1),
            nn.Sigmoid(),
        )
        self.pa = PALayer(dim)
        self.post = nn.Sequential(nn.Conv2d(dim, dim, 3, padding=1), nn.Conv2d(dim, 3, 3, padding=1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x0 = self.pre(x)
        r1 = self.g1(x0)
        r2 = self.g2(r1)
        r3 = self.g3(r2)
        w = self.ca(torch.cat([r1, r2, r3], dim=1)).view(-1, 3, x0.shape[1], 1, 1)
        fused = w[:, 0] * r1 + w[:, 1] * r2 + w[:, 2] * r3
        out = self.post(self.pa(fused))
        return torch.clamp(out + x, 0.0, 1.0)


def build_model():
    return FFANet(dim=32, blocks=3)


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
