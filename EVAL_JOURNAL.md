# EVAL_JOURNAL

由 `/improve-eval` 维护，每轮一行：时间 | 条目 | 结果 | 提交哈希 | 备注

- 2026-11-27 12:40 | S1 POST /real-api/evals 特征测试 | 通过 | 见本提交 | 首轮完整扫描建 EVAL_BACKLOG；agy 写 13 例，第二意见发现 import server 会启动 SF/PF 真实矩阵评测线程的隔离漏洞，返工 1 次补 conftest 屏蔽与 4 类遗漏分支，共 17 例；新增 dev 依赖 httpx2（BSD-3，经用户批准）；测试 diff 575 行超 400 行上限，因纯新增测试文件放行
- 2026-11-27 12:55 | S2 GET 评测列表/详情特征测试 | 通过 | 见本提交 | agy 一次通过，新增 9 例（共 35 例，0.3 秒），diff 166 行；agy(flash-lo) 第二意见无问题；state 文件未改动
- 2026-11-27 13:10 | S3 三个后台执行函数状态流转测试 | 通过 | 见本提交 | agy 写 11 例，第二意见指出 dcp 硬件分支、on_progress(msg=None)、失败路径 isLatestValid 未覆盖，返工 1 次后 15 例；全量 50 例 0.9 秒，state 未改动；新增测试文件 694 行超 400 行上限，纯测试放行
- 2026-11-27 13:15 | S4 评测器模板与工作室批量评测测试 | 通过 | 见本提交 | 规模太小低于委派成本，由 Claude 直接写 3 例；全量 53 例 1 秒。安全网 S1–S4 全部完成，下一轮开始重构
- 2026-11-27 13:25 | R1 合并三个后台执行函数重复逻辑 | 暂停 → 13:40 通过 | 见本提交 | agy(pro) 完成重构，53 例测试通过、state 未改动；Claude 审阅后去掉嵌套 lambda 与多余的锁包装（净 -11 行）。做第二意见审阅时 agy 登录失效（AUTH_REQUIRED），按停止条件暂停循环，R1 改动留在工作区待审
- 2026-11-27 13:40 | R1（续） | 通过 | 见本提交 | 用户重新登录 agy 后补做第二意见(pro)：正常路径字段/日志/时间戳完全一致；指出的边界差异（state 为 None、hardware_label 移出锁）经核实不可达（load_state 抛异常或返回完整 dict，hardware_label 无副作用不抛异常）；可读性意见记为 R1b
- 2026-11-27 14:30 | R2 入队评测记录构造函数 _new_queued_eval_run | 通过 | 见本提交 | agy(pro) 一次通过，diff +70/-57；53 例通过、state 未改动；Claude 核对 16 个键顺序与原实现一致；agy 第二意见无行为差异（仅 hardware_label 与 iso_now 求值先后互换，二者均为纯函数）
- 2026-11-27 14:45 | R3 评测魔法字符串改为常量 + _next_eval_id | 通过 | 见本提交 | agy 一次通过，+67/-24；53 例通过、state 未改动；评测代码范围内已无残留字面量；agy 第二意见逐条核对常量值与拆分后的 f-string 完全一致。R4（移出 server.py）判定为架构调整，转入「需人工决定」H2
- 2026-11-27 15:00 | R5 评测任务数据流文档 docs/eval-tasks.md | 通过 | 见本提交 | agy 写 158 行（mermaid 数据流图、字段表、五通道对照表、前端分工、新增通道指引、测试隔离说明、已知问题）；Claude 抽查 6 处事实（测试隔离方式、SF/PF evaluatorVersion 与 id 前缀、getEval 前缀判断、cancelEval、EVAL_LOCK 使用范围、轮询间隔）均与代码一致；文档发现的两处真实问题记为 H3、H4
- 2026-11-27 15:10 | R6 前端评测 API 拆分 | blocked | — | agy(pro) 按约定未改文件、只给方案：需先迁出约 385 行与评测无关的共享底座，超出专项范围，转 H5。前端 typecheck/build 基线通过

## 阶段总结（2026-11-27 15:10，触发停止条件：已无 P0–P2 的 S/M 可做项）

