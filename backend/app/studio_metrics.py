import math

import numpy as np


def _box_filter(img: np.ndarray, r: int) -> np.ndarray:
    """积分图 O(1) 均值滤波（支持 2D 灰度图）"""
    h, w = img.shape
    pad = np.pad(img, ((r, r), (r, r)), mode="reflect")
    cs = np.cumsum(pad, axis=0)
    cs = np.pad(cs, ((1, 0), (0, 0)), mode="constant")
    vert = cs[2 * r + 1 :, :] - cs[: -(2 * r + 1), :]
    cs2 = np.cumsum(vert, axis=1)
    cs2 = np.pad(cs2, ((0, 0), (1, 0)), mode="constant")
    horiz = cs2[:, 2 * r + 1 :] - cs2[:, : -(2 * r + 1)]
    return horiz / float((2 * r + 1) ** 2)


def compute_psnr(pred: np.ndarray, gt: np.ndarray) -> float:
    mse = float(np.mean((pred.astype(np.float64) - gt.astype(np.float64)) ** 2))
    if mse <= 1e-12:
        return 50.0
    return float(10.0 * math.log10(1.0 / mse))


def compute_ssim(pred: np.ndarray, gt: np.ndarray) -> float:
    """标准窗口 SSIM（11x11 均值窗口，RGB 三通道平均）"""
    c1 = 0.01 ** 2
    c2 = 0.03 ** 2
    vals = []
    for ch in range(3):
        x = pred[:, :, ch].astype(np.float64)
        y = gt[:, :, ch].astype(np.float64)
        ux = _box_filter(x, 5)
        uy = _box_filter(y, 5)
        sx = np.maximum(0.0, _box_filter(x * x, 5) - ux * ux)
        sy = np.maximum(0.0, _box_filter(y * y, 5) - uy * uy)
        sxy = _box_filter(x * y, 5) - ux * uy
        num = (2 * ux * uy + c1) * (2 * sxy + c2)
        den = (ux * ux + uy * uy + c1) * (sx + sy + c2)
        vals.append(float(np.mean(num / np.maximum(den, 1e-12))))
    return float(np.mean(vals))
