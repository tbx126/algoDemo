"""平台健康检查及资产初始化。"""
from __future__ import annotations

from fastapi import APIRouter

from api.power_forecast import bootstrap_pf
from api.server_fault import bootstrap_sf
from app.device import hardware_label
from app.registry import warm_containers
from app.state import (
    CATALOG_LOCK,
    load_cat_dog_meta,
    load_dehaze_meta,
    load_dehaze_state,
    load_ocr_meta,
    load_cat_dog_state,
)
from app.upload_state import UPLOAD_LOCK, load_custom_state
from services.catalog import (
    build_dehaze_algorithms,
    build_dehaze_dataset,
    build_ocr_dataset,
    build_random_algorithm,
    build_cat_dog_algorithm,
    build_cat_dog_dataset,
)


router = APIRouter()


@router.get("/real-api/health")
def health():
    return {"ok": True, "hardware": hardware_label(), "warmContainers": warm_containers()}


@router.get("/real-api/bootstrap")
def bootstrap():
    with CATALOG_LOCK:
        state = load_cat_dog_state()
        dstate = load_dehaze_state()
    meta = load_cat_dog_meta()
    dmeta = load_dehaze_meta()
    ometa = load_ocr_meta()
    cat_dog = build_cat_dog_algorithm(state) if state["versions"] else None
    rand_algo = build_random_algorithm()
    cat_dog_ds = build_cat_dog_dataset(meta)

    algorithms = [cat_dog] if cat_dog else []
    datasets = [cat_dog_ds]

    if dstate and dmeta:
        algorithms.extend(build_dehaze_algorithms(dstate, dmeta))
        datasets.append(build_dehaze_dataset(dmeta))

    if ometa:
        datasets.append(build_ocr_dataset(ometa))

    pf_algos, pf_dss = bootstrap_pf()  # 功率预测标准
    algorithms.extend(pf_algos)
    datasets.extend(pf_dss)

    sf = bootstrap_sf()  # 服务器故障检测标准
    algorithms.extend(sf["algorithms"])
    datasets.extend(sf["datasets"])

    algorithms.append(rand_algo)

    with UPLOAD_LOCK:
        cstate = load_custom_state()
    algorithms = list(cstate["algorithms"]) + algorithms
    datasets = list(cstate["datasets"]) + datasets

    return {
        "algorithm": cat_dog,
        "algorithms": algorithms,
        "dataset": cat_dog_ds,
        "datasets": datasets,
        "realAlgoIds": [a["id"] for a in algorithms],
        "realDatasetIds": [d["id"] for d in datasets],
    }
