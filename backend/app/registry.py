"""平台只读版本清单。算法代码只在对应版本的解释器中运行。"""
from __future__ import annotations

import base64
import json
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from . import runtime
from .paths import ALGORITHMS


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf8"))


@dataclass(frozen=True)
class Release:
    directory: Path
    manifest: dict

    @property
    def algorithm_id(self):
        return self.manifest["id"]

    @property
    def weight_path(self):
        return self.directory / "weights" / self.manifest["weight"]

    @property
    def code_path(self):
        return self.directory / self.manifest["entrypoint"]

    def load_state(self):
        path = self.directory / "metadata/training.json"
        return read_json(path) if path.exists() else self.manifest.get("record")

    def files(self):
        paths = sorted(self.directory.glob("*.py"))
        if self.manifest.get("weight"):
            paths.append(self.weight_path)
        return [
            {"path": path.relative_to(self.directory.parent).as_posix(),
             "size": path.stat().st_size, "kind": "code" if path.suffix == ".py" else "weights"}
            for path in paths if path.is_file()
        ]

    def infer(self, operation, **payload):
        if self.manifest.get("weight") and not self.weight_path.is_file():
            raise FileNotFoundError(f"缺少模型权重 {self.weight_path.name}")
        return runtime.run(self.directory, operation, **payload)

    def predict_batch(self, raw, specs):
        response = self.infer("series", raw=raw.tolist(), dtype=str(raw.dtype), specs=specs)
        values = response["values"]
        if isinstance(values, dict):
            result = {key: np.asarray(value) for key, value in values.items()}
        else:
            result = np.asarray(values)
        return result, response["device"]


def discover():
    catalog, versions = {}, {}
    for path in (ALGORITHMS / "Admin").glob("*/algorithm.json"):
        info = read_json(path)
        key = info["id"]
        if key != path.parent.relative_to(ALGORITHMS).as_posix():
            raise ValueError(f"算法标识与目录不一致 {path}")
        catalog[key] = info
        versions[key] = {}
        for file in sorted(path.parent.glob("versions/*/manifest.json")):
            data = read_json(file)
            if (data["id"], data["version"]) != (key, file.parent.name):
                raise ValueError(f"版本标识与目录不一致 {file}")
            release = Release(file.parent, data)
            if data["entrypoint"] != "predictor.py" or not release.code_path.is_file():
                raise ValueError(f"无效算法入口 {file}")
            weight = data.get("weight")
            if weight and (Path(weight).name != weight or weight in (".", "..")):
                raise ValueError(f"权重文件必须位于版本的 weights 目录 {file}")
            if data.get("config", {}).get("weight_file", weight) != weight:
                raise ValueError(f"版本权重声明不一致 {file}")
            versions[key][data["version"]] = release
    return dict(sorted(catalog.items(), key=lambda item: item[1]["order"])), versions


CATALOG, VERSIONS = discover()
CAT = "Admin/cat-dog-classifier"


def default(key):
    return VERSIONS[key][CATALOG[key]["defaultVersion"]]


def for_task(task):
    return [default(key) for key, info in CATALOG.items() if info["task"] == task]


CLASSES = CATALOG[CAT]["labels"]
VERSION_SPECS = {v: SimpleNamespace(**r.manifest["config"]) for v, r in VERSIONS[CAT].items()}
DEHAZE_ALGOS = {r.algorithm_id: SimpleNamespace(**r.manifest["config"]) for r in for_task("image-dehazing")}


def infer_image_bytes(version, image_bytes):
    return VERSIONS[CAT][version].infer("image", image=base64.b64encode(image_bytes).decode())


def infer_dehaze_bytes(algo_id, image_bytes):
    return default(algo_id).infer("image", image=base64.b64encode(image_bytes).decode())


def infer_random(task="image-classification", labels=None):
    return default("Admin/random").infer("random", task=task, labels=labels)


def warm_containers():
    result = []
    for version, release in VERSIONS[CAT].items():
        used = runtime.last_used(release.directory)
        if used is not None:
            result.append({"algorithmId": CAT, "version": version,
                           "memGB": VERSION_SPECS[version].gpu_mem,
                           "idleSec": int(time.monotonic() - used)})
    return result()
