"""FastAPI 入口。具体业务由对应路由模块处理。"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from api import algorithms, catalog, datasets, inference, inspection, studio
from api.power_forecast import router_pf
from api.server_fault import router_sf


app = FastAPI(title="AlgoHub Real Backend", version="0.1.0")
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
# 服务器故障检测标准 & 功率预测标准路由：必须先于通用 /real-api/algorithms/Admin/{algo_name}/infer 注册
app.include_router(router_sf)

app.include_router(router_pf)
app.include_router(catalog.router)
app.include_router(datasets.router)
app.include_router(algorithms.router)
app.include_router(inference.router)
app.include_router(studio.router)
app.include_router(inspection.router)
