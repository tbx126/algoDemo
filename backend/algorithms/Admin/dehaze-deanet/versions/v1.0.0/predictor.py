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


class DEBlock(nn.Module):
    """细节增强残差块：融合标准卷积与多方向差分高通特征 + 内容引导注意力"""
    def __init__(self, dim: int):
        super().__init__()
        self.vconv = nn.Conv2d(dim, dim, 3, padding=1)
        self.dconv = nn.Conv2d(dim, dim, 3, padding=1, groups=dim)  # 局部细节差分路径
        self.fuse = nn.Conv2d(dim, dim, 1)
        self.ca = CALayer(dim)
        self.pa = PALayer(dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # 高频细节残差 (x - avg_pool(x)) 模拟中心差分卷积
        detail = x - F.avg_pool2d(x, 3, stride=1, padding=1)
        h = F.gelu(self.vconv(x) + self.dconv(detail))
        h = self.fuse(h)
        h = self.pa(self.ca(h))
        return x + h


class DEANet(nn.Module):
    def __init__(self, dim: int = 32):
        super().__init__()
        self.in_conv = nn.Conv2d(3, dim, 3, padding=1)
        self.enc1 = nn.Sequential(DEBlock(dim), DEBlock(dim))
        self.down1 = nn.Conv2d(dim, dim * 2, 3, stride=2, padding=1)
        self.enc2 = nn.Sequential(DEBlock(dim * 2), DEBlock(dim * 2))
        self.down2 = nn.Conv2d(dim * 2, dim * 4, 3, stride=2, padding=1)
        self.mid = nn.Sequential(DEBlock(dim * 4), DEBlock(dim * 4), DEBlock(dim * 4))
        self.up2 = nn.ConvTranspose2d(dim * 4, dim * 2, 2, stride=2)
        self.fuse2 = nn.Conv2d(dim * 4, dim * 2, 1)
        self.dec2 = nn.Sequential(DEBlock(dim * 2), DEBlock(dim * 2))
        self.up1 = nn.ConvTranspose2d(dim * 2, dim, 2, stride=2)
        self.fuse1 = nn.Conv2d(dim * 2, dim, 1)
        self.dec1 = nn.Sequential(DEBlock(dim), DEBlock(dim))
        self.out_conv = nn.Conv2d(dim, 3, 3, padding=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        # 对齐到 4 的倍数以便两次 2x 下采样/上采样
        _, _, h, w = x.shape
        ph = (4 - h % 4) % 4
        pw = (4 - w % 4) % 4
        xp = F.pad(x, (0, pw, 0, ph), mode="reflect") if (ph or pw) else x

        e1 = self.enc1(self.in_conv(xp))
        e2 = self.enc2(self.down1(e1))
        m = self.mid(self.down2(e2))
        d2 = self.dec2(self.fuse2(torch.cat([self.up2(m), e2], dim=1)))
        d1 = self.dec1(self.fuse1(torch.cat([self.up1(d2), e1], dim=1)))
        out = torch.clamp(self.out_conv(d1) + xp, 0.0, 1.0)
        return out[:, :, :h, :w]


def build_model():
    return DEANet(dim=32)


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
