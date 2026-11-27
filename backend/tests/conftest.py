"""pytest 全局配置：在首次导入 server 前屏蔽后台矩阵评测自启线程"""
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
