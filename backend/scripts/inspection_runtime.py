"""仅启动本机已核验的两个镜像，Ctrl+C 时仅停止本次启动的容器。"""
import argparse
import json
import os
import subprocess
import time
import urllib.request
from uuid import uuid4

from services.deliveries import PRIVATE
from services.inspection import GROUPS, PORTS

DOCKER = ["wsl.exe", "-d", "Ubuntu-24.04", "--", "docker"] if os.name == "nt" else ["docker"]
IMAGES = {
    "white": ("inspection-six:0.1.0-cu126-20261118",
              "866ed6e2646c60f930636a7985ccfa619b0f32a93d3c3493ff10c0c18fcfc6ed",
              "6f44786697ea31e28caeedd33a85736b98b3da63ebe22c26f951e9c3cc1647ae"),
    "black": ("inspection-six-protected:0.1.0-cu126-20261201",
              "80e516e98d79bbaac82ff4c008672ccd2c3ab38e8416717ec7dc7fce3c880496",
              "e770350fb81cb18b0b55d8c4ad025d028ebd9e1dc64ca3299b3a55750469d4e2"),
}


def check(box):
    tag, descriptor, config = IMAGES[box]
    image = json.loads(subprocess.check_output([*DOCKER, "image", "inspect", tag]))[0]["Id"]
    if image not in ("sha256:" + descriptor, "sha256:" + config):
        raise RuntimeError(f"{tag} 镜像标识与核验记录不符")
    if box == "white":
        for name in GROUPS:
            if not (PRIVATE / "FengyunShenlan" / name / "versions/v0.1/white").is_dir():
                raise RuntimeError(f"{name} 缺少私有材料，不能启动整套业主镜像")
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--box", choices=["black", "white", "both"], default="both")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    boxes = PORTS if args.box == "both" else [args.box]
    images = {box: check(box) for box in boxes}
    if args.check:
        print("Verified", *images)
        return
    jobs = {}
    try:
        for box, image in images.items():
            name = "algohub-inspection-" + uuid4().hex[:10]
            job = subprocess.Popen([*DOCKER, "run", "--rm", "--pull=never", "--name", name,
                                    "--gpus", "device=0", "--cpus", "4", "--memory", "6g",
                                    "--memory-swap", "6g", "--read-only", "--tmpfs",
                                    "/tmp:rw,nosuid,size=512m,mode=1777", "--log-driver", "none",
                                    "-p", f"127.0.0.1:{PORTS[box]}:6899", image],
                                   stdout=subprocess.DEVNULL)
            jobs[name] = job
        for box in images:
            for _ in range(90):
                if any(p.poll() is not None for p in jobs.values()):
                    raise RuntimeError("容器启动失败，请检查端口和 GPU")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{PORTS[box]}/health", timeout=2) as resp:
                        if json.load(resp).get("status") == "ok":
                            print(box, PORTS[box], "ready", flush=True)
                            break
                except OSError:
                    pass
                time.sleep(1)
            else:
                raise TimeoutError(box)
        while all(p.poll() is None for p in jobs.values()):
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for name, job in jobs.items():
            subprocess.run([*DOCKER, "stop", name], check=False)
            job.wait(timeout=20)


if __name__ == "__main__":
    main()
