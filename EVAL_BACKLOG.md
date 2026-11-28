# EVAL_BACKLOG

由 `/improve-eval` 维护，范围仅限"评测任务"及配套功能。格式：`[状态] ID | 优先级 | 规模 | 涉及文件 | 描述 | 验收标准`
状态：`[ ]` 待做 · `[x]` 完成 · `[blocked]` 阻塞（写明原因）

## 标准覆盖矩阵（2026-11-28 完整扫描）

✅ 完成 · ⚠️ 有但不对或不全 · ❌ 没有 · 「真实」= 真实后端，「模拟」= 前端模拟已标注，「无」= 未实现

| 任务类型 | A 接口与文件 | B 数据集格式 | C 指标设计 | D 结果可信度 | E 稳定性 | F 呈现 | G 实现方式 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 图像识别 | ✅ | ✅ | ⚠️ Top-K 已声明参数，基准未用 Top-5 | ✅ 已知答案测试（全对 / 全错 / 常数预测，B2）；有随机基线算法 | ✅ | ⚠️ 基准页未说明算法需提供什么、指标含义 | 真实 |
| 图像去雾 | ✅ | ✅ | ✅ PSNR/SSIM | ✅ 已知答案测试（完美复原 50 dB / 偏差 2 灰度级 42.11 dB，B2）；DCP 可作基线 | ✅ | ⚠️ 同上 | 真实 |
| 目标检测 | ✅ | ✅ | ✅ mAP@0.5、mAP@[.5:.95] | ⚠️ 有 mAP 已知答案测试；无参照基线 | ✅ | ⚠️ 无可视化与错误样本 | 真实（仅自建基准） |
| OCR | ✅ | ✅ | ✅ 字符准确率/整行准确率/CER | ⚠️ 已知答案测试已补（B2）；无内置算法故无参照基线 | ✅ | ✅ 基准列表说明无内置基准的原因并提供新建入口（B5/H9） | 真实 |
| 语义分割 / 实例分割 / 关键点 | ⚠️ 前端规划标准（入口、输出、文件，B4） | ⚠️ 前端 labels 规范；关键点规划 keypoints 列 | ⚠️ 规划口径：mIoU / Mask mAP / OKS AP、PCK（B4） | ❌ | ❌ | ✅ 规则页显示规划标准并标注「未接入真实评测器」（B4） | 前端说明（自定义评测器脚本可真实执行） |
| 功率预测 | ✅ 模板 + 自助上传说明 | ✅ | ✅ | ⚠️ 有两条参照基线；无「完美预测满分」测试 | ✅ | ✅ | 真实 |
| 服务器故障检测 | ✅ | ✅ | ✅ | ✅ 指标已知答案测试 + 两条参照基线（全判正常 / 静态阈值告警，B3） | ✅ 含因果性检查 | ✅ | 真实 |
| 信号处理 / 优化求解 / 自定义 | ⚠️ 信号处理、优化求解有前端规划标准（B4）；自定义无 | ⚠️ 仅前端 labels 规范 | ⚠️ 规划口径：准确率 / Macro-F1、最优间隙 / 可行率（B4） | ❌ | ❌ | ✅ 规则页显示规划标准或「尚未定义」 | 前端说明（自定义评测器脚本可真实执行） |

共性缺口：~~前端没有页面读取 `GET /real-api/standards`~~ → B1 已在评测规则页展示算法接口、文件清单、数据集格式与指标口径；~~多数指标口径说明为空~~ → B6 已补齐全部 6 个标准的指标口径，并修正 fault_f1 等 4 个服务器故障指标说明与代码不符之处。

## 页面体验矩阵（2026-11-28 完整扫描，1440px；— 表示本轮未查）

参照：算法 / 数据集列表（`ResourceList`：左侧任务筛选 + 一行标题/搜索/排序/主按钮 + 紧凑卡片）与详情页（页头 + chip 行 + 下划线 Tab + 左正文右 360px 侧栏）。

