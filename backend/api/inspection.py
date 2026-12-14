"""独立于演示评测中心的双版本实测。"""
import http.client
import io
import threading

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from PIL import Image

from services.deliveries import PRIVATE
from services.inspection import GROUPS, PORTS, recognize, summarize

router = APIRouter(prefix="/real-api/inspection")
lock = threading.Lock()


@router.post("/{name}/compare")
def compare(name: str, service: str = Form(...), box: str = Form("both"),
            knob: int = Form(2, ge=0, le=6), truth: str = Form(""),
            tolerance: float = Form(0, ge=0, le=100000), region: str = Form(""),
            file: UploadFile = File(...)):
    if service not in GROUPS.get(name, ()) or box not in (*PORTS, "both"):
        raise HTTPException(400, "不支持的算法或版本")
    if box in ("both", "white") and not (PRIVATE / "FengyunShenlan" / name / "versions/v0.1/white").is_dir():
        raise HTTPException(403, "本机未登记该算法的白盒私有材料")
    image = file.file.read(16 * 1024 * 1024 + 1)
    if len(image) > 16 * 1024 * 1024:
        raise HTTPException(413, "单张图片上限为 16 MB")
    try:
        with Image.open(io.BytesIO(image)) as im:
            w, h = im.size
            if im.format not in ("PNG", "JPEG") or w * h > 25000000:
                raise ValueError
            im.verify()
        x, y, right, bottom = map(int, region.split(",")) if region else (0, 0, w, h)
        if not (0 <= x < right <= w and 0 <= y < bottom <= h):
            raise ValueError
    except (ValueError, OSError, Image.DecompressionBombError):
        raise HTTPException(400, "请检查 JPG/PNG 图片和区域坐标") from None
    row = {"truth": truth.strip() or None, "tolerance": tolerance}
    with lock:
        for mode in (PORTS if box == "both" else (box,)):
            try:
                row[mode] = recognize(mode, service, image, (x, y, right, bottom), knob)
            except (OSError, http.client.HTTPException, ValueError, AttributeError, KeyError):
                label = "白盒" if mode == "white" else "黑盒"
                raise HTTPException(503, f"{label}服务不可用，请检查本机端口 {PORTS[mode]}") from None
    return {"sample": row, "metrics": summarize(service, [row])}
