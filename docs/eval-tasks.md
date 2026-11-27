# 评测任务（Eval Tasks）架构与维护指南

## 1. 一句话概述

“评测任务”功能支持用户将指定版本的算法与评测基准配对提交评测：后端按算法/基准所属通道分发并持久化为 `queued` 记录，在后台线程执行真实推理与指标计算（`running` → `succeeded` / `failed`），前端通过轮询实时展示进度、日志与可视化图表，并基于 `isLatestValid` 维护各基准排行榜。

---

## 2. 数据流

```mermaid
flowchart TD
    UI["前端发起: NewEvalView / EvalDetailView -> createEval"] --> Check{"realBackendAvailable 且在 REAL_ALGO_IDS x REAL_BENCH_IDS?"}
    Check -- "否" --> Mock["前端本地 mock: Admin/random 生成 ev-rand-* 立即成功; 其余生成 ev-* 经 setTimeout 模拟推进"]
    Check -- "是" --> Post["POST /real-api/evals -> trigger_real_eval"]

    Post --> D1{"1. trigger_eval_sf: 命中 SF ALGOS 或 _benchmarks?"}
    D1 -- "仅一方命中" --> E400_SF["400 报错"]
    D1 -- "双命中" --> Q_SF["写入 server_fault_evals.json (ev-sf-*, queued)"]
    D1 -- "双不命中 (None)" --> D2{"2. trigger_eval_pf: 命中 PF ALGOS 或 _benchmarks?"}

    D2 -- "仅一方命中或 version != v1.0.0" --> E400_PF["400 报错"]
    D2 -- "双命中" --> Q_PF["写入 power_forecast_evals.json (ev-pf-*, queued)"]
    D2 -- "双不命中 (None)" --> D3{"3. algorithmId in DEHAZE_ALGOS 且 benchmarkId == dehaze-bench?"}

    D3 -- "是" --> Q_DH["写入 dehaze_state.json (ev-dehaze-*, queued)"]
    D3 -- "否" --> D4{"4. algorithmId in (cat-dog-classifier, random) 且 benchmarkId == cat-dog-cls-bench?"}

    D4 -- "是" --> Q_CD["写入 real_state.json (ev-real-*, queued)"]
    D4 -- "否" --> D5["5. _trigger_unified_eval: _find_any_benchmark & _find_any_algo_version"]
    D5 -- "任一缺失" --> E404["404 报错"]
    D5 -- "命中" --> Q_UN["写入 custom_state.json (ev-custom-*, queued)"]

    Q_SF --> BG_SF["后台线程 server_fault_api._run_eval (含 EVAL_LOCK)"]
    Q_PF --> BG_PF["后台线程 power_forecast_api._run_eval (含 EVAL_LOCK)"]
    Q_DH --> BG_DH["后台线程 _run_dehaze_eval_bg"]
    Q_CD --> BG_CD["后台线程 _run_eval_bg"]
    Q_UN --> BG_UN["后台线程 _run_unified_eval_bg"]

    BG_SF & BG_PF & BG_DH & BG_CD & BG_UN --> Running["状态置为 running, 回调更新 progress 与 logs"]
    Running -- "异常" --> Failed["status = failed, 写入 finishedAt 与 error"]
    Running -- "完成" --> Succeeded["status = succeeded, 同 algorithmId x algoVersion x benchmarkId 旧记录 isLatestValid = False, 当前置 True"]

    Succeeded & Failed --> Query["查询: listEvals (bootstrap 全量合并) / getEval (GET /real-api/evals/id 实时轮询)"]
    Succeeded --> Board["排行榜: getLeaderboard 过滤 benchmarkId && isLatestValid 后按主指标排序"]
```

补充说明：
- **列表与详情合并顺序**：`list_real_evals` 按 `custom` → `cat-dog` → `dehaze` → `pf` → `sf` 合并返回；`get_real_eval` 按 `find_eval_sf` → `find_eval_pf` → `custom_state` → `real_state` → `dehaze_state` 顺序查找，均未命中返回 `404`。
- **`isLatestValid` 的含义**：同一 `algorithmId × algoVersion × benchmarkId` 组合只允许最新一次成功评测上榜。只有任务成功时才会把同组合历史记录的 `isLatestValid` 设为 `False` 并把当前记录设为 `True`；失败或运行中的任务不会覆盖原有上榜记录。

---

## 3. 评测记录字段表

