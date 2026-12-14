"""私有进程入口。只接收 JSON 请求，不通过 pickle 反序列化算法返回值。"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path


def serve(directory: Path):
    # 将算法及底层库写到 stdout 的日志转到 stderr，独占原始管道用于传输结果。
    output = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(directory))
    # 已发布的旧版工作室流水线仍使用原模块名，在该版本进程内兼容。
    source = directory / "predictor.py"
    if source.is_file() and b"from custom_registry import _run_any_algo_on_bytes" in source.read_bytes():
        from types import SimpleNamespace
        from services import studio_engine
        sys.modules.setdefault("studio_engine", studio_engine)
        sys.modules.setdefault("custom_registry", SimpleNamespace(_run_any_algo_on_bytes=studio_engine.run_algorithm))
    runner = None

    def execute(req):
        nonlocal runner
        start = time.perf_counter()
        import predictor
        op = req["operation"]
        if op == "image":
            return predictor.predict(base64.b64decode(req["image"]))
        if op == "random":
            return predictor.predict(req["task"], req["labels"])
        if op == "series":
            import numpy as np
            raw = np.asarray(req["raw"], dtype=req["dtype"])
            result = predictor.predict_batch(raw, req["specs"])
            values = {k: v.tolist() for k, v in result.items()} if isinstance(result, dict) else result.tolist()
            return {"values": values, "device": predictor.device_label()}
        if op not in ("smoke", "custom"):
            raise ValueError("不支持的运行类型")
        from services.algorithms import _normalize_predict_output
        from app.device import device_label
        cold = runner is None
        if cold:
            if hasattr(predictor, "Predictor"):
                runner = predictor.Predictor(str(directory)).predict
            else:
                runner = predictor.predict
        image = base64.b64decode(req["image"])
        ready = time.perf_counter()
        raw = runner(image, req["params"])
        latency = (time.perf_counter() - ready) * 1000
        queued = int((ready - start) * 1000) if cold else 0
        return _normalize_predict_output(req["task"], raw, latency, queued, device_label())

    for line in sys.stdin.buffer:
        try:
            result = execute(json.loads(line))
            reply = json.dumps({"result": result}, allow_nan=False)
        except Exception as exc:
            reply = json.dumps({"error": str(exc)})
        output.write(reply.encode() + b"\n")


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
