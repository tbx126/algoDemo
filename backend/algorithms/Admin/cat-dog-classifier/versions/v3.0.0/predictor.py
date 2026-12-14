from __future__ import annotations

import hashlib
import io
import time

import torch
import torch.nn as nn
from PIL import Image
from torchvision import models, transforms

from app.device import get_device, device_label
from pathlib import Path
from types import SimpleNamespace
import json

HERE = Path(__file__).resolve().parent
SPEC = SimpleNamespace(**json.loads((HERE / "manifest.json").read_text(encoding="utf8"))["config"])

MODELS_DIR = HERE / "weights"
CLASSES = ["猫", "狗"]
CLASS_TO_IDX = {c: i for i, c in enumerate(CLASSES)}


def build_model(pretrained: bool = False) -> nn.Module:
    m = models.convnext_tiny(weights=models.ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None)
    m.classifier[2] = nn.Linear(m.classifier[2].in_features, len(CLASSES))
    return m


def eval_transform(size: int) -> transforms.Compose:
    return transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])


def train_transform(size: int, strong: bool) -> transforms.Compose:
    if strong:
        return transforms.Compose([
            transforms.RandomResizedCrop(size, scale=(0.75, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.15),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ])
    return transforms.Compose([
        transforms.Resize((size, size)),
        transforms.RandomHorizontalFlip(),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
    ])


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


_model = None


def load_model():
    global _model
    if _model is not None:
        return _model, True
    device = get_device()
    model = build_model()
    model.load_state_dict(torch.load(MODELS_DIR / SPEC.weight_file, map_location=device, weights_only=True))
    _model = model.to(device).eval()
    return _model, False


def predict(image_bytes: bytes) -> dict:
    spec = SPEC
    version = spec.version
    t_load0 = time.perf_counter()
    model, was_warm = load_model()
    load_ms = 0 if was_warm else int((time.perf_counter() - t_load0) * 1000)

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    x = eval_transform(spec.input_size)(img).unsqueeze(0).to(get_device())

    if torch.cuda.is_available():
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    with torch.no_grad():
        logits = model(x)
        probs = torch.softmax(logits, dim=1)[0].cpu().tolist()
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    latency_ms = round((time.perf_counter() - t0) * 1000, 1)

    items = sorted(
        [{"label": CLASSES[i], "score": float(probs[i])} for i in range(len(CLASSES))],
        key=lambda d: d["score"],
        reverse=True,
    )
    return {
        "task": "image-classification",
        "latencyMs": latency_ms,
        "queuedMs": load_ms,
        "device": device_label(),
        "classification": items,
        "raw": {
            "version": version,
            "arch": spec.arch,
            "input_size": spec.input_size,
            "predictions": [{"label": it["label"], "score": round(it["score"], 4)} for it in items],
        },
    }