| 字段名 | 含义 | 何时写入 |
| --- | --- | --- |
| `id` | 评测记录唯一 ID（通道前缀 + 顺序编号 `1001 + len(existing)`） | `queued` |
| `algorithmId` | 算法 ID（如 `Admin/cat-dog-classifier`） | `queued` |
| `algoVersion` | 算法版本号（如 `v1.0.0`） | `queued` |
| `benchmarkId` | 评测基准 ID | `queued` |
| `status` | 生命周期状态（`queued` / `running` / `succeeded` / `failed`） | `queued` 初始写入，流转时更新 |
| `progress` | 进度百分比（`0`–`100`） | `queued` 为 `0`，执行中回调更新，`succeeded` 置 `100` |
| `submittedBy` | 提交用户名（默认 `"admin"`） | `queued` |
| `submittedAt` | 提交时间（东八区 ISO 时间戳） | `queued` |
| `metrics` | 指标字典（如 `top1`、`psnr`、`fault_f1` 等） | `queued` 为 `{}`，`succeeded` 写入 |
| `imageDigest` | 算法镜像/产物摘要（`sha256:...`） | `queued` |
| `weightsHash` | 权重文件哈希（`sha256:...`） | `queued` |
| `evaluatorVersion` | 评测器版本号 | `queued` |
| `params` | 评测运行参数字典 | `queued` |
| `hardware` | 执行硬件标签 | `queued` 写入；`cat-dog` 与 `unified` 在 `succeeded` 时用实测值覆盖 |
| `datasetHash` | 测试集内容哈希（仅 SF / PF 通道） | `queued` |
| `isLatestValid` | 是否为当前算法版本×基准最新有效上榜结果 | `queued` 为 `False`，`succeeded` 置 `True`（并重置同组合旧记录） |
| `logs` | 运行日志列表 | `queued` 写入入队日志，各阶段追加 |
| `startedAt` | 开始执行时间戳 | `running` |
| `finishedAt` | 执行结束时间戳 | `succeeded` / `failed` |
| `durationSec` | 总耗时（秒） | `succeeded` |
| `peakGpuMemGB` | 峰值显存占用（GB；SF/PF 纯 CPU 时为 `None`） | `succeeded` |
| `latencyMs` | 单样本平均推理耗时（ms） | `succeeded` |
| `perClass` | 各类别/分场景指标列表 | `succeeded` |
| `perClassLabel` | 各类别指标区块标题（仅 SF / PF 通道） | `succeeded` |
| `errorSamples` | 误判/最差样本列表（`cat-dog`、`dehaze`、`unified` 通道） | `succeeded` |
| `vizServerFault` | 服务器故障检测多维折线图数据（含 `bestEpoch`，仅 SF） | `succeeded` |
| `vizPowerForecast` | 功率预测多维折线图与基线对比数据（仅 PF） | `succeeded` |
| `error` | 异常信息文本 | `failed` |

---

## 4. 各通道对照表

| 通道 | 适用条件 | state 存储 | 锁 | id 前缀 | 执行函数 | evaluatorVersion |
| --- | --- | --- | --- | --- | --- | --- |
| **SF**（故障检测） | `algorithmId in server_fault_api.ALGOS` 且 `benchmarkId in _benchmarks()`（单边命中报 400） | `backend/state/server_fault_evals.json` | 读写用 `server_fault_api._LOCK`；评测期用 `eval_lock.EVAL_LOCK` | `ev-sf-` | `trigger_eval_sf` → `server_fault_api._run_eval` | `"v1.0.0"` |
| **PF**（功率预测） | `algorithmId in power_forecast_api.ALGOS`、`benchmarkId in _benchmarks()` 且 `algoVersion == "v1.0.0"` | `backend/state/power_forecast_evals.json` | 读写用 `power_forecast_api._LOCK`；评测期用 `eval_lock.EVAL_LOCK` | `ev-pf-` | `trigger_eval_pf` → `power_forecast_api._run_eval` | `"v2.0.0"` |
| **Dehaze**（图像去雾） | `algorithmId in DEHAZE_ALGOS` 且 `benchmarkId == "dehaze-bench"` | `backend/state/dehaze_state.json`（`evals` 字段） | `server._STATE_LOCK`（`_DEHAZE_EVAL_STORE`） | `ev-dehaze-` | `trigger_real_eval` → `_run_dehaze_eval_bg` | `"v1.0.0"` |
| **Cat-Dog**（猫狗/随机） | `algorithmId in ("Admin/cat-dog-classifier", "Admin/random")` 且 `benchmarkId == "cat-dog-cls-bench"` | `backend/state/real_state.json`（`evals` 字段） | `server._STATE_LOCK`（`_CAT_DOG_EVAL_STORE`） | `ev-real-` | `trigger_real_eval` → `_run_eval_bg` | `"v1.2.0"` |
| **Unified**（统一兜底） | 上述均未命中，且 `_find_any_benchmark` 与 `_find_any_algo_version` 均命中 | `backend/state/custom_state.json`（`evals` 字段） | `custom_registry._CUSTOM_LOCK`（`_UNIFIED_EVAL_STORE`） | `ev-custom-` | `_trigger_unified_eval` → `_run_unified_eval_bg` | `bench.get("evaluatorVersion", "v1.0.0")` |