| 页面 | U-a 风格一致 | U-b 信息密度 | U-c 版式疏朗 | U-d 层级清晰 | U-e 状态 | U-f 窄屏 | U-g 暗色 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 评测基准列表 | ✅ 左侧任务筛选 + 一行标题/搜索/排序/新建，与 ResourceList 一致（U10） | ✅ 说明 1 行、数据集与评测器合并 1 行 chip（U10） | ✅ | ✅ | ✅ 空状态与 ResourceList 一致 | ✅ 375px 筛选栏移到顶部、无溢出 | ✅ |
| 评测基准详情 | ✅ | ✅ | ✅（U11）排行榜默认主指标 + 3 个指标，「全部指标」展开 | ✅ | — | ✅（U7） | — |
| 评测任务列表 | ✅（U9）一行标题 + 计数，与 ResourceList 一致 | ✅（U9）GPU 队列改为一行状态，容器与调度说明收进折叠 | ✅（U9）算法列简称 + 组织头像，1440px 表格不再溢出 | ✅ | ✅（U4） | ✅（U4/U9） | ✅（U9） |
| 评测任务详情 | ✅（U8） | ✅ 顶层卡片 19→9、页面约 2960→2640px；主指标与基线对比在首屏（U8） | ✅ 侧栏合并为一张「运行信息」，运行参数默认折叠（U8） | ✅ 主指标大号突出，其余指标紧凑列表（U8） | — | ✅ 375px 无横向溢出 | ✅ |
| 发起评测 | ✅ | ✅ | ✅ | ✅ | — | — | — |
| 新建评测基准 | ✅ | ✅ | ✅ | ✅ | — | — | — |

## UI/UX（新一轮，按页面体验矩阵）

- [x] U8 | P1 | M | src/views/eval/EvalDetailView.vue | 评测详情精简（U-b/U-c/U-d）：主指标单独突出，其余指标改为紧凑的指标表（不再一指标一卡）；参照基线并入指标区（与主指标对比）；复现信息、运行参数、耗时与显存合并为一张「运行信息」卡，运行参数默认折叠；顶层卡片数明显减少 | typecheck/build；1440/375、亮/暗截图前后对比，顶层卡片数减少、首屏可见主指标与基线对比；控制台无报错
- [x] U9 | P1 | M | src/views/eval/EvalListView.vue + EvalTable.vue | 评测任务列表：GPU 队列卡改为页头右侧一行状态；页头与 ResourceList 对齐；表格算法/基准列显示简称并完整 title，不再截成「Admin/新能源功率预测（LightG…」 | 截图对比
- [x] U10 | P1 | M | src/views/benchmark/BenchmarkListView.vue | 评测基准列表向 ResourceList 看齐：左侧按任务筛选、一行标题/搜索/排序/主按钮；卡片减负（说明 1 行、chip 合并为 1 行） | 截图对比
- [x] U12 | P1 | S | src/views/benchmark/BenchmarkDetailView.vue、src/api/index.ts | B1 后续：getStandard 把「后端不可用 / 请求失败」与「该任务没有标准（404）」都返回 null，评测规则页对真实基准也会显示「尚未定义评测标准，当前基准为前端模拟」，与事实不符（2026-11-28 后端重启期间实测出现）。应区分：404 → 现文案；请求失败 → 「评测标准加载失败」并可重试 | 断开后端时文案正确；截图
- [x] U11 | P2 | S | src/views/benchmark/BenchmarkDetailView.vue | 排行榜指标列过多：默认显示主指标 + 前 3 个指标，其余通过「全部指标」开关展开 | 截图

## 标准设计（新一轮，按标准覆盖矩阵）

