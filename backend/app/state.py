"""内置猫狗/去雾/OCR 资产的状态文件路径、读写与共享锁。"""
from __future__ import annotations

import json
import threading

from fastapi import HTTPException

from app.paths import DATA_DIR, DEHAZE_DATA_DIR, OCR_DATA_DIR
from app.registry import VERSIONS, CAT, DEHAZE_ALGOS

META_FILE = DATA_DIR / "meta.json"
DEHAZE_META_FILE = DEHAZE_DATA_DIR / "meta.json"
OCR_META_FILE = OCR_DATA_DIR / "meta.json"
CATALOG_LOCK = threading.Lock()


def _version_records(key: str) -> list[dict]:
    rows = [release.load_state() for release in VERSIONS[key].values()
            if not release.manifest.get("weight") or release.weight_path.is_file()]
    return sorted(filter(None, rows), key=lambda row: row["createdAt"], reverse=True)


def load_cat_dog_state() -> dict:
    return {"versions": _version_records(CAT)}


def load_cat_dog_meta() -> dict:
    if not META_FILE.exists():
        raise HTTPException(status_code=503, detail="真实数据集尚未初始化，请先运行 scripts/datasets/prepare_cat_dog.py")
    return json.loads(META_FILE.read_text(encoding="utf-8"))


def load_dehaze_state() -> dict:
    return {"algorithms": {key: _version_records(key) for key in DEHAZE_ALGOS}}


def load_dehaze_meta() -> dict | None:
    if not DEHAZE_META_FILE.exists():
        return None
    return json.loads(DEHAZE_META_FILE.read_text(encoding="utf-8"))


def load_ocr_meta() -> dict | None:
    if not OCR_META_FILE.exists():
        return None
    return json.loads(OCR_META_FILE.read_text(encoding="utf-8"))
