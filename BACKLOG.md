# BACKLOG

由 `/improve` 维护。格式：`[状态] ID | 优先级 | 规模 | 涉及文件 | 描述 | 验收标准`
状态：`[ ]` 待做 · `[x]` 完成 · `[blocked]` 阻塞（写明原因）

## 待执行

- [x] B1 | P1 | S | backend/server_fault_std.py | `_auc` 未对相同分数取平均秩：分数全相等时，结果随样本顺序在 0~1 之间变化（应为 0.5）。会影响 `fault_auc` 和 `warn_auc`，输出饱和为 0/1 的算法受影响最大 | `uv run pytest backend/tests/test_server_fault_metrics.py` 全部通过
- [ ] B2 | P2 | S | backend/server_fault_std.py | `_prf`、`run_label`、`derive_warn`、`window_label` 没有单元测试 | 为边界情况补测试：空预测、全正、连续段刚好 MIN_FAULT_RUN、预警跨窗口
- [ ] B3 | P2 | M | backend/power_forecast_std.py | `_scores`、`_acc`、`eval_mask`、`persistence` 没有单元测试 | 新增 `backend/tests/test_power_forecast_metrics.py`，覆盖掩码为空、容量为 0 等边界情况
- [ ] B4 | P2 | S | backend/ | 后端没有 lint。先引入 ruff（MIT，dev 依赖）并只开启 `F` 规则（未使用导入、未定义名称等） | `uv run ruff check .` 通过，只修复 F 类问题
- [ ] B5 | P3 | M | backend/*.py | 19 处 `except Exception:` 把异常静默吞掉（custom_registry.py 5 处、各算法 `load_state` 等） | 逐处确认后，至少记录日志或收窄异常类型；行为不变
- [ ] B6 | P2 | S | backend/server_fault_std.py, backend/power_forecast_std.py | 评测没有校验算法输出：fault_prob/warn_prob 含 NaN 或超出 [0,1] 时会静默得到最高秩，AUC 等指标虚高（agy 审阅 B1 时发现，问题早已存在） | 输出含 NaN 或越界时 evaluate 抛出带算法名的 ValueError；补对应测试 ｜ 2026-11-27 评测标准 S2 已在平台层兜底：任何指标为 NaN/Inf 时评测判为 failed；评测器内部的输入校验（报出算法名）仍可另做

## 需人工决定

- H1 | backend/server.py（1804 行）、backend/custom_registry.py（1463 行）过长，需要拆分模块，属于架构调整
- H2 | 前端没有任何测试框架（vitest 等），是否引入需要你来决定