- [x] B1 | P1 | M | src/views/benchmark/BenchmarkDetailView.vue、src/api | 「评测规则」读取 `GET /real-api/standards/{task}`：展示算法需提供的文件与入口签名、数据集格式、每个指标的口径说明（F，覆盖全部真实任务） | 截图：图像与时序基准各一个
- [x] B2 | P1 | S | backend/tests | 图像识别、OCR、去雾指标的已知答案测试（完美预测满分、全错为 0 / 预期值）（D） | pytest 通过
- [x] B3 | P2 | S | backend/server_fault_std.py | 服务器故障检测结果加入参照基线（如「全判正常」「CPU 阈值规则」），与功率预测一致（D） | 已知答案测试 + 评测详情可见
- [x] B4 | P2 | M | 前端说明 | 分割 / 关键点 / 信号处理 / 优化求解：在前端给出标准说明（A/B/C），并标注「未接入真实评测」（G） | 截图
- [x] B6 | P1 | S | backend/standards/series.py、server_fault_std.py、power_forecast_std.py、standards/image.py | 标准指标的口径说明 desc 大多为空（功率预测 8 个指标只有考核准确率有说明，图像识别精确率/召回率等为空），评测规则页「口径说明」列显示「—」。为全部标准指标补齐 desc（含公式或口径要点），时序标准在 *_std.METRICS 中补充以保持单一来源 | test_standards 增加「每个指标都有非空 desc」断言；评测规则页无「—」
- [x] B5 | P2 | S | 待查 | OCR 有真实数据集但评测基准列表中没有内置 OCR 基准，查清原因 | 结论记入本文件
  - 结论（2026-11-28）：评测链路与数据都是真实的——统一评测通道 run_unified_evaluation 有 OCR 分支（字符准确率 / 整行准确率 / CER，已有已知答案测试），真实数据集 Admin/sroie-ocr-dataset 已在 bootstrap 中注册，管理员可在「新建评测基准」里基于它创建 OCR 基准（内置评测器 builtin-ocr-cer），厂商自助上传的 OCR 算法也能评测。缺的是**可运行的内置 OCR 算法**：bootstrap 只注册了数据集，前端 mock 中的 OCR 算法（锋云深蓝表计读数）没有真实推理实现，所以没有内置基准与参照基线（OCR·D 仍 ⚠️）。补齐需要引入 OCR 模型或依赖，记为 H9。
## 正确性与稳定性

- 2026-11-28 完整扫描：后端 102 例测试通过、前端 typecheck 通过，未发现 P0；稳定性缺口见矩阵 D 列（参照基线、已知答案测试），已转为 B2、B3。

## 安全网（先完成，锁定现有行为）

- [x] S1 | P0 | M | backend/tests/test_eval_api.py | `POST /real-api/evals` 特征测试：按 algorithmId/benchmarkId 分发到 sf / pf / dehaze / cat-dog / unified 五条通道；cat-dog 未知版本 400、版本不存在 404；dehaze 未初始化 503、版本不存在 404；unified 基准不存在 / 算法版本不存在 404；返回的 run 记录字段（id 前缀、status=queued、progress=0、logs 首行、params、evaluatorVersion）。用内存假 state 替换 load_*/save_* 并拦截 threading.Thread，不跑真实评测 | `cd backend && uv run pytest tests/test_eval_api.py` 通过，耗时 < 30 秒，不写 backend/state/ 下任何文件
- [x] S2 | P0 | S | backend/tests/test_eval_api.py | `GET /real-api/evals` 列表合并顺序（custom 在前，其后 cat-dog、dehaze、pf、sf）和 `GET /real-api/evals/{id}` 查找优先级（sf → pf → custom → cat-dog → dehaze）、不存在返回 404 | 同上
- [x] S3 | P0 | M | backend/tests/test_eval_runners.py | 三个后台执行函数 `_run_eval_bg` / `_run_dehaze_eval_bg` / `_run_unified_eval_bg` 的状态流转：queued→running→succeeded（metrics 等字段写入、同算法版本×基准的旧记录 isLatestValid=False、unified 更新 evalCount）以及异常时 failed + error + `[error]` 日志；用假的 evaluate 函数 | `uv run pytest tests/test_eval_runners.py` 通过
- [x] S4 | P1 | S | backend/tests/test_eval_api.py | `GET /real-api/templates/evaluator`（content-type、文件名）与 `POST /real-api/studio/run-eval`（正常透传、异常转 400） | 同上

## 重构（2026-11-28 起降为 P3，只在阻碍其他条目时做）

