"""每个版本一个独立解释器。进程、模块缓存、工作目录相互独立，不提供 OS 安全沙箱。"""
from __future__ import annotations

import atexit
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

_WORKER = Path(__file__).with_name("worker.py")
_LOCK = threading.RLock()
_POOL: dict[Path, "Worker"] = {}
_MAX_IDLE = 2


class Worker:
    def __init__(self, directory: Path):
        self.lock = threading.Lock()
        self.users = 0
        self.last_used = time.monotonic()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-u", str(_WORKER), str(directory)],
            cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    def call(self, request: bytes):
        with self.lock:
            proc = self.process
            timer = threading.Timer(180, proc.kill)
            timer.daemon = True
            timer.start()
            try:
                proc.stdin.write(request)
                proc.stdin.flush()
                response = proc.stdout.readline()
            finally:
                timer.cancel()
            if not response:
                raise RuntimeError("算法进程已退出或运行超时")
            message = json.loads(response)
            if "error" in message:
                raise ValueError(message["error"])
            return message["result"]

    def close(self):
        with self.lock:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
            self.process.stdout.close()


def stop(directory: Path):
    with _LOCK:
        worker = _POOL.pop(directory.resolve(), None)
    if worker:
        worker.close()


@atexit.register
def close_all():
    for directory in list(_POOL):
        stop(directory)


def last_used(directory: Path) -> float | None:
    with _LOCK:
        worker = _POOL.get(directory)
        if worker and worker.process.poll() is None:
            return worker.last_used
    return None


def run(directory: Path, operation: str, **payload):
    directory = directory.resolve()
    request = json.dumps({"operation": operation, **payload}, allow_nan=False).encode() + b"\n"
    if operation == "smoke":
        worker = Worker(directory)
        try:
            return worker.call(request)
        finally:
            worker.close()

    with _LOCK:
        worker = _POOL.get(directory)
        if worker is None or worker.process.poll() is not None:
            if worker:
                worker.close()
            worker = _POOL[directory] = Worker(directory)
        worker.users += 1
    try:
        return worker.call(request)
    finally:
        with _LOCK:
            worker.users -= 1
            worker.last_used = time.monotonic()
            idle = sorted((w.last_used, p) for p, w in _POOL.items() if not w.users)
            expired = [_POOL.pop(p) for _, p in idle[:-_MAX_IDLE]]
        for old in expired:
            old.close()
