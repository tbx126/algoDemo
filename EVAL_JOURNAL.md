# EVAL_JOURNAL

由 `/improve-eval` 维护，每轮一行：时间 | 条目 | 结果 | 提交哈希 | 备注

- 2026-11-27 12:40 | S1 POST /real-api/evals 特征测试 | 通过 | 见本提交 | 首轮完整扫描建 EVAL_BACKLOG；agy 写 13 例，第二意见发现 import server 会启动 SF/PF 真实矩阵评测线程的隔离漏洞，返工 1 次补 conftest 屏蔽与 4 类遗漏分支，共 17 例；新增 dev 依赖 httpx2（BSD-3，经用户批准）；测试 diff 575 行超 400 行上限，因纯新增测试文件放行
- 2026-11-27 12:55 | S2 GET 评测列表/详情特征测试 | 通过 | 见本提交 | agy 一次通过，新增 9 例（共 35 例，0.3 秒），diff 166 行；agy(flash-lo) 第二意见无问题；state 文件未改动
- 2026-11-27 13:10 | S3 三个后台执行函数状态流转测试 | 通过 | 见本提交 | agy 写 11 例，第二意见指出 dcp 硬件分支、on_progress(msg=None)、失败路径 isLatestValid 未覆盖，返工 1 次后 15 例；全量 50 例 0.9 秒，state 未改动；新增测试文件 694 行超 400 行上限，纯测试放行
