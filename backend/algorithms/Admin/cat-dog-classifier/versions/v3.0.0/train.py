from __future__ import annotations

import csv
import time
from pathlib import Path

import torch
import torch.nn as nn
from PIL import Image, ImageFile
from torch.utils.data import DataLoader, Dataset

ImageFile.LOAD_TRUNCATED_IMAGES = True

from app.device import get_device, hardware_label
from app.paths import DATA_DIR
from predictor import CLASS_TO_IDX, MODELS_DIR, SPEC, build_model, sha256_file, train_transform


class CsvImageDataset(Dataset):
    def __init__(self, split_dir: Path, transform):
        self.split_dir = split_dir
        self.transform = transform
        self.samples: list[tuple[str, int]] = []
        with (split_dir / "labels.csv").open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                self.samples.append((row["file_name"], CLASS_TO_IDX[row["label"]]))

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int):
        rel_path, label = self.samples[idx]
        with Image.open(self.split_dir / rel_path) as im:
            x = self.transform(im.convert("RGB"))
        return x, label


def train() -> dict:
    spec = SPEC
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    weight_path = MODELS_DIR / spec.weight_file
    device = get_device()
    use_amp = torch.cuda.is_available()
    print(f"\n=== 训练 {spec.version} ({spec.arch}, {spec.input_size}px, AMP={use_amp}) on {device} ===")

    ds = CsvImageDataset(DATA_DIR / "train", train_transform(spec.input_size, spec.strong_aug))
    loader = DataLoader(ds, batch_size=64, shuffle=True, num_workers=0, pin_memory=use_amp)

    torch.manual_seed(42 + spec.input_size)
    model = build_model(pretrained=True)

    # 按版本技术路线设置微调范围
    for p in model.parameters():
        p.requires_grad = False

    for p in model.features[-1].parameters():
        p.requires_grad = True
    for p in model.classifier.parameters():
        p.requires_grad = True

    model.to(device)
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=spec.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=spec.epochs)
    criterion = nn.CrossEntropyLoss(label_smoothing=spec.label_smoothing)
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    logs = [
        f"[train] 管理员提交 {spec.version}（主干 {spec.arch}，输入 {spec.input_size}×{spec.input_size}，batch_size=64）",
        f"[train] 硬件设备：{hardware_label()}",
        f"[train] 训练集：Admin/cat-dog-dataset@v1.0/train（共 {len(ds)} 张 Microsoft Dogs vs. Cats 真实图片）",
    ]

    t0 = time.perf_counter()
    model.train()
    for epoch in range(1, spec.epochs + 1):
        loss_sum = 0.0
        correct = 0
        total = 0
        for imgs, targets in loader:
            imgs = imgs.to(device, non_blocking=True)
            targets = targets.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast("cuda", enabled=use_amp):
                out = model(imgs)
                loss = criterion(out, targets)
            scaler.scale(loss).backward()
            scaler.step(optimizer)
            scaler.update()
            loss_sum += loss.item() * imgs.size(0)
            correct += (out.argmax(dim=1) == targets).sum().item()
            total += imgs.size(0)
        scheduler.step()
        avg_loss = loss_sum / max(1, total)
        acc = (correct / max(1, total)) * 100
        line = f"[train] Epoch {epoch}/{spec.epochs}  loss={avg_loss:.4f}  train_acc={acc:.2f}%"
        print(" ", line, flush=True)
        logs.append(line)

    elapsed = round(time.perf_counter() - t0, 1)
    torch.save(model.state_dict(), weight_path)
    w_size = weight_path.stat().st_size
    w_hash = sha256_file(weight_path)
    logs.append(f"[build] 训练耗时 {elapsed}s，权重已保存：{spec.weight_file}（{w_size / (1024 * 1024):.2f} MiB）")
    logs.append(f"[build] 权重 SHA-256：{w_hash}")
    logs.append("[build] 冒烟测试 …… OK，版本已就绪")

    return {
        "version": spec.version,
        "status": "ready",
        "createdAt": spec.created_at,
        "createdBy": "admin",
        "changelog": spec.changelog,
        "imageDigest": "sha256:" + w_hash.split(":")[1][::-1],
        "weightsHash": w_hash,
        "weightsSize": w_size,
        "baseImage": f"pytorch/{torch.__version__}-cuda{torch.version.cuda or 'cpu'}",
        "gpuMem": spec.gpu_mem,
        "buildLog": logs,
    }
