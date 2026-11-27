"""pytest 全局配置：把 backend 加入 sys.path，并兜底屏蔽 SF/PF 矩阵评测线程。

server.py 已改为在 lifespan 中启动矩阵评测（仅 import 不会启动）；这里仍替换为空函数，
防止某个测试用 `with TestClient(app)` 触发 lifespan 时跑真实评测。
"""
import sys
from pathlib import Path

_BACKEND_DIR = str(Path(__file__).resolve().parents[1])
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import power_forecast_api  # noqa: E402
import server_fault_api  # noqa: E402


def _noop():
    return None


power_forecast_api.ensure_matrix_evals_pf = _noop
server_fault_api.ensure_matrix_evals_sf = _noop

import server  # noqa: E402, F401
