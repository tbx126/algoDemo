"""时序数据集通用 CSV、元数据和压缩包读写。"""
import csv
import hashlib
import json
import zipfile
from pathlib import Path


def write_labels(path: Path, records: list[dict], columns) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(records)


def read_labels(data_dir: Path, split: str) -> list[dict]:
    with (data_dir / split / "labels.csv").open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_meta(data_dir: Path, task: str) -> dict | None:
    try:
        meta = json.loads((data_dir / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta if isinstance(meta, dict) and meta.get("task") == task else None


def pack_zip(data_dir: Path, split: str) -> tuple[int, str]:
    zip_path = data_dir / f"{data_dir.name}-{split}-v1.0.zip"
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(data_dir / split / "labels.csv", arcname=f"{split}/labels.csv")
        for f in sorted((data_dir / split / "series").glob("*.csv")):
            zf.write(f, arcname=f"{split}/series/{f.name}")
    with zip_path.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return zip_path.stat().st_size, "sha256:" + digest[:16]
