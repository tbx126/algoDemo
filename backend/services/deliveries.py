"""分盒交付仅验包与存档，平台进程不执行上传的源码或镜像。"""
import hashlib
import json
import os
import re
import tarfile
import tempfile
import zipfile
from pathlib import Path

from app.paths import ROOT
from app.upload_state import UPLOAD_LOCK, iso_now, load_custom_state, save_custom_state, version_dir

PRIVATE = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "AlgoHub/algorithms"
MODES = {"white": "白盒源码", "black": "黑盒镜像", "dual": "黑白盒双交付"}


def check_artifact(path: Path, kind: str):
    if kind == "white":
        with zipfile.ZipFile(path) as archive:
            if not any(n.lower().endswith(".py") for n in archive.namelist()):
                raise ValueError("白盒 ZIP 内未找到 Python 源文件")
    else:
        with tarfile.open(path, "r:") as archive:
            for entry in archive:
                if entry.name.removeprefix("./") != "manifest.json":
                    continue
                if not entry.isfile() or entry.size > 1024 * 1024:
                    break
                manifest = json.load(archive.extractfile(entry))
                if isinstance(manifest, list) and manifest and all(
                    isinstance(item, dict) and item.get("Config") and item.get("Layers") for item in manifest
                ):
                    return
                break
            raise ValueError("黑盒 TAR 缺少有效的 Docker save 清单")


def register_delivery(meta, white, black, creator, role):
    mode = meta["deliveryType"]
    org, name, version = meta["org"], meta["name"], meta["version"]
    if mode not in MODES or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,48}", name):
        raise ValueError("请检查交付方式与算法名称")
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise ValueError("请检查版本号")
    version_dir(org, name, version)
    key = f"{org}/{name}"
    dest = PRIVATE / "uploads" / org / name / "versions" / version
    if dest.resolve() != dest or dest.resolve().is_relative_to(ROOT.parent):
        raise ValueError("私有库必须独立于平台项目")
    if dest.exists():
        raise ValueError("交付版本已存在，请更换版本号")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "artifacts"
        stage.mkdir()
        files = []
        for kind, stream, suffix in (("white", white, ".zip"), ("black", black, ".tar")):
            if mode not in (kind, "dual"):
                continue
            if not stream:
                raise ValueError(f"缺少{MODES[kind]}")
            path = stage / (kind + suffix)
            digest = hashlib.sha256()
            with path.open("xb") as output:
                while chunk := stream.read(4 * 1024 * 1024):
                    output.write(chunk)
                    digest.update(chunk)
            check_artifact(path, kind)
            files.append(dict(path=path.name, size=path.stat().st_size, kind="config",
                              sha256=digest.hexdigest()))
        now = iso_now()
        row = dict(version=version, deliveryType=mode, createdAt=now, createdBy=creator,
                   status="ready" if role == "admin" else "pending_review",
                   changelog=meta.get("changelog") or MODES[mode], gpuMem=meta.get("gpuMem", 0),
                   baseImage="私有交付 · 待部署", weightsSize=0, artifacts=files,
                   buildLog=[f"[upload] {MODES[mode]}，已核对归档结构并计算 SHA-256，未执行"] +
                            [f"[sha256] {f['path']} {f['sha256']}" for f in files])
        if role == "admin":
            row.update(reviewedAt=now, reviewedBy=creator, reviewNote="管理员直接登记")
        with UPLOAD_LOCK:
            state = load_custom_state()
            algo = next((a for a in state["algorithms"] if a["id"].casefold() == key.casefold()), None)
            if algo and (algo["id"] != key or algo["task"] != meta["task"] or
                         any(v.get("deliveryType") not in MODES or v["version"] == version for v in algo["versions"])):
                raise ValueError("算法标识、任务或版本冲突，请换用新标识或版本")
            if not algo:
                algo = {k: meta[k] for k in ("task","business","framework","displayName","summary","tags")}
                algo.update(id=key, org=org, name=name, versions=[], likes=0, evalCount=0, labels=[],
                            readme="私有交付材料已登记。上线前需独立完成运行环境配置和模型验收。")
                state["algorithms"].insert(0, algo)
            algo.update(files=files, updatedAt=now, algoYaml=f"name: {name}\nversion: {version}\ndelivery: {mode}")
            algo["versions"].insert(0, row)
            stage.rename(dest)
            try:
                save_custom_state(state)
            except Exception:
                dest.rename(stage)
                raise
            return algo