- [x] R1 | P1 | M | backend/server.py | 三个后台执行函数结构几乎相同（on_progress / 置 running / 成功写结果并下线旧记录 / 失败写 error），抽出共用的"评测记录更新"辅助函数，各通道只保留差异部分 | S3 测试通过，行为不变
- [ ] R1b | P3 | S | backend/server.py | R1 后续（agy 审阅意见）：_mark_eval_succeeded 的 set_hardware/touch_updated_at 布尔开关不直观；_run_*_bg 中多参数 lambda 与 _st/_cst 占位参数风格不统一，可统一为局部 def；过长单行折行。不建议再抽"生命周期模板"，以免过度抽象 | 全部测试通过
- [x] R2 | P1 | S | backend/server.py | 三处手工拼装 run 记录（queued 初始字典）字段重复，抽出 `new_eval_run(...)` 构造函数 | S1 测试通过
- [x] R3 | P2 | S | backend/server.py | 状态值 "queued"/"running"/"succeeded"/"failed"、id 前缀 "ev-real-"/"ev-dehaze-"/"ev-custom-"、random 算法的假 digest 是魔法字符串，改为模块常量 | 全部测试通过
- [x] R5 | P2 | S | docs/eval-tasks.md | 写清评测任务数据流：创建 → 分发通道 → 入队 → 后台执行（EVAL_LOCK）→ 写 state → 查询/排行榜 | 文档与代码一致
- [blocked] R6 | P2 | M | src/api/index.ts → src/api/evals.ts | 评测相关 API（listEvals、getEval、触发评测等）从 1736 行的 index.ts 抽出，index.ts 重新导出保持调用方不变 | `npm run typecheck` 与 `npm run build` 通过 ｜ 阻塞：需先抽出约 385 行与评测无关的共享底座，见 H5
- [ ] R7 | P3 | M | src/views/eval/EvalDetailView.vue | 288 行，待扫描后决定拆分方式 | typecheck/build 通过

## UI/UX（评测基准、评测任务页面；2026-11-27 浏览器实地走查后整理）

验收：`npm run typecheck` 与 `npm run build` 通过，Claude 在浏览器 1440px 与 375px 宽度下截图确认，亮色/暗色主题都正常；不改后端接口。

- [x] U1 | P1 | S | src/views/eval/NewEvalView.vue | 「运行参数」batch_size / seed / FP16 会随请求发出，但后端 EvalRequest 不接收，真实评测完全忽略它们，界面在做做不到的承诺。真实后端基准改为只读展示该基准评测器的固定参数并说明「由评测标准固定」，仅前端模拟基准保留可编辑 | 选真实基准时不出现可编辑参数
- [x] U2 | P1 | S | src/views/benchmark/BenchmarkDetailView.vue | 排行榜：表头标出指标方向（↑ 越大越好 / ↓ 越小越好），每列最优值高亮，主指标列更醒目；算法名不折行（截断 + title） | 截图确认
- [x] U3 | P2 | S | src/views/benchmark/BenchmarkListView.vue | 基准卡片：Top 分数缺单位与方向，主指标只在卡片底部小字出现；把「主指标 名称 ↑/↓ 单位」放到分数列上方 | 截图确认
- [x] U4 | P2 | S | src/views/eval/EvalListView.vue + EvalTable.vue | 评测任务列表只有状态 Tab：增加按评测基准、算法筛选和关键字搜索（筛选写入 URL query，可分享）；算法名不折行 | 截图确认，刷新后筛选保留
- [x] U5 | P2 | M | src/views/eval/EvalDetailView.vue | 详情页很长（指标卡 → 多个可视化 → 分项 → 日志 → 复现信息）：加页内锚点导航；日志支持「自动换行」切换（现在长行需横向滚动） | 截图确认
- [x] U6 | P3 | S | 两个详情页 | 文案统一：「Benchmark 不存在」→「评测基准不存在」，不存在时按钮改为「返回评测基准列表 / 评测任务列表」 | 截图确认
- [x] U7 | P2 | S | src/views/benchmark/BenchmarkDetailView.vue（如评测详情页同样问题一并处理） | 375px 宽度下页头：「编辑 / 提交评测」按钮与标题同一行，把标题挤成每行 4–5 个字；数据集、评测器 chip 内文字断成多行。窄屏时按钮换到标题下方，chip 内文字不折行（截断 + title） | 375px 截图确认

## H2 拆分 server.py（用户 2026-11-27 批准开始；纯搬移，行为不变）

允许修改测试中 monkeypatch 的替换目标（跟随代码新位置），不允许修改断言。每步都要 57 个测试通过、真实 uvicorn 启动正常、接口路径与注册顺序不变。