- 完成 9 轮，提交 10 个：安全网 S1–S4（53 个测试，约 1 秒，不触碰 backend/state/）；重构 R1 后台执行函数共用状态更新、R2 入队记录构造函数、R3 魔法字符串常量化；R5 文档 docs/eval-tasks.md
- 返工 2 次（S1 隔离漏洞、S3 遗漏分支），失败 0 次；agy 登录失效暂停 1 次
- 剩余可做：R1b（P3，布尔开关与 lambda 风格统一）、R7（P3，EvalDetailView 拆分，前端无测试只能靠 typecheck/build）
- 需人工决定：H1 import 时启动矩阵评测线程是否改为 startup 事件；H2 评测代码移出 server.py（即拆分 server.py）；H3 取消评测只改前端；H4 EVAL_LOCK 未覆盖全部通道；H5 前端 API 层重组
- 2026-11-27 15:40 | H1 矩阵评测改为 lifespan 启动 | 通过 | 见本提交 | 用户批准；Claude 直接实现（小于委派成本）；新增 1 例测试验证 import 不触发、TestClient 上下文启动时触发；54 例通过；真实 uvicorn 启动日志出现 Application startup complete，/real-api/evals 返回 21 条
- 2026-11-27 15:50 | H4 全部通道评测串行（EVAL_LOCK） | 通过 | 见本提交 | 用户批准；cat-dog/dehaze/unified 三个执行函数在拿到 EVAL_LOCK 后才置 running 并执行评测；确认无嵌套持锁（无死锁风险）；新增 3 例参数化测试验证排队期间保持 queued、释放后完成；57 例通过
- 2026-11-27 16:00 | H3a 真实评测不再假装可取消 | 通过 | 见本提交 | 用户批准；抽出 isRealBackendEval（getEval 复用同一前缀表）；详情页对真实评测显示置灰的取消按钮与原因提示，模拟记录仍可取消；cancelEval 对真实记录抛 409 兜底；typecheck/build 通过，页面目测留到 UI/UX 阶段一并做
- 2026-11-27 16:10 | UI/UX 走查 | 已记录 | — | 浏览器走查评测基准列表/详情、评测任务列表/发起/详情页，整理 U1–U6；发现「运行参数」对真实评测无效（U1，与 H3 同类问题）。improve-eval 命令扩展到 UI 条目，验收增加截图检查
- 2026-11-27 16:25 | U1 发起评测：真实评测不再显示无效的运行参数 | 通过 | 见本提交 | agy 一次通过，+24/-4；抽出 isRealBackendEvalTarget 并让 createEval 复用同一判断；typecheck/build 通过；浏览器 1440px 亮色、375px 亮/暗色截图确认，控制台无报错（暗色需点应用内主题按钮，检查后已切回亮色）
- 2026-11-27 16:40 | U2 排行榜：指标方向、每列最优高亮、主指标标签、算法名不折行 | 通过 | 见本提交 | agy(pro) 一次通过，+58/-16；顺带修复原 best() 在单行时也高亮、空列 Math.max 得 -Infinity 的问题；typecheck/build 通过；1440px 亮色与 375px 暗色截图确认，375px 无页面横向溢出（表格在卡片内滚动），控制台无报错；走查发现窄屏页头拥挤，记为 U7
- 2026-11-27 16:55 | U3 基准卡片：主指标名称/方向/单位放到分数上方，分数带单位 | 通过 | 见本提交 | agy 一次通过，+37/-11；顺带去掉两处 metrics.find(...)! 非空断言（无主指标时回退到第一个指标）；typecheck/build 通过；1440px 亮色、375px 暗色截图确认，无页面横向溢出，控制台无报错
- 2026-11-27 17:20 | U4 评测任务列表：按基准/算法筛选、关键字搜索、筛选写入 URL | 通过 | 见本提交 | 上次会话中断时 agy 未落盘，本次重做；agy(pro) +181/-10；Claude 去掉 agy 在视图里直接 import mock 基准的回退（绕过 API 可见性规则）；typecheck/build 通过；浏览器验证：URL 恢复筛选（4 行）、搜索 1008 剩 1 行且 URL 同步、无结果空状态、清除筛选恢复 21 行且 URL 干净；375px 暗色筛选栏纵向堆叠、无横向溢出、控制台无报错
- 2026-11-27 17:35 | U7 窄屏页头：按钮移到标题下方、面包屑与 chip 不折行 | 通过 | 见本提交 | agy 一次通过，+35/-12（基准详情 + 评测详情）；typecheck/build 通过；375px 两个详情页截图确认标题占满宽度、无横向溢出；1440px 暗色页头与原布局一致，控制台无报错
- 2026-11-27 17:55 | U5 评测详情：吸顶页内导航 + 日志自动换行开关 | 通过 | 见本提交 | agy(pro) 新建 EvalSectionNav.vue（113 行）+ 详情页 +84/-14；typecheck/build 通过；浏览器验证：导航只列出实际存在的分区（本例 5 个），点击「运行日志」平滑滚动且落在吸顶导航下方并高亮；滚动时高亮依次切换 指标→可视化→运行日志（浏览器面板隐藏时不派发 scroll 事件，手动派发后验证）；自动换行开关生效并记住，验证后已关回默认；375px 暗色无横向溢出。控制台中的 vite 500 报错来自 agy 写文件过程中的热更新（组件尚未创建时被引用），刷新后无新报错
- 2026-11-27 18:05 | U6 不存在页面文案 | 通过 | 见本提交 | 太小，Claude 直接改：「Benchmark 不存在」→「评测基准不存在」；StateView 增加可选 backTo/backLabel（默认仍为返回首页，其他页面不变），两个详情页分别返回所属列表；typecheck/build 通过，浏览器确认两处文案与链接

