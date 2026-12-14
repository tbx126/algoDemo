"""上传包解压、摘要和任务契约。"""
from __future__ import annotations

from pathlib import Path
import hashlib
import io
import shutil
import zipfile

from standards import power_forecast as pstd
from standards import server_fault as sfstd


# 时序标准任务：数据是 CSV 时序窗口，算法接口为 predict_batch
SERIES_TASKS = ("power-forecast", "server-fault")
# 非图像任务：不能用图片校验数据、也不能用图片做冒烟测试
NON_IMAGE_TASKS = ("power-forecast", "server-fault", "signal-processing", "optimization")
SERIES_STANDARDS = {"power-forecast": pstd, "server-fault": sfstd}


SERIES_UPLOAD_NOTICE = (
    "时序标准任务（功率预测 / 服务器故障检测）使用独立的数据格式："
    "数据集还需要标准 meta.json（场站或机器规格），算法需实现标准接口 predict_batch。"
    "自助上传流程暂不支持把它们发布为标准数据集 / 算法，请按标准文档准备后联系管理员接入。"
)

REQUIRED_COLUMNS_BY_TASK: dict[str, list[str]] = {
    "image-classification": ["file_name", "label"],
    "image-dehazing": ["file_name", "clear_file"],
    "object-detection": ["file_name", "label", "x_min", "y_min", "x_max", "y_max"],
    "keypoint-detection": ["file_name", "label", "x_min", "y_min", "x_max", "y_max"],
    "ocr": ["file_name", "text"],
    "semantic-segmentation": ["file_name", "mask_file"],
    "instance-segmentation": ["file_name", "mask_file"],
    "power-forecast": list(pstd.LABEL_COLUMNS),
    "server-fault": list(sfstd.LABEL_COLUMNS),
    "signal-processing": ["file_name", "label"],
    "optimization": ["file_name", "best_known"],
    "custom": ["file_name", "label"],
}


def sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def extract_package(zip_bytes: bytes, dest_dir: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        members = [m for m in zf.infolist() if not m.is_dir() and not m.filename.startswith("__MACOSX/")]
        if not members:
            raise ValueError("ZIP 压缩包为空")
        parts_list = [Path(m.filename).parts for m in members]
        # 若全部文件位于同一顶层目录（例如 train/images/...），自动剥离该顶层前缀
        strip_prefix = ""
        if all(len(p) >= 2 for p in parts_list):
            first = parts_list[0][0]
            if all(p[0] == first for p in parts_list) and first not in ("images", "clear", "masks"):
                strip_prefix = first
        for m in members:
            parts = list(Path(m.filename).parts)
            if strip_prefix and parts[0] == strip_prefix:
                parts = parts[1:]
            if not parts or any(p in ("..", "") for p in parts):
                continue
            target = dest_dir.joinpath(*parts)
            if not target.resolve().is_relative_to(dest_dir.resolve()) or any(":" in part for part in parts):
                raise ValueError("压缩包路径越界")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m, "r") as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
