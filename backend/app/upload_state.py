"""上传资产索引、版本目录及持久化。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import re
import threading

from app.paths import ROOT, UPLOADS
from app.registry import CATALOG


TZ_CN = timezone(timedelta(hours=8))

CUSTOM_STATE_PATH = ROOT / "state" / "custom_state.json"

UPLOAD_LOCK = threading.Lock()


def iso_now() -> str:
    return datetime.now(TZ_CN).isoformat(timespec="seconds")


def safe_slug(org: str, name: str) -> str:
    s = f"{org}__{name}"
    if ".." in s or "/" in org or "\\" in org or "/" in name or "\\" in name:
        raise ValueError("非法标识名称")
    return s


def _store_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, indent=2)
    if path.is_file() and path.read_text(encoding="utf8") == data:
        return
    temp = path.with_suffix(".tmp")
    temp.write_text(data, encoding="utf8")
    temp.replace(path)


def load_custom_state() -> dict:
    if not CUSTOM_STATE_PATH.exists():
        return {"datasets": [], "algorithms": []}
    data = json.loads(CUSTOM_STATE_PATH.read_text(encoding="utf8"))
    data.setdefault("datasets", [])
    algorithms = data.setdefault("algorithms", [])
    for key in data.pop("algorithmIds", []):
        org, name = key.split("/", 1)
        root = algorithm_dir(org, name)
        info = json.loads((root / "algorithm.json").read_text(encoding="utf8"))
        info["versions"] = [
            json.loads((version_dir(org, name, v) / "manifest.json").read_text(encoding="utf8"))["record"]
            for v in info["versions"]
        ]
        algorithms.append(info)
    return data


def save_custom_state(state: dict) -> None:
    index = dict(state)
    index["algorithmIds"] = []
    for algo in index.pop("algorithms"):
        org, name = algo["id"].split("/", 1)
        root = algorithm_dir(org, name)
        versions = []
        for record in algo["versions"]:
            version = record["version"]
            directory = version_dir(org, name, version)
            _store_json(directory / "manifest.json", {
                "id": algo["id"], "version": version, "deliveryType": record.get("deliveryType", "python"),
                "entrypoint": None if record.get("deliveryType") else f"{package_name(record)}/predictor.py", "record": record,
            })
            versions.append(version)
        _store_json(root / "algorithm.json", {**algo, "versions": versions})
        index["algorithmIds"].append(algo["id"])
    _store_json(CUSTOM_STATE_PATH, index)


def package_name(record):
    digest = record["weightsHash"].removeprefix("sha256:")
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("算法包摘要不合法")
    return digest


def _check_parts(*parts):
    for value in parts:
        if not re.fullmatch(r"[\w-][\w.-]*", value) or value.endswith(".") or Path(value).is_reserved():
            raise ValueError("算法组织、名称或版本不合法")


def algorithm_dir(org, name):
    _check_parts(org, name)
    if f"{org}/{name}".casefold() in {key.casefold() for key in CATALOG}:
        raise ValueError("算法名称与内置算法冲突")
    path = UPLOADS / org / name
    if path.resolve() != path:
        raise ValueError("算法路径不允许重定向")
    return path


def version_dir(org, name, version):
    _check_parts(version)
    path = algorithm_dir(org, name) / "versions" / version
    if path.resolve() != path:
        raise ValueError("算法路径不允许重定向")
    return path