- [x] H2a | P1 | M | backend/server.py → app_state.py + builtin_catalog.py | 抽出共享底座：app_state.py（TZ_CN、iso_now、STATE_FILE 等路径常量、_STATE_LOCK、load/save_state、load/save_dehaze_state、load_dataset_meta、load_dehaze_meta、load_ocr_meta）；builtin_catalog.py（read_*_rows、build_real_*、build_random_algorithm、build_dehaze_*、build_ocr_dataset）。server.py 从中导入，路由不动 | 57 例通过；uvicorn 启动后 /real-api/bootstrap 与 /real-api/evals 返回与拆分前一致
- [x] H2b | P1 | M | backend/server.py → backend/evals/ 包 | 评测代码整体移入：constants.py（状态、id 前缀、内置 id）、records.py（_EvalStateStore、记录构造与状态变更）、runners.py（三个后台执行函数）、dispatch.py（通道分发、统一通道、_find_any_*）、queries.py（列表/详情）、api.py（EvalRequest + APIRouter）。依赖一律以模块方式引用（import app_state; app_state.load_state()），测试改为替换源模块属性；server.py 只 include_router | 57 例通过；路由路径与顺序不变；uvicorn 实测

## 需人工决定

- [x] H9（用户选择方案③，已完成：评测基准列表筛选 OCR 且无结果时说明原因，并提供「基于该数据集新建 OCR 基准」入口）| B5 后续：内置 OCR 评测基准需要可运行的内置 OCR 算法。方案：① Tesseract + pytesseract（Apache-2.0，需另装可执行程序）；② 用 PyTorch 训练小 CRNN；③ 不做内置算法，只做前端说明

- H8 | U10 后续：评测基准列表的任务筛选栏与 ResourceList 重复约 5 行分组逻辑和一段筛选栏模板。抽成共用组件需要修改 src/components/layout/ResourceList.vue（不在 /improve-eval 范围内），是否允许？

- [x] H1（用户批准，已完成）| backend/server.py:105-106 在 import 时调用 ensure_matrix_evals_sf/pf 启动后台线程（副作用放在模块顶层）。测试已通过 conftest 屏蔽；是否改为 FastAPI startup 事件属于启动行为变化，需要你来决定
- H2 | 原 R4：把评测代码从 server.py 移到独立包。会连带移动 load_state/save_state/iso_now/_STATE_LOCK 等 server.py 共享设施、产生循环依赖并需改测试的 monkeypatch 目标，实质是拆分 server.py（与 BACKLOG.md 的 H1 同一决定），不在无人值守中执行
- [x] H3a（用户批准，已完成：真实评测的取消按钮置灰并说明原因，cancelEval 对真实记录返回 409；后端取消接口 H3b 未做）| 前端 `cancelEval`（src/api/index.ts）只把本地记录改成 canceled，后端没有取消接口，真实评测线程照常运行；对真实评测记录，下一次轮询会被后端状态覆盖回 running/succeeded。修复需要新增后端取消接口和线程中止机制，属于功能变更
- [x] H4（用户批准，已完成）| `EVAL_LOCK` 只在 SF/PF 通道使用，cat-dog / dehaze / unified 三条通道并发时不与它们互斥，耗时与显存峰值测量可能互相干扰。统一加锁会改变排队行为
- H5 | 原 R6：前端评测 API 拆到 src/api/evals.ts。agy 评估后发现评测函数依赖 db、syncRealBackend、applyRealBootstrap（含算法/数据集/标签/区域下发等迁移逻辑）、watch(db) 持久化等共享底座，要避免循环导入须先把约 385 行抽到 src/api/core.ts，实质是重组整个前端 API 层。两个方案：①先抽 core.ts，再按领域拆 evals/algorithms/datasets/benchmarks；②先把 applyRealBootstrap 按领域解耦再拆
- [x] H6（用户批准，已修复）| 目标检测指标名不副实（custom_registry.run_unified_evaluation）：`map50` 实为 IoU@0.5 下的 F1 = 2PR/(P+R)，`map` = F1 × 0.88 是占位数，均未计算 mAP。修复方案：按类别计算 AP（PR 曲线积分）得到真正的 mAP@50 / mAP@[.5:.95]；这会改变现有检测成绩，按「修 bug 原基准重跑」处理
- [x] H7（用户批准，已修复）| 统一评测通道的显存峰值固定写 0.25 GB（peakGpuMemGB、peak_mem_gb），未测量。修复方案：用 torch.cuda.max_memory_allocated 测量，CPU 推理显示「—（CPU 运行）」，与 SF/PF 通道一致
