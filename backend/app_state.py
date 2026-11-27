"""内置猫狗/去雾/OCR 资产的状态文件路径、读写与共享锁。"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from dehaze_registry import DEHAZE_DATA_DIR, DEHAZE_STATE_PATH
from model_registry import DATA_DIR, ROOT

STATE_FILE = ROOT / "state" / "real_state.json"
META_FILE = DATA_DIR / "meta.json"
DEHAZE_META_FILE = DEHAZE_DATA_DIR / "meta.json"
OCR_DATA_DIR = ROOT / "data" / "sroie-ocr-dataset"
OCR_META_FILE = OCR_DATA_DIR / "meta.json"
TZ_CN = timezone(timedelta(hours=8))

_STATE_LOCK = threading.Lock()


def iso_now() -> str:
    return datetime.now(TZ_CN).isoformat(timespec="seconds")


def load_state() -> dict:
    if not STATE_FILE.exists():
        raise HTTPException(status_code=503, detail="真实模型与评测尚未初始化，请先运行 train_and_eval.py")
    return json.loads(STATE_FILE.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def load_dataset_meta() -> dict:
    if not META_FILE.exists():
        raise HTTPException(status_code=503, detail="真实数据集尚未初始化，请先运行 prepare_dataset.py")
    return json.loads(META_FILE.read_text(encoding="utf-8"))


def load_dehaze_state() -> dict | None:
    if not DEHAZE_STATE_PATH.exists():
        return None
    return json.loads(DEHAZE_STATE_PATH.read_text(encoding="utf-8"))


def save_dehaze_state(state: dict) -> None:
    DEHAZE_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    DEHAZE_STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def load_dehaze_meta() -> dict | None:
    if not DEHAZE_META_FILE.exists():
        return None
    return json.loads(DEHAZE_META_FILE.read_text(encoding="utf-8"))


def load_ocr_meta() -> dict | None:
    if not OCR_META_FILE.exists():
        return None
    return json.loads(OCR_META_FILE.read_text(encoding="utf-8"))
