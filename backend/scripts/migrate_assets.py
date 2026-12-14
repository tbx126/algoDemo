"""从旧版只读复制内置模型，重复运行不覆盖已有文件。"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state"


def read(path):
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else {}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").digest()


def migrate():
    records = {"Admin/cat-dog-classifier": read(STATE / "real_state.json").get("versions", [])}
    records.update(read(STATE / "dehaze_state.json").get("algorithms", {}))
    for file in STATE.glob("*_state.json"):
        item = read(file)
        if "algorithm_id" in item:
            records[item["algorithm_id"]] = [item]

    for path in (ROOT / "algorithms/Admin").glob("*/versions/*/manifest.json"):
        manifest = read(path)
        directory = path.parent
        name = manifest.get("weight")
        if name:
            source = next((ROOT / "models").glob(f"*/{name}"), None)
            dest = directory / "weights" / name
            if source:
                dest.parent.mkdir(exist_ok=True)
                if not dest.exists():
                    shutil.copy2(source, dest)
                if digest(source) != digest(dest):
                    raise ValueError(f"权重校验不一致，已停止迁移 {dest}")
            if not dest.exists():
                print("missing", name)
                continue
        for row in records.get(manifest["id"], []):
            if row["version"] != manifest["version"]:
                continue
            target = directory / "metadata/training.json"
            target.parent.mkdir(exist_ok=True)
            if not target.exists():
                target.write_text(json.dumps(row, ensure_ascii=False, indent=2), encoding="utf8")
            if read(target) != row:
                raise ValueError(f"版本记录冲突 {target}")
            print("verified", manifest["id"], row["version"])


def migrate_uploads():
    index = STATE / "custom_state.json"
    state = read(index)
    if not state.get("algorithms"):
        return

    sys.path.insert(0, str(ROOT))
    from app.upload_state import package_name, safe_slug, save_custom_state, version_dir

    for algo in state["algorithms"]:
        org, name = algo["id"].split("/", 1)
        for row in algo["versions"]:
            version = row["version"]
            dest = version_dir(org, name, version) / package_name(row)
            source = ROOT / "models/custom" / safe_slug(org, name) / version
            if not (source / "predictor.py").is_file():
                raise FileNotFoundError(source)
            if not dest.exists():
                shutil.copytree(source, dest)
            for path in source.rglob("*"):
                if path.is_file() and digest(path) != digest(dest / path.relative_to(source)):
                    raise ValueError(f"上传包校验不一致 {path}")
    backup = index.with_suffix(".legacy.json")
    if not backup.exists():
        shutil.copy2(index, backup)
    save_custom_state(state)


if __name__ == "__main__":
    migrate()
    migrate_uploads()
