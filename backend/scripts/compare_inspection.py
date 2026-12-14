"""按同一图片、区域和档位对两种交付做配对测试。"""
import hashlib
import json
from datetime import datetime, timezone, timedelta
from itertools import groupby
from pathlib import Path

from services.inspection import PORTS, recognize, summarize
from app.paths import DATA_ROOT


def run():
    root = DATA_ROOT / "inspection"
    cases = json.loads((root / "cases.json").read_text(encoding="utf8"))
    report = {"created": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"), "runs": []}

    def case_key(row):
        return row["service"], row["source"]

    for (service, source), samples in groupby(sorted(cases, key=case_key), case_key):
        rows = []
        for i, entry in enumerate(samples):
            path = (root / "samples" / entry["file"]).resolve()
            if not path.is_relative_to((root / "samples").resolve()):
                raise ValueError("样本路径越界")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError("样本校验失败")
            def infer(box):
                return recognize(box, service, data, entry["region"], entry["knob"])
            if i == 0:
                for box in PORTS:
                    infer(box)
            row = {**entry, "tolerance": 0.1 if service == "outsideliquid" else 0}
            for box in (list(PORTS) if i % 2 == 0 else reversed(PORTS)):
                row[box] = infer(box)
            rows.append(row)
        item = {"service": service, "source": source, **summarize(service, rows)}
        report["runs"].append(item)
        (root / f"{service}-{source}.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
        print(service, source, item["white"], item["black"], item["equal"], flush=True)
    (root / "report.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    run()