> `backend/eval_lock.py` 中的 `EVAL_LOCK` 目前仅由 SF 与 PF 通道在调用 `evaluate` 期间持有，用于保证标准评测间的耗时与显存峰值测量互不干扰。

---

## 5. 前端页面与组件分工

- **路由（`src/router/index.ts`）**：
  - `/evals` → `EvalListView.vue`
  - `/evals/new` → `NewEvalView.vue`
  - `/evals/:id` → `EvalDetailView.vue`
- **API 层（`src/api/index.ts`）**：
  - `listEvals`：每次调用 `syncRealBackend(true)` 同步 `/real-api/bootstrap` 数据至响应式 `db`，再按用户算法可见性与筛选条件过滤并按 `submittedAt` 降序返回。
  - `getEval`：对以 `ev-real-`、`ev-dehaze-`、`ev-custom-`、`ev-pf-`、`ev-sf-` 开头的记录且后端可用时，直接请求 `GET /real-api/evals/{id}` 刷新最新进度；否则从 `db.evals` 查找。
  - `createEval`：校验权限、版本 `ready` 状态与任务匹配后，在 `realBackendAvailable && REAL_ALGO_IDS.has(...) && REAL_BENCH_IDS.has(...)` 时请求 `POST /real-api/evals`；否则在本地 mock 中模拟推进（`Admin/random` 直接产出 `ev-rand-*`）。
- **页面（`src/views/eval/`）**：
  - `EvalListView.vue`：顶部通过 `getQueueStatus` 展示 GPU 显存、运行/排队计数与预热容器，按状态/“我提交的”Tab 调用 `listEvals` 并交给 `EvalTable.vue` 渲染。
  - `NewEvalView.vue`：提供“算法 × 版本 × 基准”联动选择（支持 URL query 预填，按 `task` 互相过滤，仅 `Admin/random` 通用），执行就绪/匹配/显存三项提交前检查后调用 `createEval` 并跳转详情页。
  - `EvalDetailView.vue`：任务处于 `queued`/`running` 时以 1200ms 间隔轮询 `getEval`；展示指标卡片、复现信息、运行参数、日志、`perClass`、`errorSamples`（仅 `can.testAccess` 可见）与 JSON 导出，并按字段条件渲染 `SfEvalViz.vue` 或 `PfEvalViz.vue`。
- **组件**：
  - `src/components/benchmark/EvalTable.vue`：复用型评测列表表格（支持 `hideAlgo` / `hideBench`），显示任务链接、状态徽标、运行中进度条、已被覆盖标记（`status === 'succeeded' && !isLatestValid`）及主指标。
  - `src/components/serverfault/SfEvalViz.vue`：服务器故障检测专用可视化面板（典型样本逐分钟预测、故障起点对齐曲线、阈值扫描与误报率、检测时延 CDF、训练曲线）；单样本视图受 `showCases`（即 `can.testAccess`）控制。
  - `src/components/powerforecast/PfEvalViz.vue`：新能源功率预测专用可视化面板（参照基线对比、典型场站窗口样本、分时刻 NRMSE、24h 日内对齐均值、绝对误差 CDF、训练/验证收敛曲线）；单样本视图同样受 `showCases` 控制。

---

## 6. 常见修改指引

