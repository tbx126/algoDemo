"""锋云深蓝原生 HTTP 适配。仅连接平台指定的本地端口，不接收用户提供的地址。"""
from __future__ import annotations

import http.client
import json
import math
import secrets
import time
from statistics import median

PORTS = {"white": 16891, "black": 16892}
GROUPS = {
    "LEDmeter": ["LEDmeter"],
    "lightningmetermechnicalcount": ["lightningmeter", "mechnicalcount"],
    "terminalblock": ["terminalblock"],
    "LEDlight": ["LEDlight"],
    "openandcloseknob": ["openandcloseknob", "knobwithwhite", "keyholeknobwithsilver",
                         "knobwithred", "keyholeknob"],
    "outsideliquid": ["outsideliquid"],
}


def recognize(box, service, image, rect, knob=2):
    boundary = secrets.token_hex(18)
    x1, y1, x2, y2 = rect
    area = dict(area_id="1", x1=x1, y1=y1, x2=x2, y2=y2)
    fields = {"serviceCode": service, "recognition_config": json.dumps({"recognition_areas": [area]})}
    if service in GROUPS["openandcloseknob"]:
        fields["knobtype"] = str(knob)
    header = "".join(
        f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{val}\r\n'
        for key, val in fields.items()
    )
    header += f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="input.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n'
    body = header.encode() + image + f'\r\n--{boundary}--\r\n'.encode()
    conn = http.client.HTTPConnection("127.0.0.1", PORTS[box], timeout=60)
    start = time.perf_counter()
    try:
        conn.request("POST", "/Inspection_service_visible_light", body,
                     {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        response = conn.getresponse()
        raw = response.read(1024 * 1024)
        ms = round((time.perf_counter() - start) * 1000, 3)
        payload = json.loads(raw)
        item = (payload.get("data") or [{}])[0]
        value = item.get("result")
        ok = (response.status == payload.get("code") == 200 and payload.get("success") is True
              and item.get("status") == 200 and value is not None)
        # 不把第三方服务的错误堆栈、调试信息或任意对象传回客户端。
        if not isinstance(value, (int, float, str)) or len(str(value)) > 64:
            ok = False
        return {"ok": ok, "value": str(value) if ok else None, "ms": ms,
                "http": response.status, "status": item.get("status")}
    finally:
        conn.close()


def matches(service, value, truth, tolerance=0):
    if value is None or truth is None:
        return False
    if service in ("lightningmeter", "outsideliquid"):
        try:
            return abs(float(value) - float(truth)) <= tolerance + 1e-9
        except ValueError:
            return False
    return value == str(truth)


def summarize(service, rows):
    summary = {}
    for box in PORTS:
        values = [r[box] for r in rows if box in r]
        if not values:
            continue
        times = sorted(v["ms"] for v in values)
        labelled = [r for r in rows if box in r and r.get("truth") is not None]
        hits = sum(matches(service, r[box]["value"], r["truth"], r.get("tolerance", 0)) for r in labelled)
        summary[box] = dict(total=len(values), returned=sum(v["ok"] for v in values),
                            labelled=len(labelled), hits=hits, p50=round(median(times), 2),
                            p95=round(times[math.ceil(.95 * len(times)) - 1], 2))
    pairs = [r for r in rows if all(box in r for box in PORTS)]
    valid = [r for r in pairs if r["white"]["ok"] and r["black"]["ok"]]
    summary.update(pairs=len(pairs), validPairs=len(valid),
                   equal=sum(r["white"]["value"] == r["black"]["value"] for r in valid),
                   statusDiff=sum(r["white"]["ok"] != r["black"]["ok"] for r in pairs))
    return summary
