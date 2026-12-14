import random
import time

CLASSES = ["猫", "狗"]
RANDOM_PALETTE = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899", "#14b8a6", "#f97316"]


def predict(task: str = "image-classification", labels: list[str] | None = None) -> dict:
    """Admin/random：完全忽略输入，按目标任务类型独立随机生成对应格式的输出"""
    import math

    t0 = time.perf_counter()
    pool = [x.strip() for x in (labels or []) if x.strip()] or CLASSES
    base_meta = {
        "task": task,
        "queuedMs": 0,
        "device": "CPU (Python random)",
    }

    if task in ("image-classification", "signal-processing"):
        raw_w = [random.random() + 1e-6 for _ in pool]
        s = sum(raw_w)
        items = sorted(
            [{"label": pool[i], "score": raw_w[i] / s} for i in range(len(pool))],
            key=lambda d: d["score"],
            reverse=True,
        )
        latency_ms = max(0.1, round((time.perf_counter() - t0) * 1000, 2))
        return {
            **base_meta,
            "latencyMs": latency_ms,
            "classification": items,
            "raw": {
                "algorithm": "Admin/random",
                "task": task,
                "predictions": [{"label": it["label"], "score": round(it["score"], 4)} for it in items],
            },
        }

    if task in ("object-detection", "keypoint-detection", "ocr"):
        n = random.randint(2, 6)
        dets = []
        for _ in range(n):
            w = round(random.uniform(0.08, 0.28), 4)
            h = round(random.uniform(0.08, 0.28), 4)
            x = round(random.uniform(0.02, max(0.03, 0.98 - w)), 4)
            y = round(random.uniform(0.02, max(0.03, 0.98 - h)), 4)
            lbl = str(random.randint(0, 9999)) if task == "ocr" else random.choice(pool)
            dets.append({"label": lbl, "score": round(random.uniform(0.35, 0.99), 4), "box": [x, y, w, h]})
        dets.sort(key=lambda d: d["score"], reverse=True)
        latency_ms = max(0.1, round((time.perf_counter() - t0) * 1000, 2))
        return {
            **base_meta,
            "latencyMs": latency_ms,
            "detections": dets,
            "raw": {"algorithm": "Admin/random", "task": task, "detections": dets},
        }

    if task in ("semantic-segmentation", "instance-segmentation"):
        n = random.randint(3, 7)
        segs = []
        for i in range(n):
            cx = random.uniform(0.15, 0.85)
            cy = random.uniform(0.15, 0.85)
            rad = random.uniform(0.06, 0.18)
            pts = []
            for k in range(10):
                ang = (k / 10) * math.pi * 2
                rr = rad * random.uniform(0.7, 1.25)
                pts.append([round(min(1.0, max(0.0, cx + math.cos(ang) * rr)), 3), round(min(1.0, max(0.0, cy + math.sin(ang) * rr)), 3)])
            segs.append({"label": random.choice(pool), "color": RANDOM_PALETTE[i % len(RANDOM_PALETTE)], "polygon": pts})
        latency_ms = max(0.1, round((time.perf_counter() - t0) * 1000, 2))
        return {
            **base_meta,
            "latencyMs": latency_ms,
            "segments": segs,
            "raw": {"algorithm": "Admin/random", "task": task, "segments": [{"label": s["label"], "points": len(s["polygon"])} for s in segs]},
        }

    if task == "power-forecast":
        series = [round(random.uniform(5.0, 95.0), 2) for _ in range(24)]
        latency_ms = max(0.1, round((time.perf_counter() - t0) * 1000, 2))
        return {
            **base_meta,
            "latencyMs": latency_ms,
            "raw": {
                "algorithm": "Admin/random",
                "task": task,
                "unit": "MW",
                "horizon_hours": 24,
                "forecast": series,
                "mean_mw": round(sum(series) / len(series), 2),
                "peak_mw": max(series),
            },
        }

    # optimization / custom
    latency_ms = max(0.1, round((time.perf_counter() - t0) * 1000, 2))
    return {
        **base_meta,
        "latencyMs": latency_ms,
        "raw": {
            "algorithm": "Admin/random",
            "task": task,
            "value": round(random.uniform(0, 1000), 3),
            "choice": random.choice(pool),
            "confidence": round(random.random(), 4),
        },
    }