### 新增一条评测通道需要修改的位置
1. **后端独立模块**（建议参考 `server_fault_api.py` / `power_forecast_api.py`）：定义独立的 state 文件路径、文件读写锁、带固定前缀的 `eval_id` 生成逻辑，实现 `trigger_eval_*`、`list_evals_*`、`find_eval_*` 与 `bootstrap_*`；执行推理评测时使用 `eval_lock.EVAL_LOCK`。若复用 `server.py` 的 `_EvalStateStore` 模式，则需新增状态加载/保存函数、`_EvalStateStore` 实例、ID 前缀常量及 `_run_*_bg`。
2. **后端路由与聚合（`backend/server.py`）**：
   - 若新通道带有算法推理路由，必须在通用路由 `/real-api/algorithms/Admin/{algo_name}/infer` 之前调用 `app.include_router(...)`。
   - 在 `bootstrap`、`trigger_real_eval`（注意放在 `_trigger_unified_eval` 兜底之前）、`list_real_evals` 与 `get_real_eval` 中接入新通道函数。
   - 若有导入时自启线程，需同步在 `backend/tests/conftest.py` 中将其 stub 为 `_noop`。
3. **前端接入**：
   - 在 `src/api/index.ts` 的 `getEval` 前缀判断中加入新 ID 前缀，确保详情页轮询走 `/real-api/evals/{id}`。
   - 若有专用可视化字段，在 `src/types/index.ts` 的 `EvalRun` 与 `src/views/eval/EvalDetailView.vue` 中补充类型和组件挂载。
4. **测试补充**：在 `backend/tests/test_eval_api.py`（路由分发与状态码）和 `backend/tests/test_eval_runners.py`（后台执行函数状态流转）增加对应测试用例。

### 运行测试
```powershell
cd backend; uv run pytest
```

### 测试隔离机制
- **屏蔽导入期后台线程（`backend/tests/conftest.py`）**：在首次 `import server` 前，把 `power_forecast_api.ensure_matrix_evals_pf` 和 `server_fault_api.ensure_matrix_evals_sf` 替换为 `_noop`，避免测试导入阶段启动全量矩阵评测线程。
- **API 层隔离（`backend/tests/test_eval_api.py` 的 `eval_env`）**：
  - `monkeypatch` 替换 `server` 中的 `load_state`/`save_state`、`load_dehaze_state`/`save_dehaze_state`、`load_custom_state`/`save_custom_state` 为内存对象，并让 `load_dataset_meta`/`load_dehaze_meta` 抛错以防误读磁盘。
  - 仅替换 `server.threading` 为 `SimpleNamespace(Thread=FakeThread, Lock=threading.Lock)`，既能捕获后台线程目标与参数而不实际执行，又不影响 `TestClient` 内部 `anyio` 线程。
  - 默认将 `trigger_eval_sf` / `trigger_eval_pf` 替换为返回 `None`，并固定 `hardware_label`。
- **Runner 层隔离（`backend/tests/test_eval_runners.py` 的 `isolated_env`）**：
  - 内存深拷贝模拟三份 state（`_EvalStateStore` 通过 `lambda` 包裹 `load`/`save`，确保运行时查找模块全局函数从而使 `monkeypatch` 生效）。
  - 固定 `iso_now`、`hardware_label` 并替换真实评测函数（`evaluate_version_on_test`、`evaluate_random_on_test`、`evaluate_dehaze_on_test`、`run_unified_evaluation`），直接同步调用三个 `_run_*_bg` 验证进度回调、`isLatestValid` 与异常处理。

---

## 7. 已知问题与待决定事项

- **`server.py` 导入即启动 SF/PF 矩阵评测线程**：模块顶层直接执行 `ensure_matrix_evals_sf()` 与 `ensure_matrix_evals_pf()`，未纳入 FastAPI `lifespan` 或配置开关控制，测试必须依赖 `conftest.py` 在导入前抢先 monkeypatch。
- **评测核心逻辑仍耦合在约 1800 行的 `backend/server.py` 中**：`EvalRequest`、`_EvalStateStore`、`_update_eval_run`、`_new_queued_eval_run`、`_mark_eval_*`、三个 `_run_*_bg` 以及 `trigger_real_eval` / `_trigger_unified_eval` / `list_real_evals` / `get_real_eval` 等评测逻辑尚未像 `server_fault_api.py` 和 `power_forecast_api.py` 那样拆分为独立模块。
- **后端缺少统一互斥与任务取消能力**：`cat-dog` / `dehaze` / `unified` 通道目前未使用 `eval_lock.EVAL_LOCK`，并发触发时未与 SF/PF 评测执行期互斥；前端 `cancelEval` 仅修改本地 `db.evals` 状态，后端无对应的取消接口，已入队或运行中的真实后台线程不会被中止。
