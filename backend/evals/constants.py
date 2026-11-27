"""评测任务生命周期状态、ID 前缀与内置算法/基准标识常量。"""
from __future__ import annotations

# 评测任务生命周期状态常量
EVAL_STATUS_QUEUED = "queued"
EVAL_STATUS_RUNNING = "running"
EVAL_STATUS_SUCCEEDED = "succeeded"
EVAL_STATUS_FAILED = "failed"

# 各评测通道的评测记录 ID 前缀
EVAL_ID_PREFIX_CAT_DOG = "ev-real-"
EVAL_ID_PREFIX_DEHAZE = "ev-dehaze-"
EVAL_ID_PREFIX_CUSTOM = "ev-custom-"

# 内置随机基线算法的固定镜像摘要与权重哈希占位值
RANDOM_IMAGE_DIGEST = "sha256:random0000000000000000000000000000000000000000000000000000000001"
RANDOM_WEIGHTS_HASH = "sha256:none000000000000000000000000000000000000000000000000000000000000"

# 评测路由分发与查找使用的内置算法及基准 ID
RANDOM_ALGO_ID = "Admin/random"
CAT_DOG_ALGO_ID = "Admin/cat-dog-classifier"
CAT_DOG_BENCH_ID = "cat-dog-cls-bench"
DEHAZE_BENCH_ID = "dehaze-bench"
