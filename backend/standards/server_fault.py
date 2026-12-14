"""
服务器运行故障检测标准（task = "server-fault"）

一、数据集标准（backend/data/<dir>/）
  meta.json                         task = "server-fault"，含 id / displayName / summary / tags，
                                    以及 machines：{server: 机器规格}，每台机器至少含 MACHINE_SPEC_REQUIRED 中的容量字段
  README.md                         数据集卡片
  {train,test}/series/*.csv         每个文件 60 行，表头固定为 SERIES_COLUMNS（原始物理单位）
  {train,test}/labels.csv           表头固定为 LABEL_COLUMNS
      state_seq  60 个逐分钟状态码（JSON 数组，取值见 STATES）
      warn_seq   60 个逐分钟预警真值（1 = 当前正常且未来 WARN_HORIZON 分钟内会出现故障）
  数据集只能通过本模块的 write_series_csv / write_labels / write_meta / pack_zip 写出，保证格式一致。

二、算法标准（backend/<module>.py）
  ALGO_ID: str
  predict_batch(raw: np.ndarray[N, 60, 8], specs: list[dict]) -> dict
      raw 为 CHANNELS 顺序、原始物理单位的遥测；specs 为每个窗口所在机器的规格（见 MACHINE_SPEC_REQUIRED），
      算法可按容量换算成相对值（不同硬件可比），归一化方式由算法自己决定
      必须返回 "fault_prob": [N, 60]，逐分钟故障概率（0~1）
      可选返回 "state":      [N, 60]，逐分钟状态码（取值见 STATES）
      可选返回 "warn_prob":  [N, 60]，逐分钟「未来 10 分钟内发生故障」概率
  load_state() -> dict | None       训练记录，history = [{epoch, train_loss, val_loss, val_f1}]
  CARD: dict                        平台算法卡片信息
  可选 diagnose(raw_window[60, 8], pred: dict) -> str   推理时的文字诊断
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np

from standards import series_io
from standards.series_io import pack_zip, read_labels

TASK = "server-fault"
WINDOW = 60
WARN_HORIZON = 10
MIN_FAULT_RUN = 3  # 窗口判定：连续 >= 3 分钟判为故障，抑制孤立毛刺

CHANNELS = ["cpu_pct", "cpu_temp_c", "mem_pct", "gpu_pct", "gpu_temp_c", "gpu_mem_pct", "disk_io_mbps", "net_mbps"]
CHANNEL_UNITS = {"cpu_pct": "%", "cpu_temp_c": "℃", "mem_pct": "%", "gpu_pct": "%", "gpu_temp_c": "℃", "gpu_mem_pct": "%", "disk_io_mbps": "MB/s", "net_mbps": "Mbps"}
SERIES_COLUMNS = ["minute", *CHANNELS]
LABEL_COLUMNS = ["file_name", "label", "server", "role", "onset_min", "state_seq", "warn_seq"]

# 机器规格：磁盘与网络吞吐是绝对值，必须结合容量才能判断「是否打满」；百分比与温度通道本身已可跨硬件比较
MACHINE_SPEC_REQUIRED = ["disk_max_mbps", "net_max_mbps"]
MACHINE_SPEC_OPTIONAL = ["cpu_cores", "mem_gb", "gpu"]
DEFAULT_SPEC = {"disk_max_mbps": 500.0, "net_max_mbps": 1000.0}  # 未提供规格时（如上传 CSV 未填写）使用的参考容量

# 统一状态码表：任何数据集 / 算法都只能使用这些编码（新增状态只能追加，不能改已有编码）
STATES = ["正常", "CPU过载", "内存泄漏", "GPU过热", "磁盘IO饱和", "网络异常", "显存泄漏", "内存IO雪崩", "其他异常"]
STATE_CODE = {s: i for i, s in enumerate(STATES)}


# ================================================================== 写入（数据集生成脚本共用）
def derive_warn(states_ext: list[int], horizon: int = WARN_HORIZON) -> list[int]:
    """由（可向窗口后延伸的）状态序列推出前 WINDOW 分钟的预警真值"""
    return [1 if states_ext[t] == 0 and any(s > 0 for s in states_ext[t + 1 : t + 1 + horizon]) else 0 for t in range(WINDOW)]


def window_label(states: list[int]) -> str:
    faults = [s for s in states if s > 0]
    return STATES[max(set(faults), key=faults.count)] if faults else STATES[0]


def write_series_csv(path: Path, rows: list[dict]) -> None:
    if len(rows) != WINDOW:
        raise ValueError(f"{path.name}: 需要 {WINDOW} 行，实际 {len(rows)} 行")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(SERIES_COLUMNS)
        for t, r in enumerate(rows):
            w.writerow([t, *[round(float(r[c]), 1) for c in CHANNELS]])


def make_label_record(file_name: str, server: str, role: str, states: list[int], warn: list[int], onset: int | None = None) -> dict:
    """onset 默认取窗口内第一个故障分钟（无故障为 -1）；故障发生在窗口之后时可传入 >= 60 的真实起点"""
    if len(states) != WINDOW or len(warn) != WINDOW:
        raise ValueError(f"{file_name}: state_seq / warn_seq 长度必须为 {WINDOW}")
    if any(s < 0 or s >= len(STATES) for s in states):
        raise ValueError(f"{file_name}: state_seq 含未知状态码")
    first = next((t for t, s in enumerate(states) if s > 0), -1)
    onset = first if first >= 0 or onset is None or onset < WINDOW else onset
    return {
        "file_name": file_name,
        "label": window_label(states),
        "server": server,
        "role": role,
        "onset_min": onset,
        "state_seq": json.dumps(states, separators=(",", ":")),
        "warn_seq": json.dumps(warn, separators=(",", ":")),
    }


def write_labels(path: Path, records: list[dict]) -> None:
    series_io.write_labels(path, records, LABEL_COLUMNS)


def write_meta(data_dir: Path, info: dict, split_records: dict[str, list[dict]]) -> dict:
    """info 需含 id / displayName / summary / tags / machines{server: spec}；统计字段由本函数计算"""
    machines = info.get("machines") or {}
    for split, recs in split_records.items():
        for r in recs:
            spec = machines.get(r["server"])
            if not spec or any(k not in spec for k in MACHINE_SPEC_REQUIRED):
                raise ValueError(f"meta.machines 缺少机器 {r['server']} 的规格（需要 {MACHINE_SPEC_REQUIRED}）")
    meta = {**info, "task": TASK, "window_minutes": WINDOW, "warn_horizon_minutes": WARN_HORIZON, "channels": CHANNELS, "states": STATES}
    for split, recs in split_records.items():
        size, sha = pack_zip(data_dir, split)
        counts: dict[str, int] = {}
        fault_min = 0
        for r in recs:
            counts[r["label"]] = counts.get(r["label"], 0) + 1
            fault_min += sum(1 for s in json.loads(r["state_seq"]) if s > 0)
        meta[split] = {"files": len(recs), "rows": len(recs), "sizeBytes": size, "contentHash": sha, "classCounts": counts, "faultMinuteRatio": round(fault_min / max(1, len(recs) * WINDOW), 4)}
    (data_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    validate_dataset(data_dir)
    return meta


# ================================================================== 读取（评测 / 训练 / 推理共用）
def parse_series(rows: list[dict], source: str = "") -> np.ndarray:
    """标准 CSV 行 -> [60, 8]；缺列直接报错，多于 60 行取最后 60 行，不足则用首行向前补齐"""
    if not rows:
        raise ValueError(f"{source} 为空")
    missing = [c for c in CHANNELS if c not in rows[0]]
    if missing:
        raise ValueError(f"{source} 不符合服务器故障检测标准，缺少列：{', '.join(missing)}（需要：{', '.join(SERIES_COLUMNS)}）")
    vals = [[float(r[c] or 0.0) for c in CHANNELS] for r in rows[-WINDOW:]]
    while len(vals) < WINDOW:
        vals.insert(0, vals[0])
    return np.asarray(vals, dtype=np.float32)


def read_series(path: Path) -> np.ndarray:
    with path.open("r", encoding="utf-8-sig") as f:
        return parse_series(list(csv.DictReader(f)), path.name)


def read_meta(data_dir: Path) -> dict | None:
    return series_io.read_meta(data_dir, TASK)


def load_split(data_dir: Path, split: str) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict]]:
    """返回 (原始遥测 [N,60,8], 状态真值 [N,60], 预警真值 [N,60], 元数据)"""
    raws, ys, ws, metas = [], [], [], []
    for row in read_labels(data_dir, split):
        raws.append(read_series(data_dir / split / row["file_name"]))
        ys.append(json.loads(row["state_seq"]))
        ws.append(json.loads(row["warn_seq"]))
        metas.append({k: row[k] for k in ("file_name", "label", "server", "role", "onset_min")})
    return np.stack(raws), np.asarray(ys, dtype=np.int64), np.asarray(ws, dtype=np.float32), metas


def load_specs(data_dir: Path, metas: list[dict]) -> list[dict]:
    """每个窗口所在机器的规格（来自 meta.json 的 machines）"""
    machines = (read_meta(data_dir) or {}).get("machines", {})
    return [machines.get(m["server"], DEFAULT_SPEC) for m in metas]


def validate_dataset(data_dir: Path) -> None:
    meta = read_meta(data_dir)
    if not meta:
        raise ValueError(f"{data_dir.name}: meta.json 缺失或 task 不是 {TASK}")
    for server, spec in (meta.get("machines") or {}).items():
        if any(k not in spec for k in MACHINE_SPEC_REQUIRED):
            raise ValueError(f"{data_dir.name}: 机器 {server} 的规格缺少 {MACHINE_SPEC_REQUIRED}")
    if not meta.get("machines"):
        raise ValueError(f"{data_dir.name}: meta.json 缺少 machines 机器规格")
    for split in ("train", "test"):
        with (data_dir / split / "labels.csv").open("r", encoding="utf-8") as f:
            header = next(csv.reader(f))
        if header != LABEL_COLUMNS:
            raise ValueError(f"{data_dir.name}/{split}/labels.csv 表头应为 {LABEL_COLUMNS}，实际 {header}")
        first = read_labels(data_dir, split)[0]
        with (data_dir / split / first["file_name"]).open("r", encoding="utf-8") as f:
            sheader = next(csv.reader(f))
        if sheader != SERIES_COLUMNS:
            raise ValueError(f"{data_dir.name}/{split}/{first['file_name']} 表头应为 {SERIES_COLUMNS}，实际 {sheader}")


def run_label(pred_state: np.ndarray | None, fault_prob: np.ndarray) -> int:
    """窗口判定：最长的连续故障段 >= MIN_FAULT_RUN 分钟才算故障。有状态输出时返回该段状态码，否则返回 8（其他异常）"""
    seq = pred_state.tolist() if pred_state is not None else [8 if p >= 0.5 else 0 for p in fault_prob.tolist()]
    best, best_len, run_c, run_len = 0, 0, -1, 0
    for c in seq:
        run_len = run_len + 1 if c == run_c else 1
        run_c = c
        if c > 0 and run_len > best_len:
            best, best_len = c, run_len
    return best if best_len >= MIN_FAULT_RUN else 0
