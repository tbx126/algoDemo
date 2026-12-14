"""一次只载入一个版本，批量操作由平台为每个版本启动独立进程。"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def train_group(task, check, eval_only):
    from app.registry import CATALOG, VERSIONS

    flags = []
    if check:
        flags.append("--check")
    if eval_only:
        flags.append("--eval-only")
    for key, info in CATALOG.items():
        if info["task"] != task:
            continue
        for version, release in VERSIONS[key].items():
            if release.manifest.get("weight"):
                subprocess.run(
                    [sys.executable, "-I", str(Path(__file__).resolve()), key, version, *flags],
                    check=True,
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("algorithm", nargs="?")
    parser.add_argument("--task", choices=("image-classification", "image-dehazing", "server-fault", "power-forecast"))
    parser.add_argument("version", nargs="?")
    parser.add_argument("--eval-only", action="store_true", help="去雾模型只重建训练记录")
    parser.add_argument("--check", action="store_true", help="仅验证入口，不训练或写入")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from app.registry import VERSIONS

    if args.task:
        if args.algorithm or args.version:
            parser.error("--task 不能与单版本参数同时使用")
        if args.eval_only and args.task != "image-dehazing":
            parser.error("--eval-only 仅用于去雾模型")
        return train_group(args.task, args.check, args.eval_only)
    if args.version not in VERSIONS.get(args.algorithm, {}):
        parser.error("请指定有效的算法标识和版本，或使用 --task 批量运行")
    release = VERSIONS[args.algorithm][args.version]
    if not release.manifest.get("weight"):
        parser.error("该版本无需训练")
    directory = release.directory
    if args.eval_only and (not args.algorithm.startswith("Admin/dehaze-") or not release.weight_path.exists()):
        parser.error("--eval-only 仅适用于已有权重的去雾模型")
    os.chdir(directory)
    sys.path.insert(0, str(directory))
    if (directory / "train.py").exists():
        from train import train
    else:
        from predictor import train
    if args.check:
        print("OK", args.algorithm, args.version)
        return
    record = train()
    if not release.weight_path.is_file():
        raise FileNotFoundError(release.weight_path)
    target = directory / "metadata/training.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