## 阶段总结（2026-11-27 18:05，UI/UX 阶段完成，循环停止）

- 本阶段提交：H1 lifespan 启动矩阵评测、H4 全通道 EVAL_LOCK、H3a 真实评测不再假装可取消；U1 运行参数、U2 排行榜、U3 基准卡片、U4 任务列表筛选、U5 详情页导航与日志换行、U6 文案、U7 窄屏页头
- 后端测试 57 个全部通过；前端每项均过 typecheck/build 与浏览器截图检查（1440px/375px、亮/暗色）
- 剩余：R1b、R7（P3）；需人工决定：H2 拆分 server.py、H3b 后端取消接口、H5 前端 API 层重组；评测标准设计（标准声明指标/可视化、基准表单做选择）待 H2 之后单独立项
- 2026-11-27 18:40 | H2a 抽出 app_state.py（64 行）与 builtin_catalog.py（661 行） | 通过 | 见本提交 | agy(pro) 纯搬移，server.py 1860→1183 行；验证：57 例通过；路由注册顺序与拆分前逐行一致；被删的 419 行非 import 代码全部原样出现在新文件中；真实 uvicorn 下 /real-api/evals、/real-api/health 与基线逐字节相同，/real-api/bootstrap 唯一差异是猫狗算法卡片里 backend/server.py 的文件大小（文件本身变小，符合预期）；新模块不 import server；删除因搬移而不再使用的 io、Path
- 2026-11-27 19:10 | H2b 评测代码移入 backend/evals/ 包 | 通过 | 见本提交 | agy(pro)：constants 23 行、records 160、runners 124、dispatch 172、queries 45、api 32；server.py 1183→716 行（拆分前 1860）；包内依赖一律以模块属性调用，不 import server；测试只改 import 与 monkeypatch 目标（runners 测试 assert 行 0 改动，api 测试 11 条 assert 仅模块前缀变化，规范化后逐条相同；用例数 28+16 不变）；57 例通过；展开所有子路由后注册顺序与拆分前完全一致；真实 uvicorn 下 /real-api/evals、/real-api/health 逐字节相同，bootstrap 仅 server.py 文件大小不同，详情 200 / 不存在 404 文案一致；docs/eval-tasks.md 同步新位置
- 2026-11-27 19:30 | 评测标准设计草案 docs/eval-standard-design.md | 待确认 | 见本提交 | 依据现状（时序 *_std 模块的 METRICS、前端 PRESETS/STD_SERIES_EVALUATORS 重复定义、图像指标写死在 run_unified_evaluation、算法标准 1.0 描述文件）提出：标准声明指标/面板/参数/样本，基准表单只做选择，评测器只依赖标准接口；列出 5 个待决定事项与 S1–S6 实施阶段
