# 总部算法平台（AlgoHub）全栈 1:1 重构详细规格说明书（Specification）

> **文档目的**：本规格说明书完整描述当前项目（`algoDemo` / 总部算法平台 v0.4.0）的全部业务功能、UI/UX 视觉与交互设计、前端架构、后端 FastAPI 服务与 REST API 契约、评测标准与数学公式、机器学习模型与数据集资产、低代码编排引擎、状态持久化与测试规范，供团队按 1:1 精确复刻整个网站前后端使用。
>
> **编写基准**：基于项目当前完整源码（Vue 3 + TypeScript + Tailwind CSS v4 + FastAPI + PyTorch + LightGBM），不含任何臆造设计；对于当前代码中的混合运行模式（如前端 Demo 模拟评测与后端真实评测通道并存、无真实鉴权中间件等现状）均如实标注。

---

## 目录

1. [系统概述、运行模式与工程配置](#1-系统概述运行模式与工程配置)
2. [视觉设计系统、主题与共享 UI 组件规范](#2-视觉设计系统主题与共享-ui-组件规范)
3. [角色权限体系、领域模型与混合持久化架构](#3-角色权限体系领域模型与混合持久化架构)
4. [前端路由与逐页功能及 UI/UX 规范](#4-前端路由与逐页功能及-uiux-规范)
5. [垂直领域可视化与在线推理组件规范](#5-垂直领域可视化与在线推理组件规范)
6. [后端 FastAPI 架构与完整 REST API 契约](#6-后端-fastapi-架构与完整-rest-api-契约)
7. [评测标准体系、数学公式与五通道执行引擎](#7-评测标准体系数学公式与五通道执行引擎)
8. [内置数据集、机器学习模型与初始化种子数据](#8-内置数据集机器学习模型与初始化种子数据)
9. [自动化测试体系与 1:1 复刻验收清单](#9-自动化测试体系与-11-复刻验收清单)

---

## 1. 系统概述、运行模式与工程配置

### 1.1 系统定位与核心能力

**总部算法平台（AlgoHub）** 是一个面向电力/工业智能运维与多模态 AI 算法的一体化资产收集、合规申报、在线推理、标准化评测、榜单对比、低代码编排实验及 14 区域下发管理平台。交互风格参考 Hugging Face（左侧筛选 + 卡片网格、详情页多 Tab + 右侧推理面板、Markdown 卡片与大纲）。

核心业务域包括：
1. **平台总览与 14 区域授权地图**：全局 KPI 统计、14 区域中国拓扑融合交互地图、任务/业务分布环形图、基准 SOTA 榜首速览与评测动态。
2. **算法资产管理与合规申报**：算法目录、多维筛选、标签管理、在线单图/时序推理、版本构建与审核状态机；支持「标准化算法包（带真实冒烟测试）」与「《智能运维平台算法中心算法标准 1.0》6 步全量申报表（自动生成 `packageinfo.xml` / `managementinfo.json` / `technicalinfo.json`）」双接入模式。
3. **数据集管理与测试集隔离**：数据集严格划分为**训练集（`train`）**与**测试集（`test`）**，独立版本化上传；训练集对所有角色开放浏览与下载，测试集内容及评测样本仅管理员可见（厂商仅可在测试集上发起评测，真值不出平台）。
4. **统一评测中心、基准与排行榜**：融合基准瀑布流卡片与任务队列；支持 S1–S6 标准驱动的配置体系（标准目录勾选指标/面板/参数、有成绩后冻结排名配置、S2 输出结果严格校验、5 条真实后端评测通道、S6 自定义 `evaluator.py`）；支持多算法柱状图对比与精度/速度帕累托前沿散点图。
5. **低代码编排实验台（Studio Beta）**：全屏无限画布 DAG 编辑器，支持拖拽节点、连线、单图试跑、批量测试集对比评测、自动生成标准 `predictor.py` 并一键发布为可评测新算法。
6. **多角色权限、厂商入库与总部-区域下发协同**：支持管理员、14 区域侧、演示账号、厂商账号四类身份实时切换；支持厂商入库申报（《算法标准 1.0》第四部分 1–7 项）、算法审核队列、总部直接下发与区域试用申请审批闭环。

### 1.2 三层混合运行模式（关键架构特征）

重构时必须完整保留项目的混合容错运行架构：
1. **全栈实时模式（默认开发/启动模式）**：前端运行于 `http://127.0.0.1:5173`，Vite 将 `/real-api/*` 代理至后端 FastAPI（`http://127.0.0.1:8000`）。前端启动时并行预取 `GET /real-api/bootstrap`，将真实后端的算法、数据集、基准、评测记录合并进本地响应式状态库。
2. **纯静态离线降级模式**：若 `/real-api/bootstrap` 请求在 **1500ms** 内超时或失败，前端自动标记 `realBackendAvailable = false`，按需动态 `import('@/mock/realBootstrapSnapshot.json')`（不打入首屏主包）注入 11 个后端算法、6 个数据集、5 个基准与 21 条评测记录快照；`getStandard(task)` 同步回退至 `src/utils/standardFallback.ts` 的 `LOCAL_STANDARDS`。
3. **当前前端发起评测的 Demo 模拟模式说明**：
   - 在当前代码 `src/api/index.ts` 中，`isRealBackendEvalTarget()` 返回 `false`，前端 `createEval()` 默认走**轻量前端模拟评测**（生成 `ev-demo-*` 或 `ev-rand-*`，按 450ms → 1150ms → 1900ms 自动推进状态、合成指标与 `buildDemoPanels` 可视化面板、更新排行榜，且支持前端取消）。
   - 同时，后端完整实现并持续运行真实的 `POST /real-api/evals` 五通道评测流水线（生成 `ev-real-*`、`ev-dehaze-*`、`ev-custom-*`、`ev-pf-*`、`ev-sf-*`），且前端 `getEval(id)` 仍对这 5 类前缀实时轮询 `GET /real-api/evals/{id}`，前端在线推理、上传校验、Studio 试跑/批量评测/发布均直连真实后端。

### 1.3 技术栈与依赖版本

#### 前端（`package.json`）
- **运行时依赖**：
  - `vue`: `^3.5.45`（Composition API `<script setup lang="ts">`）
  - `vue-router`: `^5.5.1`（`createWebHashHistory`）
  - `reka-ui`: `^2.11.0`（无样式可访问交互原语：`DialogRoot`、`DropdownMenuRoot`）
  - `lucide-vue-next`: `^1.0.0`（全站线性图标库）
  - `marked`: `^18.2.1`（Markdown 渲染与 TOC 提取）
- **开发与构建依赖**：
  - `vite`: `^8.3.8`、`@vitejs/plugin-vue`: `^6.0.11`
  - `tailwindcss`: `^4.3.5`、`@tailwindcss/vite`: `^4.3.5`、`@tailwindcss/typography`: `^0.5.20`
  - `typescript`: `^6.0.3`、`vue-tsc`: `^3.3.14`、`@types/node`: `^26.6.6`
- **包源与脚本**：
  - `.npmrc` 配置国内 `npmmirror` 镜像。
  - `npm run dev` → `vite`（固定 `127.0.0.1:5173`，`strictPort: true`，忽略监听 `**/backend/**`，`/real-api` 代理到 `http://127.0.0.1:8000`）
  - `npm run backend` → `uv --directory backend run uvicorn server:app --host 127.0.0.1 --port 8000`
  - `npm run typecheck` → `vue-tsc -b`
  - `npm run build` → `vue-tsc -b && vite build`（Rollup 手动拆包：`vendor-vue`、`vendor-ui`、`vendor-marked`）
- **TypeScript 配置（`tsconfig.app.json`）**：`target: ES2022`、`moduleResolution: bundler`、`strict: true`、`noUnusedLocals: true`、`noUnusedParameters: true`、`noFallthroughCasesInSwitch: true`、路径别名 `@/* -> ./src/*`。

#### 后端（`backend/pyproject.toml`）
- **Python**：`>=3.11`（当前环境 Python 3.12），使用 `uv` 管理虚拟环境（`backend/.venv`）。
- **核心依赖**：
  - `fastapi>=0.115.0`
  - `uvicorn[standard]>=0.32.0`
  - `python-multipart>=0.0.12`
  - `pillow>=10.4.0`
  - `torch>=2.5.0`、`torchvision>=0.20.0`（指定南京大学 `pytorch-cu124` CUDA 12.4 索引，默认 PyPI 使用清华镜像）
  - `lightgbm>=4.7.0`
- **开发依赖组（`dev`）**：`pytest>=9.2.0`、`httpx2>=2.16.2`（配合 Starlette/FastAPI `TestClient`）。

#### 一键启动脚本（`start.bat`）
Windows 单窗口一键启动流程：
1. 设置 UTF-8 代码页（`chcp 65001`），窗口标题 `总部算法平台 (前端 5173 / 后端 8000)`。
2. 检查 `node_modules`，不存在则执行 `npm install`。
3. 检查 `backend\.venv\Scripts\python.exe`，不存在则执行 `uv --directory backend sync`。
4. 清理占用 `8000` 端口的旧进程（`netstat -ano` + `taskkill /PID ... /F`），后台静默启动 `uvicorn server:app --host 127.0.0.1 --port 8000`。
5. 若 `5173` 已在监听则直接打开 `http://127.0.0.1:5173/`；否则启动后台 PowerShell 轮询 `127.0.0.1:5173`（最多 30 次 × 500ms）就绪后自动拉起默认浏览器，前台运行 `npm run dev`。

### 1.4 工程目录结构

```text
algoDemo/
├── index.html                        # HTML 入口 + 暗黑模式防闪烁内联脚本
├── package.json / vite.config.ts / tsconfig*.json / .npmrc / start.bat
├── public/
│   ├── logo.png / logo.svg           # 平台图标
│   └── datasets/cat-dog/{cat,dog}_01..09.jpg   # 静态演示样本图
├── docs/
│   ├── eval-standard-design.md       # S1-S6 评测标准演进设计文档
│   └── eval-tasks.md                 # 评测任务五通道维护文档
├── src/
│   ├── main.ts                       # 启动预取 prefetchRealBootstrap() 并挂载 Vue
│   ├── App.vue                       # 布局壳 + 角色/区域 key 重挂载
│   ├── style.css                     # Tailwind v4 主题变量、原子组件类与 prose-readme
│   ├── router/index.ts               # 20 条 Hash 路由定义
│   ├── types/index.ts                # 全量 TypeScript 领域模型
│   ├── stores/{session,toast}.ts     # 会话/角色/主题/权限与全局 Toast
│   ├── api/index.ts                  # 前端服务层、localStorage 持久化、后端同步与 Demo 评测
│   ├── assets/chinaMapData.ts        # 14 区域中国融合拓扑 SVG 路径与弧形标签路径
│   ├── mock/                         # 初始组织/用户/6 项锋云深蓝算法/数据集/基准/评测器/离线快照
│   ├── utils/                        # meta, standard, labels, format, display, markdown, synth, demoPanels, plannedStandards, standardFallback, useAsync
│   ├── components/
│   │   ├── layout/                   # AppHeader, AppFooter, GlobalSearch, ResourceList
│   │   ├── ui/                       # Modal, StateView, StatusBadge, Stepper, DocOutline, MarkdownView, HashText, OrgAvatar, UserAvatar, TaskIcon, TaskBadge, FakeUpload, SynthImage, ToastHost
│   │   ├── form/                     # TextField, TagInput, FileSlot, FormSection, NecessityBadge
│   │   ├── overview/                 # DonutChart
│   │   ├── algo/                     # AlgoCard, DeclarationView, InferenceWidget, TagManagerModal
│   │   ├── dataset/                  # DatasetCard, SeriesSampleView
│   │   ├── benchmark/                # EvalTable, CompareBars, TradeoffScatter
│   │   ├── eval/                     # EvalSectionNav, PanelRenderer, QuickEvalModal
│   │   ├── admin/                    # DispatchModal, EditAlgorithmModal, EditDatasetModal, EditBenchmarkModal
│   │   ├── powerforecast/            # types, PfCaseView, PfEvalViz, PfInferPanel, PfSeriesPreview
│   │   └── serverfault/              # types, SfLineChart, SfCaseView, SfEvalViz, SfInferPanel, SfSeriesPreview
│   └── views/                        # HomeView, LoginView, NotFoundView, algo/*, dataset/*, eval/*, benchmark/*, studio/*, create/*, org/*, admin/*, regions/*
└── backend/
    ├── pyproject.toml / uv.lock
    ├── server.py                     # FastAPI 主入口、中间件、路由注册与 Lifespan
    ├── app_state.py / eval_lock.py / std_api_common.py
    ├── builtin_catalog.py            # 内置算法/数据集/基准卡片构造器
    ├── custom_registry.py            # 自助上传校验、自定义推理/评测器、统一评测引擎与模板生成
    ├── studio_engine.py              # 低代码 DAG 拓扑执行、单图/批量评测、代码生成与发布
    ├── model_registry.py             # 猫狗分类（ResNet18/50/ConvNeXt）与 Admin/random
    ├── dehaze_registry.py            # 去雾（DCP/AOD-Net/FFA-Net/DEA-Net）与 PSNR/SSIM
    ├── power_registry.py / power_lgbm_{common,autoreg,direct,hybrid}.py / power_forecast_{std,api}.py
    ├── server_fault_tcn.py / server_fault_{std,api}.py
    ├── standards/                    # base, image, series, detection_metrics, config, validation, panels, registry, api
    ├── evals/                        # constants, records, runners, dispatch, queries, api
    ├── prepare_*.py / train_*.py     # 数据集准备脚本与模型训练脚本
    ├── data/                         # 6 个内置数据集 + custom/
    ├── models/                       # 内置权重 + custom/ + custom_evaluators/
    ├── state/                        # 10 个 JSON 持久化状态与训练历史文件
    └── tests/                        # conftest + 7 个 pytest 测试模块
```

---

## 2. 视觉设计系统、主题与共享 UI 组件规范

### 2.1 主题初始化与 CSS 变量（`index.html` & `src/style.css`）

#### 防闪烁主题初始化（`index.html` `<head>` 内联脚本）
在 Vue 挂载前同步读取 `localStorage.getItem('algohub-theme')`：
- 若值为 `'dark'`，或未设置且 `window.matchMedia('(prefers-color-scheme: dark)').matches` 为真，则向 `document.documentElement` 添加 `.dark` 类。
- 页面 `<html lang="zh-CN">`，标题固定为 `总部算法平台`，Favicon 为 `/logo.png`。

#### Tailwind v4 配置与设计 Token（`src/style.css`）
- 引入 `@import 'tailwindcss';`、`@plugin '@tailwindcss/typography';` 与 `@custom-variant dark (&:where(.dark, .dark *));`。
- **字体栈**：
  - `--font-sans`: `'Inter', 'PingFang SC', 'Microsoft YaHei', 'Source Han Sans SC', system-ui, sans-serif`
  - `--font-mono`: `'JetBrains Mono', 'Cascadia Code', 'Consolas', ui-monospace, monospace`
- **品牌色（Indigo 色系）**：
  - `--color-brand-50: #eef2ff` / `100: #e0e7ff` / `500: #6366f1` / `600: #4f46e5` / `700: #4338ca`
- **全局图表与状态色（`:root` 亮色 / `.dark` 暗色）**：
  - `--series-1`: `#2a78d6` / `#3987e5`
  - `--series-2`: `#eb6834` / `#d95926`
  - `--series-3`: `#1baf7a` / `#199e70`
  - `--series-4`: `#eda100` / `#c98500`
  - `--chart-grid`: `#e7e5e4` / `#27272a`
  - `--chart-axis`: `#a8a29e` / `#52525b`
  - `--chart-surface`: `#ffffff` / `#111827`
  - `--status-good`: `#0ca30c`、`--status-critical`: `#d03b3b`（不随主题变化，始终配图标与文字）
  - `--status-neutral`: `#94a3b8` / `#64748b`、`--status-muted`: `#d6d3d1` / `#44403c`
- **基础页面样式**：`html { scrollbar-gutter: stable; }`，`body` 背景 `bg-white text-gray-800 antialiased dark:bg-gray-950 dark:text-gray-200`。

### 2.2 通用 `@utility` 组件类与 Markdown 排版

| 类名 | 样式定义 | 用途 |
| :--- | :--- | :--- |
| `.container-page` | `mx-auto w-full max-w-[1440px] px-4 sm:px-6 lg:px-8` | 页面主容器 |
| `.card` | `rounded-xl border border-gray-200 bg-white dark:border-gray-800 dark:bg-gray-900` | 标准卡片 |
| `.btn` | `inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50` | 按钮基类 |
| `.btn-default` | 白底灰框，悬停浅灰 | 次要操作按钮 |
| `.btn-primary` | 亮色黑底白字 / 暗色白底黑字 | 主要操作按钮 |
| `.btn-brand` | `bg-brand-600 text-white hover:bg-brand-700` | 品牌强调按钮 |
| `.btn-danger` | 浅玫瑰红边框与文字，悬停 `bg-rose-50` | 删除/取消危险操作 |
| `.btn-ghost` | 透明边框，悬停浅灰底 | 图标/轻量操作按钮 |
| `.input` | 全宽圆角输入框，聚焦 `border-brand-500 ring-2 ring-brand-500/20` | 文本框/下拉框/文本域 |
| `.label` / `.hint` | 表单标签（`text-sm font-medium mb-1`）与辅助提示（`text-xs text-gray-500 mt-1`） | 表单辅助 |
| `.chip` | `inline-flex items-center gap-1 rounded-md border border-gray-200 bg-gray-50 px-1.5 py-0.5 text-xs` | 标签胶囊 |
| `.tab` / `.tab-active` | 下划线页签；激活态 2px 黑/白底边 + 加粗 | 详情页与后台页签 |
| `.mono` | `font-mono text-[0.85em]` | 代码/标识/哈希/数值 |
| `.table-base` | 通用表格：浅灰表头（`text-xs whitespace-nowrap`）、行下边框 | 排行榜、版本表、评测表 |
| `.prose-readme` | 15px / 行高 1.85 Markdown 文档样式，支持 `h1-h3`（`scroll-mt-20`）、`blockquote`、`pre.code-block`（右上角语言角标 `.code-lang`）及 `.tk-key`/`.tk-str`/`.tk-num`/`.tk-kw`/`.tk-fn`/`.tk-com` 代码高亮色 | 算法/数据集 README |
| `.scroll-thin` / `.no-scrollbar` | 6px 细滚动条 / 保留横向滚动但隐藏滚动条 | 侧边栏与步骤条 |

### 2.3 全局布局壳（`App.vue`、`AppHeader`、`AppFooter`、`GlobalSearch`、`ToastHost`）

1. **`App.vue`**：
   - 外层容器：`route.meta.fullBleed ? 'h-screen overflow-hidden' : 'min-h-screen'`，纵向 Flex。
   - 若 `!route.meta.bare`：渲染 `<AppHeader />` + `<main>` + `<AppFooter v-if="!route.meta.fullBleed" />`；`<RouterView>` 绑定 `:key="route.path + '|' + state.role + '|' + state.region"`，确保切换演示角色或区域时强制重建页面并按新权限重新拉取数据。
   - 始终挂载 `<ToastHost />`（固定右下角 `right-4 bottom-4 z-[100] w-80`，自动 3200ms 消失，支持 `success`/`error`/`info` 三态图标）。
2. **`AppHeader.vue`**（`sticky top-0 z-40 h-14 backdrop-blur`）：
   - **左侧**：Logo（`/logo.png` `28×28`）+ 标题 `总部算法平台`（链至 `/`）+ `<GlobalSearch>`（`md:block`，宽度 `w-64 xl:w-80`）。
   - **主导航（`xl:flex`）**：
     - `算法`（`/algorithms`，`Box`）
     - `数据集`（`/datasets`，`Database`）
     - `评测中心`（`/evals`，`FlaskConical`，匹配前缀 `/evals` 与 `/benchmarks`）
     - `编排实验`（`/studio`，`Workflow`，带琥珀色 `Beta` 徽标）
     - `管理`（`/admin`，`ShieldCheck`，仅 `can.admin` 可见）
   - **右侧动作区**：
     - **新建下拉菜单**（`reka-ui` `DropdownMenuRoot`，`sm:block`，按权限过滤）：`新建算法`/`提交算法（需审核）`（`/algorithms/new`）、`新建厂商`（`/vendors/new`）、`上传数据集`（`/datasets/new`）、`新建评测基准`（`/benchmarks/new`）、`发起评测`（`/evals/new`）。
     - **主题切换按钮**：切换 `state.dark`（`Sun`/`Moon`）。
     - **身份/角色切换器**（`w-72` 下拉菜单）：展示 `<UserAvatar>`、用户姓名及角色/区域副标题；列出 4 类演示身份（管理员、区域侧、演示账号、厂商账号）及描述；当选中 `regional` 时展开 `grid-cols-4` 的 **14 个区域快切按钮**（当前区域为祖母绿底白字）；厂商角色展示「我的厂商主页」链接；底部为「退出登录」→ `/login`。
     - **移动端抽屉（`< xl`）**：展开导航菜单、移动搜索框与新建入口。
3. **`GlobalSearch.vue`**：
   - 输入防抖 150ms 调用 `quickSearch(q)`，按算法（最多 5 条）、数据集（最多 4 条）、评测基准（最多 3 条）分组下拉展示；按 `Enter` 跳 `/algorithms?q=...`，按 `Esc` 关闭。
4. **`AppFooter.vue`**：
   - 左侧 Logo + `总部算法平台 · 统一的算法与数据集评测平台`；右侧快捷链接（算法、数据集、评测中心）+ 提示文字。

### 2.4 共享 UI 与表单组件清单

| 组件 | 路径 | 核心 Props / 交互规则 |
| :--- | :--- | :--- |
| `Modal` | `ui/Modal.vue` | `reka-ui` `DialogRoot` 封装，`v-model:open`，支持 `title`、`description`、`width`（默认 `max-w-lg`）、`#footer` 插槽、`max-h-[88vh]` |
| `StateView` | `ui/StateView.vue` | 统一承载 `loading` / `error`（403 显示权限切换引导、404 搜索无果、其他错误）/ `empty`（含 `#empty` 插槽） |
| `StatusBadge` | `ui/StatusBadge.vue` | `kind="version"\|"eval"`；`building`/`running` 显示旋转 `LoaderCircle`，其余显示彩色圆点 |
| `Stepper` | `ui/Stepper.vue` | 横向步骤指示器：已完成绿底勾选、当前深底数字、未完成灰底数字 |
| `DocOutline` | `ui/DocOutline.vue` | 左侧页边距极简刻度线大纲（`lg:block`），悬停展开标题气泡；60ms 节流滚动监听（阈值 `max(120, innerHeight * 0.4)`），点击平滑滚动 `-80px` 并锁定高亮 1200ms |
| `MarkdownView` | `ui/MarkdownView.vue` | 调用 `utils/markdown.ts`（`marked` GFM）：转义所有原始 HTML 防 XSS，为 `h2/h3` 生成唯一中文友好 slug 锚点并 emit `toc`，内置 `json`/`python`/`bash` 正则词法高亮，外链自动加 `target="_blank" rel="noopener noreferrer"` |
| `HashText` | `ui/HashText.vue` | 截断长哈希/ID（默认 19 字符）+ 一键复制到剪贴板（绿色勾选反馈 1200ms） |
| `OrgAvatar` / `UserAvatar` | `ui/` | 组织圆角方形首字母底色头像；用户头像有 `orgId` 时复用 `OrgAvatar`，否则圆形首字头像（admin 黑、regional 绿、demo 蓝） |
| `TaskIcon` / `TaskBadge` | `ui/` | 12 种任务类型的固定图标与配色映射（见第 3.3 节） |
| `FakeUpload` | `ui/FakeUpload.vue` | 拖拽/点击上传框，保留原始 `File` 对象，展示文件名、大小、100% 进度条与移除按钮 |
| `SynthImage` | `ui/SynthImage.vue` | 有真实 `sampleImages` 时直接渲染 `<img>`；否则基于确定性 `mulberry32` 伪随机在 `<canvas>` 程序化绘制风景/波形/VRP 路径及边界框/多边形标注（保证同 `seed` 与 `labels.csv` 坐标一致） |
| `DonutChart` | `overview/DonutChart.vue` | 交互式 SVG 渐变环形图（带 hover 光晕滤镜、弧宽 `+4px` 膨胀、非激活切片降透明至 `0.32`、中心数字切换为百分比+类目名，支持点击图例路由跳转） |
| `TextField` / `TagInput` / `FileSlot` / `FormSection` / `NecessityBadge` | `form/` | `TextField` 与 `TagInput` 按 **UTF-8 字节数**（`TextEncoder`）实时计数与校验超长；`NecessityBadge` 区分 `required`（必须/红）、`suggested`（建议/琥珀）、`optional`（可选/灰） |

---

## 3. 角色权限体系、领域模型与混合持久化架构

### 3.1 四类角色与权限矩阵（`src/stores/session.ts`）

| 能力 / 可见性 | `admin`（管理员） | `regional`（区域侧） | `demo`（演示账号） | `vendor`（厂商账号） |
| :--- | :---: | :---: | :---: | :---: |
| 算法可见范围（`canSeeAlgo`） | 全部 | 至少有 1 个 `ready`/`building` 版本的已审核算法 | 全部 | 仅本厂商算法 + `Admin` 平台基线算法 |
| 新建/提交算法（`createAlgorithm`） | ✓（直接上线/构建） | ✗ | ✗ | ✓（`needsReview=true`，进入待审核） |
| 上传/编辑数据集（`createDataset`） | ✓ | ✗ | ✗ | ✗ |
| 新建/编辑基准（`createBenchmark`） | ✓ | ✗ | ✗ | ✗ |
| 发起评测（`runEval`） | 任意可见算法 | ✗ | ✗ | 仅自己可见的算法 |
| 在线推理（`infer`） | ✓ | 仅已下发至当前区域的算法（未下发可申请试用） | ✓ | ✓（可见算法） |
| 下载训练集（`downloadTrain`） | ✓ | ✓ | ✓ | ✓ |
| 测试集内容与评测错误样本/敏感面板（`testAccess`） | ✓ | ✗ | ✗ | ✗ |
| 排行榜查看他人成绩（`seeOthersOnBoard`） | ✓ | ✓ | ✓ | ✗（仅看自己行与全局名次） |
| 管理后台与审核（`admin` / `review` / `dispatch`） | ✓ | ✗ | ✗ | ✗ |
| 申请区域试用（`applyTrial`） | ✗ | ✓ | ✗ | ✗ |

### 3.2 14 区域节点与省级拓扑映射（`src/utils/meta.ts` & `src/assets/chinaMapData.ts`）

画布基于中国省级行政区 GeoJSON 拓扑融合（去除内部省界，Albers 等面积圆锥投影，`1000×780`），每个区域包含 `region`、`provinces`、外边界 SVG 路径 `d`、弧形文字路径 `labelPath`、中心点 `(cx, cy)`、包围盒与字号配置：

| 区域节点 | 包含省级行政区 | 区域节点 | 包含省级行政区 |
| :--- | :--- | :--- | :--- |
| `华北` | 山西、北京、天津 | `甘肃` | 青海、甘肃 |
| `蒙古` | 内蒙古 | `新疆` | 新疆 |
| `河北` | 河北 | `宁夏` | 陕西、宁夏 |
| `山东` | 山东 | `西南` | 西藏、四川、重庆 |
| `东北` | 黑龙江、吉林、辽宁 | `南方` | 广西、广东、海南、香港、澳门 |
| `华中` | 湖南、湖北、江西、河南 | `云南` | 云南 |
| `华东` | 安徽、福建、浙江、江苏、台湾、上海 | `贵州` | 贵州 |

### 3.3 任务分类（12 项）与业务分类（6 项）

- **任务分类（`TASKS`）**：
  - **视觉与识别**：`image-classification`（图像识别，`Tags`，天蓝）、`image-dehazing`（图像去雾，`CloudSun`，青色）、`object-detection`（目标检测，`SquareDashedMousePointer`，琥珀）、`semantic-segmentation`（语义分割，`Shapes`，祖母绿）、`instance-segmentation`（实例分割，`Box`，蓝绿）、`keypoint-detection`（关键点检测，`Bone`，玫瑰）、`ocr`（OCR 文字识别，`ScanText`，紫罗兰）
  - **预测与优化**：`power-forecast`（功率预测，`Zap`，靛蓝）、`server-fault`（服务器故障检测，`ServerCrash`，红色）、`signal-processing`（信号处理，`AudioWaveform`，橙色）、`optimization`（优化求解，`Route`，青柠）
  - **其他**：`custom`（自定义任务，`Puzzle`，板岩灰）
- **分类辅助判定**：
  - `SERIES_TASKS = ['power-forecast', 'server-fault']`（数据目录 `series/`，样本称呼「窗口」，耗时称呼「单窗口耗时」）
  - `NON_IMAGE_TASKS = ['power-forecast', 'server-fault', 'signal-processing', 'optimization']`
  - `isImageTask(t)` = 非 `custom` 且不在 `NON_IMAGE_TASKS`（样本称呼「图」，耗时称呼「单图耗时」）
  - `BUILTIN_TASKS = ['image-classification', 'image-dehazing', 'object-detection', 'semantic-segmentation', 'ocr']`
- **业务分类（`BUSINESS_CATEGORIES`）**：`security`（安防）、`inspection`（巡检）、`fire-safety`（消防）、`env-control`（环控）、`production`（生产）、`other`（其他）。
- **支持推理框架（`Framework`）**：`PyTorch` | `ONNX` | `TensorRT` | `OpenCV` | `NumPy` | `Paddle`。

### 3.4 核心领域模型（`src/types/index.ts`）

- **`Org`**：`id`, `name`, `displayName`, `description`, `color`, `members`, `kind: 'team'|'vendor'`, `enName?`, `profile?: VendorProfile`（含 `company`, `contact`, `liaison`, `qualification`, `copyrightFile`, `patentFile`, `otherIpFile`, `createdAt`）。
- **`User`**：`id`, `username`, `displayName`, `email`, `role`, `orgId: string|null`, `region?: RegionName|null`, `active`, `createdAt`, `lastLoginAt`。
- **`Algorithm`**：`id` (`org/name`), `org`, `name`, `displayName?`, `task`, `business`, `framework`, `selfDeveloped?`, `tags`, `summary`, `readme`, `paperUrl?`, `codeUrl?`, `likes`, `evalCount`, `updatedAt`, `versions: AlgoVersion[]`, `files: AlgoFile[]`, `algoYaml`, `labels?`, `sampleImages?`, `declaration?: AlgoDeclaration`。
  - `AlgoVersion.status` 状态机：`submitted` → `pending_review` → `building` → `ready` / `failed`（审核可转为 `rejected`）。
- **`Dataset`**：`id`, `org`, `name`, `task`, `tags`, `summary`, `readme`, `classes`, `train: DatasetPart`, `test: DatasetPart|null`, `likes`, `downloads`, `updatedAt`, `previewSeed`, `sampleImages?`, `realPreview?: { train, test }`。
- **`Benchmark`**：`id`, `name`, `displayName`, `description`, `task`, `datasetId`, `datasetVersion`, `split: 'test'`, `evaluator`, `evaluatorVersion`, `metrics: MetricDef[]`, `enabledPanels?: string[]`, `params?: Record<string, string|number|boolean>`, `standardVersion?: string|null`, `createdAt`, `org`。
- **`EvalRun`**：`id`, `algorithmId`, `algoVersion`, `benchmarkId`, `status`（`queued|running|succeeded|failed|canceled`）, `progress`（0–100）, `submittedBy`, `submittedAt`, `startedAt?`, `finishedAt?`, `metrics: Record<string, number>`, `imageDigest`, `weightsHash`, `evaluatorVersion`, `params`, `hardware`, `durationSec?`, `peakGpuMemGB?`, `latencyMs?`, `isLatestValid`, `perClass?`, `perClassLabel?`, `panels?: EvalPanel[]`, `vizServerFault?`, `vizPowerForecast?`, `errorSamples?`, `logs: string[]`, `error?`。
- **`EvalPanel`**（联合类型，`kind` 5 种）：`EvalTablePanel`（`table`）、`EvalLinePanel`（`line`）、`EvalBarPanel`（`bar`）、`EvalCdfPanel`（`cdf`）、`EvalConfusionMatrixPanel`（`confusion-matrix`），均含 `id`, `title`, `desc?`, `exposesTestData?`。
- **`AlgorithmDispatch` & `RegionTrialRequest`**：记录算法到 14 区域的授权关系（`source: 'direct' | 'approved_request'`）与区域试用申请（`status: 'pending' | 'approved' | 'rejected'`）。

### 3.5 前端本地持久化与后端同步机制（`src/api/index.ts`）

#### `localStorage` 键清单
| Key | 作用 |
| :--- | :--- |
| `algohub-db-v6` | 响应式前端库 `db` 持久化（防抖 300ms 深度监听写入；序列化时自动剔除 `vizPowerForecast` 与 `vizServerFault` 减小体积） |
| `algohub-role` | 当前演示角色（默认 `'admin'`） |
| `algohub-region` | 当前区域侧节点（默认 `'华中'`） |
| `algohub-theme` | 主题偏好（`'dark'` / `'light'`） |
| `algohub:eval-log-wrap` | 评测详情页日志自动换行开关 |
| `algohub-tags-cleaned-v1` | 一次性清理历史冗余标签标记 |
| `algohub-dispatch-all-v1` / `algohub-dispatch-all-real-v3` | 一次性迁移标记：为初始及真实后端算法补齐全部 14 区域默认授权 |

#### 后端同步（`syncRealBackend` & `applyRealBootstrap`）
1. 应用启动在 `main.ts` 立即调用 `prefetchRealBootstrap()`，发起 `GET /real-api/bootstrap`（1500ms `AbortController` 超时）。
2. 同页并发调用复用同一个 `realSyncPromise`；已同步后调用 `syncRealBackend(true)` 时立即返回本地数据并在后台按 **3000ms TTL（`FORCE_SYNC_TTL_MS`）** 节流刷新。
3. `applyRealBootstrap` 合并规则：
   - 跳过位于 `db.deletedRealIds` 中的条目；自动清理 `REMOVED_REAL_IDS`（旧测试 ID 如 `Admin/0x6E`、`Admin/0x07`）与 `LEGACY_REAL_ALGO_IDS`（`Admin/dehaze`），并将 `RENAMED_REAL_ALGO_IDS`（`Admin/0x07 -> Admin/server-fault-tcn`）的区域下发和申请迁移至新 ID。
   - 时序标准算法（`server-fault`/`power-forecast`）的 `task`/`summary`/`readme` 以后端为准；其余算法保留本地修改的 `business`/`framework`/`summary`/`readme` 并调用 `syncAlgoYaml()` 原地同步 YAML。
   - 替换真实后端评测记录（前缀 `ev-real-`/`ev-dehaze-`/`ev-custom-`/`ev-pf-`/`ev-sf-`）时，**保留**前端详情页已按需拉取的 `vizPowerForecast` / `vizServerFault`（防止被精简版 bootstrap 覆盖），同时完整保留前端创建的演示评测记录（`ev-demo-`/`ev-rand-`）。
4. 管理后台提供 `resetPrototypeData()`：清除 `STORE_KEY` 与两个下发迁移键并 `location.reload()`。

### 3.6 后端文件持久化与并发锁架构

- **时区规范**：后端全部时间戳采用东八区（`UTC+08:00`），格式 `isoformat(timespec="seconds")`。
- **持久化状态文件（`backend/state/`）**：
  - `real_state.json`：猫狗分类 3 个版本构建元数据 + `cat-dog-cls-bench` 评测记录（`ev-real-*`）。
  - `dehaze_state.json`：4 个去雾算法版本元数据 + `dehaze-bench` 评测记录（`ev-dehaze-*`）。
  - `custom_state.json`：`{datasets, algorithms, benchmarks, evals}`（自助资产与统一通道评测 `ev-custom-*`）。
  - `power_forecast_evals.json`：功率预测评测记录数组（`ev-pf-*`，含完整 `vizPowerForecast`）。
  - `server_fault_evals.json`：服务器故障检测评测记录数组（`ev-sf-*`，含完整 `vizServerFault`）。
  - 训练日志：`power_state.json`、`power_lgbm_{autoreg,direct,hybrid}_state.json`、`server_fault_tcn_state.json`。
- **四把并发锁及层级约定**：
  1. `eval_lock.EVAL_LOCK`：全进程唯一评测执行锁，5 条评测通道在真正推理与计分期间独占持有，保证延迟与显存峰值不被并发污染；等待期间任务状态保持 `queued`。
  2. `app_state._STATE_LOCK`：保护 `real_state.json` 与 `dehaze_state.json` 读写。
  3. `custom_registry._CUSTOM_LOCK`：保护 `custom_state.json` 及自定义磁盘写入。
  4. `std_api_common.EvalStore.lock`：每个时序评测存储实例独立持锁，写入采用 `.tmp` + `replace()` 且对 Windows `PermissionError` 最多重试 6 次（`0.05 * (attempt+1)` 秒退避），读操作带 `(mtime_ns, size)` 内存缓存。
  - **防死锁层级**：后台线程先获取 `EVAL_LOCK`，内部更新状态时短时获取通道状态锁；HTTP 请求线程绝不获取 `EVAL_LOCK`。

---

## 4. 前端路由与逐页功能及 UI/UX 规范

### 4.1 完整路由表（`src/router/index.ts`，Hash 模式）

| 路径 | 路由名 | 视图组件 | Meta / 备注 |
| :--- | :--- | :--- | :--- |
| `/` | `home` | `HomeView.vue` | 平台总览（内嵌 `RegionMapView`） |
| `/login` | `login` | `LoginView.vue` | `meta: { bare: true }`（无顶栏/底栏） |
| `/algorithms` | `algorithms` | `AlgoListView.vue` | 算法目录（复用 `ResourceList`） |
| `/algorithms/new` | `algo-new` | `NewAlgoView.vue` | 双模式新建/提交算法 |
| `/algorithms/:org/:name` | `algo` | `AlgoDetailView.vue` | 算法详情（4 页签 + 在线推理） |
| `/datasets` | `datasets` | `DatasetListView.vue` | 数据集目录（复用 `ResourceList`） |
| `/datasets/new` | `dataset-new` | `NewDatasetView.vue` | 4 步上传数据集/新版本 |
| `/datasets/:org/:name` | `dataset` | `DatasetDetailView.vue` | 数据集详情（4 页签） |
| `/benchmarks` | `benchmarks` | 重定向至 `/evals` | 保留 `to.query` |
| `/benchmarks/new` | `benchmark-new` | `NewBenchmarkView.vue` | 新建评测基准（S4 标准勾选） |
| `/benchmarks/:id` | `benchmark` | `BenchmarkDetailView.vue` | 评测基准与排行榜（4 页签） |
| `/evals` | `evals` | `EvalCenterView.vue` | 评测中心（基准瀑布流 + 任务队列） |
| `/evals/new` | `eval-new` | `NewEvalView.vue` | 独立发起评测表单 |
| `/evals/:id` | `eval` | `EvalDetailView.vue` | 评测详情与可视化分析 |
| `/studio` | `studio` | `StudioView.vue` | `meta: { fullBleed: true }`（无底栏，满屏画布） |
| `/vendors/new` | `vendor-new` | `NewVendorView.vue` | 新建厂商入库申报 |
| `/vendors/:id/edit` | `vendor-edit` | `NewVendorView.vue` | 编辑厂商（支持改 ID 级联） |
| `/orgs/:id` | `org` | `OrgView.vue` | 厂商/命名空间主页 |
| `/admin/:tab?` | `admin` | `AdminView.vue` | 管理后台（5 页签） |
| `/:pathMatch(.*)*` | `404` | `NotFoundView.vue` | 404 兜底页 |

### 4.2 首页总览（`HomeView.vue`）与 14 区域地图（`RegionMapView.vue`）

- **顶栏状态条**：左侧「平台总览」+ 当前角色可见范围与截止时间；右侧依次展示 GPU 队列胶囊（`gpuName | 已用/总显存 GB | X 运行 · Y 排队`）、区域侧身份时的当前区域胶囊、管理员可见的「N 待下发审批」（链至 `/admin/dispatches`）和「N 待审核」（链至 `/admin/reviews`）。
- **5 列 KPI 卡片**：算法（总数 + `可用版本/总版本`）、数据集（总数 + 样本数与总字节）、评测基准（总数 + 上榜条目数）、评测次数（总数 + 成功率与近 7 天次数）、自研算法（`自研/总数` + 占比 + 紫色渐变进度条）。
- **主 Bento 仪表盘（12 列网格，`min-h-[440px] lg:min-h-[480px]`）**：
  - **左 7 列**：直接嵌入 `<RegionMapView />`：
    - 18px 点阵底纹无限平移缩放画布（`MIN_ZOOM=0.9, MAX_ZOOM=3.2`，`ResizeObserver` 自动适配 1000×780 SVG）。
    - 14 个融合地理多边形按浅/深色区域调色盘渲染（0 授权区域呈中性灰）；每个区域沿 `labelPath` 渲染维多利亚风格衬线弧形标签（当前区域加 `●` 前缀 + 授权数量大字，带描边光晕）。
    - 左上角浮动「总授权次数」KPI（呼吸绿点 + `dispatches.length 项次`）；右下角缩放/重置控件。
    - **悬停**区域实时跟随鼠标展示浮窗（区域名、数量、省份列表、授权算法滚动列表）；**点击**区域固定浮窗（靛蓝高亮描边）支持滚轮浏览并点击跳转算法详情；点击空白/`Esc`/`X` 取消固定。
  - **右 5 列**：
    - 上卡片「算法分布」：带「自研 N」快捷链接及「按任务 / 按业务」切换器，内嵌 `<DonutChart :size="112" :thickness="16" />`（业务分布按数量降序且 `other` 恒置末位）。
    - 下卡片「各基准 SOTA 榜首速览」：选取前 3 个有有效成绩的基准，每卡展示基准标题 + 主指标 + 前 2 名算法与分数。
- **下半区（主列 + 288px 右侧栏）**：
  - 主列：热门算法 / 我的算法（前 6 张 `<AlgoCard>`，2 列网格）+ 热门数据集（前 4 张 `<DatasetCard>`，2 列网格）。
  - 右侧栏：评测基准列表 + 最近评测动态（前 6 条，显示算法、状态、基准、主指标或相对时间）。

### 4.3 算法列表（`AlgoListView` + `ResourceList`）与详情页（`AlgoDetailView`）

#### 列表页（`ResourceList.vue`，算法与数据集共用）
- URL 查询参数双向同步：`q`（250ms 防抖）、`task`、`business`、`selfDeveloped`（`only`/`external`）、`tags`（逗号分隔）、`framework`、`org`、`sort`（`trending`/`updated`/`likes`/`evals`）、`page`（`pageSize=24`）。
- 左侧粘性筛选栏（`lg:w-72`）：任务分类（按 3 组展示）、来源属性（平台自研/外部厂商）、业务分类、标签（默认前 8 个 + 已选，可展开全部，带「管理」按钮打开 `<TagManagerModal>`）、推理框架、组织/厂商下拉（`can.seeOthersOnBoard` 时显示）。
- 主区：已激活筛选项可单独移除或一键清除，2 列卡片网格，底部分页器。
- **`AlgoCard`**：展示组织头像、中文名、`自研` 徽标、状态徽标（非 `ready` 显示版本状态；区域侧显示 `已下发可用`/`试用审批中`/`可申请试用`；管理员显示 `N/14 区域` 下发徽标）、任务图标、业务分类、框架、更新时间、评测次数、点赞数及最多 4 个标签（`+N` 折叠）。

#### 算法详情页（`AlgoDetailView.vue`）
- **页头**：组织头像与链接 / 算法中文名 + `<HashText>` ID + 收藏按钮；操作按钮依权限展示：管理员「下发区域 (X/14)」（`<DispatchModal>`）、「编辑」（`<EditAlgorithmModal>`）、「删除」（二次确认弹窗）；区域侧展示当前区域下发状态胶囊或「申请试用 / 重新申请试用」按钮。
- **区域侧状态横幅**：醒目展示本区域已授权、审批中（含理由与时间）、已驳回（含审批意见）或未下发引导。
- **4 个页签（`?tab=`）**：
  1. **`card`（算法卡片）**：左侧 `<DocOutline>` + `<MarkdownView>`；右侧 400px 侧栏依次放置 `<InferenceWidget>`（在线推理）、管理员可见的「区域下发范围」卡、「评测成绩」卡（各基准最佳有效成绩）与元信息卡。
  2. **`files`（文件与版本）**：版本表格（版本号、状态、变更说明、镜像 digest、权重哈希、显存、`构建日志/审核信息` 弹窗、快捷 `评测` 链接）；下方左右两栏展示文件清单（按 `code`/`config`/`weights`/`doc` 分类）与 `algo.yaml` 源码块。
  3. **`evals`（评测记录）**：发起评测按钮 + `<EvalTable hide-algo />`。
  4. **`declaration`（申报信息，存在 `algo.declaration` 时显示）**：`<DeclarationView>` 左侧 4 张结构化合规卡片（算法属性、技术信息、支持的分析参数、10 项交付材料与 17 项自查统计），右侧 420px 粘性预览面板切换 `packageinfo.xml` / `managementinfo.json` / `technicalinfo.json`。
- **`InferenceWidget`（右侧在线推理组件）**：
  - 支持版本切换（仅 `ready` 版本）；对未授权区域侧用户展示锁定态并可一键发起试用申请。
  - 若任务为 `server-fault` → 委托 `<SfInferPanel>`；若为 `power-forecast` → 委托 `<PfInferPanel>`。
  - 通用推理模式：支持拖拽上传（≤10MB）或点选 3 张示例图（非图像任务提供示例输入按钮）；`Admin/random` 额外提供 12 种输出任务格式下拉选择器；运行按钮模拟冷启动文案（900ms 切为推理中）；画布支持绘制检测框（配 `0..1` 置信度滑块，默认 `0.5`）与分割多边形；去雾任务展示结果图并提供下载按钮；支持折叠查看原始 JSON。

### 4.4 数据集列表（`DatasetListView`）与详情页（`DatasetDetailView`）

- **页头**：`数据集` 标识、组织/名称、点赞按钮、管理员「编辑」（`<EditDatasetModal>`，删去已被标注引用的类别时弹出琥珀警告）、「删除」（联动删除关联基准与评测）、「上传新版本」（跳 `/datasets/new?dataset=...`）。
- **4 个页签（`?tab=`）**：
  1. **`card`（数据集卡片）**：左侧 `<DocOutline>` + 「训练集预览」（`server-fault` 渲染 `<SfSeriesPreview max="12" />`、`power-forecast` 渲染 `<PfSeriesPreview max="12" />`、OCR 特殊白底文本卡网格、其余渲染真实预览或 6 张 `<SynthImage>`）+ `<MarkdownView>`；右侧 360px 侧栏展示训练集/测试集版本与下载按钮（真实数据集走 `/real-api/datasets/{id}/download/{part}`）、`labels.csv` 表头、类别列表与关联评测基准（管理员可一键基于测试集新建基准）。
  2. **`train`（训练集） / `test`（测试集）**：
     - 测试集对非管理员展示虚线锁定提示「测试集内容仅管理员可见」及隔离说明，引导前往评测基准发起评测。
     - 可见态包含版本选择器、统计胶囊（文件数、行数、大小、哈希）、`labels.csv` 前 12 行预览表（点击行弹窗放大对应样本）+ 类别分布横向柱状图 + 样本画廊（图像任务支持「叠加标注 / 原图」切换与分批加载每次 `+18` 张；点击样本弹窗放大，时序样本使用 `<SeriesSampleView>` 宽屏弹窗）。
  3. **`versions`（版本）**：分别展示训练集与测试集的历史版本表，测试集版本列出引用该版本的评测基准徽标。

### 4.5 评测中心（`EvalCenterView.vue`，`/evals`）

统一整合「基准与榜单」和「评测记录」两个视图，所有筛选状态通过 `router.replace` 同步至 URL（`view`, `q`, `task`, `sort`, `tab`, `bench`, `algo`, `rq`）。

- **实时状态与轮询**：顶部工具栏右侧实时显示 GPU 名称及可点击的「运行中 N」「排队中 N」胶囊；只要存在 `running`/`queued` 任务，以 **700ms** 间隔静默轮询 `listEvals()` 与 `getQueueStatus()`，当活跃任务数归零时自动刷新基准榜单卡片。
- **视图 1：基准与榜单（默认）**：
  - 左侧粘性任务分类过滤栏 + 右侧搜索框、排序（最新/上榜数）与响应式 **Masonry 瀑布流网格**（`<640px` 1 列、`640–1279px` 2 列、`>=1280px` 3 列，按 `4 + max(1, top.length)` 贪心分配至最短列）。
  - 每张基准卡片展示：标题与任务徽标、测试集及版本链接、**Top-5 排行榜预览**（前 3 名金/银/铜 `<Medal>` 图标，4–5 名数字序号，格式化主指标分数）、底栏上榜数、可点击的「N 次评测」跳转任务列表按钮、相对时间及「评测」快捷按钮（弹出 `<QuickEvalModal>`）。
- **视图 2：评测记录**：
  - 状态页签（全部、我提交的、运行中、排队中、成功、失败）+ 基准/算法/关键词组合筛选 + `<EvalTable>`。

### 4.6 评测基准详情页（`BenchmarkDetailView.vue`，`/benchmarks/:id`）

- **页头横幅（琥珀浅渐变背景）**：基准名称、说明、结构化元信息（测试集链接、评测标准及版本——未接入真实后端的任务自动回退 `PLANNED_STANDARDS` 并打「规划标准 · 未接入真实评测器」徽标、主指标口径说明及「完整评测规则 →」快捷跳转）、管理员「编辑」按钮（`<EditBenchmarkModal>`，若基准已有成功评测则按 S3/S4 冻结 `datasetVersion` 与 `metrics`，仅允许修改名称、说明与 `enabledPanels`）与「发起评测」按钮（`<QuickEvalModal>`）。
- **活跃轮询**：基准下有活跃评测任务时每 **700ms** 静默刷新列表，完成后自动重载排行榜。
- **4 个页签**：
  1. **`board`（排行榜）**：
     - 默认展示前 4 列指标（主指标 + 3 项），可展开/收起全部指标；点击任意指标列头可切换升降序排序。
     - 每行提供复选框支持最多勾选 **4 个算法** 进行对比（第 5 次勾选 Toast 提示上限）；最优值列在 `can.seeOthersOnBoard && rows.length > 1` 时绿字加粗高亮。
     - 勾选算法后下方出现 `<CompareBars>` 多维横向柱状对比图（4 组固定主题色，悬停某条时其余半透明）。
  2. **`chart`（精度 / 速度）**：`<TradeoffScatter>` 响应式 SVG 散点图（X 轴耗时 ms，Y 轴主指标，自动计算并虚线绘制**帕累托前沿**，前沿与选中点内联显示名称，点击点同步勾选对比状态）。
  3. **`runs`（全部评测）**：`<EvalTable hide-bench />`。
  4. **`rules`（评测规则）**：展示评测标准（算法入口签名、输入通道、输出字段清单、算法包检查项、数据集目录与必需列）、指标配置表（含口径说明与已知问题标注）、分时序/图像区分的评测隔离流程图，以及评测器说明与可调参数表单（管理员可在线修改并 `updateEvaluator` 保存）。

### 4.7 发起评测（`NewEvalView`）与评测详情页（`EvalDetailView`）

#### 发起评测（`NewEvalView.vue` & `QuickEvalModal.vue`）
- 支持 URL query 预填 `algo`、`v`、`bench`；算法与基准按 `task` 双向互斥联动过滤，仅 `Admin/random` 通用适配所有任务。
- 提交前检查版本 `ready` 状态、任务匹配性、显存是否超过 `gpuMemTotal`；非真实固定参数目标时提供 `batch_size`（1–256，默认 16）、`seed`（默认 42）、`fp16`（默认 true）配置。

#### 评测详情页（`EvalDetailView.vue`，`/evals/:id`）
- **实时轮询**：任务为 `queued`/`running` 时每 **1200ms** 轮询 `getEval(id)`。
- **操作按钮**：进行中且为提交者/管理员显示取消按钮（真实后端前缀记录禁用取消并提示「暂不支持中途取消」）；终态且有评测权限显示「重新评测」按钮。
- **粘性章节导航（`<EvalSectionNav>`）**：60ms 节流滚动定位，点击平滑滚动并锁定 900ms，动态展示存在的区块：`指标`、`可视化`、`分项结果`、`错误样本`、`运行日志`、`复现信息`。
- **核心区块**：
  1. **指标卡（`#eval-metrics`）**：左列超大字体主指标 + 集成的参照基线对比（来自 `vizPowerForecast.baselines` 或 `vizServerFault.baselines`，自动计算相对最佳基线的百分点差值并红/绿标注）；右列 2–4 列次要指标网格。
  2. **可视化区（`#eval-viz`）**：优先使用通用数据驱动组件 `<PanelRenderer>`（按 `bench.enabledPanels` 过滤 `run.panels`）；若无 `panels` 则无缝回退专用组件 `<SfEvalViz>` 或 `<PfEvalViz :show-baselines="false" />`。
     - **`PanelRenderer.vue` 支持 5 种通用面板**：`table`（支持高亮行）、`line`（520×210 SVG 多折线+图例+虚线）、`bar`（横向百分比/数值条）、`cdf`（蓝色面积累计分布+P50 绿虚线/P90 琥珀虚线）、`confusion-matrix`（对角线祖母绿/非对角线玫瑰红透明度热力图）。凡 `exposesTestData: true` 的面板对非管理员渲染虚线锁遮罩。
  3. **分项结果（`#eval-per-class`）**：按分数升序排列的水平柱状图（突出短板类别）。
  4. **错误样本（`#eval-errors`）**：仅 `can.testAccess` 且图像任务成功时展示，网格列出真实误判/最差图片、真值标签、误判标签与置信度。
  5. **运行日志（`#eval-logs`）**：暗色终端框，支持持久化「自动换行」开关（`algohub:eval-log-wrap`），高亮 `[evaluator]` 绿色与错误行红色。
  6. **右侧复现信息（`#eval-repro`）**：总耗时、单样本耗时、峰值显存（CPU 显示 `—（CPU 运行）`）、起止时间、镜像 digest、权重哈希、测试集版本、评测器版本、硬件、折叠参数 JSON 与「下载评测结果 JSON」（`${run.id}.json`）。

### 4.8 低代码编排实验台（`StudioView.vue`，`/studio`）

全屏可视化 DAG 编排器（仅过滤图像类真实数据集与已就绪图像类算法）。

- **5 类画布节点（宽 `264px`，端口中心 `Y=49px`）**：
  1. `dataset`（天蓝，仅输出）：选择 `datasetId`、`sampleIndex`（0–49）。
  2. `preprocess`（琥珀，单入单出）：`gamma`（0.7–1.4）、`contrast`（0.8–1.4）、`sharpen`（0–1.5）、`denoise`（3×3 中值滤波）、`maxSide`。
  3. `algorithm`（靛蓝，单入单出）：选择 `algorithmId` 与 `ready` 版本号。
  4. `postprocess`（紫罗兰，单入单出）：`blendOriginal`（0–0.4 残差融合）、`sharpen`（0–1.5）、`saturation`（0.8–1.4）、`gamma`（0.8–1.3）、`autoContrast`。
  5. `evaluator`（祖母绿，多分支汇聚终点，无输出）：自动对比所有接入分支。
- **3 套内置预设流程**：
  - `dehaze-opt`（去雾调优，默认）：6 节点 6 边，基线 DEA-Net 支路 vs 预处理 → DEA-Net → 后处理融合优化支路双路汇聚评测。
  - `dehaze-compare`（三算法对比）：5 节点 6 边，DEA-Net / FFA-Net / DCP 三路并行对比。
  - `catdog-opt`（猫狗增强）：4 节点 3 边，猫狗测试集 → 增强预处理 → `cat-dog-classifier@v3.0.0` → 评测。
- **画布与交互机制**：
  - 缩放范围 `0.3..2.2`；采用 `translate(Math.round(x)px, Math.round(y)px)`（缩放等于 1 时省略 `scale()` 避免 Chromium 字体模糊），20px 点阵背景同步平移缩放。
  - 支持空白左键拖/中键拖/`Space`+拖/滚轮平移、`Ctrl/Cmd`+滚轮光标中心缩放、5px 网格吸附拖拽、拖拽/点击左侧面板添加节点。
  - **点击式连线**：点输出口进入连线态（光标跟随虚线三次贝塞尔曲线 `dx = max(52, |x2-x1|*0.45)`）→ 点目标输入口成边（拦截自环与重复边）；点击已有连线（16px 隐形命中区，悬停变红）直接删除。
  - **撤销/重做栈**：上限 50 步，JSON 快照去重，检视器滑块用 `beginConfigEdit`/`commitConfigEdit` 合并单次拖动。
  - **快捷键**：`Ctrl+Z`/`Ctrl+Y`/`Ctrl+Shift+Z`、`Ctrl+0`（适配视图）、`Ctrl +/-`、`Space`（平移）、`Esc`（取消连线）、`Delete`/`Backspace`（删节点）。
- **节点卡与右侧检视器（`w-[340px] xl:w-[376px]`）**：
  - 运行前显示拓扑上下游与参数摘要；运行后节点内嵌「输入 → 输出」双图缩略图、分类 Top-2 概率条或分支指标卡片（点击缩略图打开高清灯箱弹窗）。
  - 右侧检视器上方展示当前节点 `IN`/`OUT` 真实张量/图像/指标明细与上下游快跳芯片，下方为实时参数表单。
- **执行、结果抽屉与发布**：
  - 「单图试跑」→ `POST /real-api/studio/run-sample`，展开底部可折叠抽屉（最大高度 230px）并列展示原图、GT 与各支路视觉/指标。
  - 「批量评测」（样本数可选 6/12/25/50，默认 12）→ `POST /real-api/studio/run-eval`，展示各分支均值指标与单图延迟对比表。
  - 「发布新算法」弹窗：自动推断任务类型，调用 `POST /real-api/studio/preview-code` 实时预览生成的 `predictor.py`，校验标识（`/^[a-z0-9][a-z0-9-]{1,48}$/`）后调用 `POST /real-api/studio/publish` 落盘并通过冒烟测试，成功后跳新算法详情页。

### 4.9 四大创建/编辑向导

1. **新建/提交算法（`NewAlgoView.vue`，`/algorithms/new`）**：
   - **模式一（推荐）：标准化算法包接入**：填写组织、英文标识、中文名、任务/业务/框架/版本/显存/简介/标签，可下载当前任务的标准模板 `.zip`（`/real-api/templates/algorithm/{task}`），上传 `.zip` 或单文件 `predictor.py` 后必须先点击「运行在线冒烟测试」（`POST /real-api/algorithms/validate`）通过后方可提交（`POST /real-api/algorithms`）。非图像任务展示琥珀提示说明自助上传暂不支持。管理员可使用「一键填写示例数据」自动拉取模板并跑通冒烟测试。
   - **模式二：完整入库申报表（《算法标准 1.0》6 步向导）**：
     - 步骤：`0 基本信息` → `1 封面与应用条件` → `2 技术信息` → `3 分析参数` → `4 交付材料` → `5 确认提交`。
     - 严格按标准执行 **UTF-8 字节上限**校验（如 `id` ≤30B、`name.zh_CN` ≤50B、`name.en_US` ≤150B、`classifications` 每项 ≤10B、`places` 每项 ≤30B、`descZh` ≤1000B、`descEn` ≤1500B、`cover.fileName` ≤50B、`conditions.*` ≤100B、`chip`/`specification` ≤20B、`regulation.input/output` ≤5000B、`eventCode` ≤50B）。
     - 交付材料覆盖第四部分 8–17 共 10 项（含必须/建议/可选分级），内容自查覆盖 18–34 共 17 项（算法说明文档 8 项 + 模型说明文件 9 项）。
     - 第 6 步实时预览自动生成的 `packageinfo.xml`、`managementinfo.json`、`technicalinfo.json`（自动裁剪空值）。
2. **上传数据集（`NewDatasetView.vue`，`/datasets/new`）**：
   - 仅管理员可访问。4 步向导：`上传目标`（新建数据集先传训练集 / 为已有数据集追加训练集或测试集新版本）→ `上传数据`（展示目录树与 `labels.csv` 表头，提供标准示例包下载与可选浏览器端本地 `labels.csv` UTF-8+BOM 校验）→ `校验结果`（有真实 `.zip` 时走 `POST /real-api/datasets/validate` 服务端解压校验，展示检查清单、前 8 行表格与类别分布）→ `确认发布`。
3. **新建评测基准（`NewBenchmarkView.vue`，`/benchmarks/new`）**：
   - 仅管理员可访问。选择已上传测试集的数据集后自动调用 `GET /real-api/standards/{task}` 加载标准目录：
     - **标准模式（S4）**：从标准 `metrics` 勾选指标（至少 1 项）并单选 `primary_ok` 主指标，勾选 `enabledPanels`（标明「厂商不可见」），按 `params` 渲染类型化控件。
     - **自定义评测器模式（S6）**：下载 `evaluator.py` 模板并上传脚本，自由配置指标表。
     - 可勾选附加平台性能指标（耗时、峰值显存），名称限 20 字、说明限 40 字。
4. **新建/编辑厂商（`NewVendorView.vue`，`/vendors/new` & `/vendors/:id/edit`）**：
   - 仅管理员可访问。按第四部分 1–7 项分节填写：厂商标识（`packageinfo.xml`）、企业主体信息（含 18 位统一社会信用代码正则 `/^[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}$/` 与营业执照）、企业联系方式、对接人信息、行业资质证书（支持勾选「暂无相关行业资质」改为上传情况说明）、软著、专利、其他知识产权。
   - 右侧粘性「申报材料完整度」进度条支持点击跳转各节；新建模式可勾选同步为对接人开通厂商账号并在弹窗一次性展示临时密码；编辑模式修改 `vendorId` 时后端/前端状态级联更新其所有算法 ID、评测记录、数据集与用户 `orgId`。

### 4.10 组织主页（`OrgView`）、管理后台（`AdminView`）与登录/404

- **`OrgView.vue`（`/orgs/:id`）**：组织头像、类型徽标（厂商/命名空间/内部团队）、描述、算法/数据集两页签；侧栏展示厂商账号列表（仅管理员与本厂商可见）及入库申报摘要（仅管理员可见，支持跳转编辑）。
- **`AdminView.vue`（`/admin/:tab?`，仅管理员）**：5 个页签：
  1. `users`（用户与账号）：搜索、重置演示数据（带二次确认弹窗）、新建账号（含角色联动组织/区域选择与一次性临时密码展示）、编辑、启用/停用。
  2. `reviews`（审核队列）：展示所有 `pending_review` 算法版本详情与 3 条安全/许可核查要点，填写备注后可「驳回」（备注必填）或「通过并构建」（真实算法调 `POST /real-api/algorithms/{id}/approve`，前端 mock 3 秒模拟构建完成）。
  3. `dispatches`（区域下发与审批）：上方展示待审批的区域试用申请卡片（通过自动写入下发记录，驳回需填原因）及近期 10 条已处理记录；下方展示全部已审核算法的区域下发总览表，每行可打开 `<DispatchModal>` 批量勾选 14 区域（新勾选区域若有待审申请自动置为通过）。
  4. `vendors`（厂商）：厂商卡片网格 + 新建/查看/编辑入口。
  5. `tags`（标签）：全局标签新建、引用计数、点击跳转筛选、行内重命名（同步所有算法与 `algo.yaml`）与删除。
- **`LoginView.vue`（`/login`）**：左右分栏静态登录页（左侧暗黑极光品牌区，右侧账号密码表单，500ms 模拟跳转 `/`）。
- **`NotFoundView.vue`**：居中 `404` + 返回首页按钮。

---

## 5. 垂直领域可视化与在线推理组件规范

### 5.1 通用 SVG 时序折线图引擎（`src/components/serverfault/SfLineChart.vue`）

服务器故障检测与新能源功率预测两套领域视图共用 `SfLineChart.vue`，并共用独立色彩作用域 `.sf-viz` / `.sf-viz-scope`：
- **亮/暗色 8 序列调色盘**：
  - `--v7-s1`: `#2a78d6` / `#3987e5`、`--v7-s2`: `#eb6834` / `#d95926`、`--v7-s3`: `#1baf7a` / `#199e70`、`--v7-s4`: `#eda100` / `#c98500`
  - `--v7-s5`: `#e87ba4` / `#d55181`、`--v7-s6`: `#008300` / `#0ca30c`、`--v7-s7`: `#6250d6` / `#9085e9`、`--v7-s8`: `#e34948` / `#e66767`
  - `--v7-band-fault`: `rgba(227,73,72,0.12)` / `0.18`、`--v7-band-warn`: `rgba(237,161,0,0.14)` / `0.20`、`--v7-pred`: `#eb6834` / `#d95926`
- **核心渲染能力**：
  - `ResizeObserver` 响应式宽度（最小 240px，默认 560px）；自动计算 `niceStep`（`[1, 2, 2.5, 5, 10] × 10^k`），全整数 X 轴强制整数步长。
  - 序列支持 `null` / 非有限值断点、`step: true` 阶梯线（`H{X}V{Y}`）、`area: true` 10% 透明面积填充、`dashed: true` 虚线（`4 3`）。
  - **三类背景区段带（`bands`）**：左右各扩展半个 X 步长；`fault`/`warn` 为半透明填充矩形；`pred` 采用唯一 ID 45° 斜纹 `<pattern>`（`opacity: 0.45`）+ 底部 4px 实色条，确保与红色 `fault` 重叠时仍清晰区分。
  - 垂直虚线标记（`markers`）+ 顶部标签。
  - **交互式悬浮提示**：鼠标移动吸附最近 X 索引，绘制垂直准星线与 `r=4` 圆点，浮窗在 `X > 0.62 * width` 时自动左翻防止溢出。

### 5.2 新能源功率预测组件族（`src/components/powerforecast/`）

1. **`PfCaseView.vue`**：单个 48 小时日前预测窗口（X 轴 `[-23..0, 1..24]`，前一天实测与次日真值/预测在索引 23 衔接，`x=0.5` 标注 `00:00 发布预测`）。
   - 上图（功率 MW）：前一天实测（灰）、次日真值 GT（蓝）、算法预测（橙面积）、`NWP + 名义曲线` 基线（紫虚线）；光伏场站注明仅考核 `6:00–19:00`。
   - 下图（主导气象）：光伏显示辐照度（`W/m²`）、风电显示风速（`m/s`），叠加前一天实测与次日 NWP 预报曲线。
2. **`PfEvalViz.vue`**：评测详情 5 面板仪表盘（参照基线对比、`showCases` 控制的典型场站窗口切换、24h 分时刻 NRMSE 曲线、24h 日内平均出力对齐曲线、绝对误差 CDF、训练/验证损失与准确率双图收敛曲线并标注 `bestEpoch`）。
3. **`PfInferPanel.vue`**（嵌入 `InferenceWidget`）：
   - 挂载拉取 `GET /real-api/power-forecast/standard` 与 `GET /real-api/power-forecast/samples?dataset=...&limit=5000`。
   - 支持上传 9 列 24h CSV（≤2MB，需选择 `wind`/`solar` 与装机容量 MW），或点击任意场站按钮轮询抽取训练集样本并自动推理，提供「下载示例 CSV」「换一个同场站窗口」按钮。
   - 结果区展示 3 张 KPI 卡（次日均值 MW、次日峰值 MW、样本准确度）+ 紧凑模式 `<PfCaseView compact />`。
4. **`PfSeriesPreview.vue`**（嵌入 `DatasetDetailView`）：按场站分层轮询抽样（最多 24 条），点击胶囊请求 `GET /real-api/datasets/{id}/series/{part}/{file}` 渲染 `<PfCaseView />`。

### 5.3 服务器故障检测组件族（`src/components/serverfault/`）

- 9 个标准状态码（`SF_STATES`）：`0: 正常`, `1: CPU过载`, `2: 内存泄漏`, `3: GPU过热`, `4: 磁盘IO饱和`, `5: 网络异常`, `6: 显存泄漏`, `7: 内存IO雪崩`, `8: 其他异常`。
- 8 通道遥测：`cpu_pct`, `cpu_temp_c`, `mem_pct`, `gpu_pct`, `gpu_temp_c`, `gpu_mem_pct`, `disk_io_mbps`, `net_mbps`。
1. **`SfCaseView.vue`**：单个 60 分钟遥测窗口。自动检测是否有 GPU 数据；提取 `warnGt`/`gt`/`pred` 连续区间作为背景区段带；计算首次故障判定分钟、检测时延与逐分钟一致率。渲染 4 张遥测图（利用率%、温度℃、磁盘吞吐 MB/s、网络吞吐 Mbps）+ 故障状态阶梯图（GT 宽 4px + Pred 宽 2px）+ 故障概率 & 10 分钟预警概率图。
2. **`SfEvalViz.vue`**：5 面板仪表盘（`showCases` 控制的典型样本窗口切换、故障起点对齐曲线 `[-20..+20]`、阈值扫描 P/R/F1 + FPR 双图并标出最佳 F1 阈值、检测时延 CDF、训练曲线与 `bestEpoch`）。
3. **`SfInferPanel.vue`**（嵌入 `InferenceWidget`）：
   - 拉取 `GET /real-api/server-fault/standard`（自动将算法匹配数据集排首位）与 `GET /real-api/server-fault/samples`。
   - 支持上传 60 分钟 × 8 列 CSV（≤2MB，附带机器磁盘上限 MB/s 与网络带宽 Mbps 输入，默认 500 / 1000）或按故障类型点选训练集示例。
   - 结果展示 3 张 KPI 卡（窗口判定状态、未来 10 分钟风险 / 最大故障概率、首次判定故障分钟）、自然语言诊断结论与窄版 `<SfCaseView narrow />`。
4. **`SfSeriesPreview.vue`**（嵌入 `DatasetDetailView`）：最多 24/36 条样本胶囊（默认选中首个非正常样本），请求 `GET /real-api/datasets/{id}/series/{part}/{file}` 渲染 `<SfCaseView />`。

---

## 6. 后端 FastAPI 架构与完整 REST API 契约

### 6.1 应用初始化、中间件与路由注册优先级（`backend/server.py`）

- **App**：`FastAPI(title="AlgoHub Real Backend", version="0.1.0", lifespan=_lifespan)`。
- **Lifespan 启动钩子（`_lifespan`）**：仅在服务启动时触发（导入模块时不启动），分别调用 `ensure_matrix_evals_sf()` 与 `ensure_matrix_evals_pf()` 在后台守护线程中补齐缺失的 `(算法 × 基准)` 矩阵评测。
- **中间件顺序**：
  1. `GZipMiddleware(minimum_size=1000)`
  2. `CORSMiddleware(allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])`
- **路由注册顺序（硬约束）**：
  1. `router_sf`（`server_fault_api.py`）与 `router_pf`（`power_forecast_api.py`）**必须**注册在通用路由 `/real-api/algorithms/Admin/{algo_name}/infer` 之前，否则会被通用去雾/自定义推理路由劫持。
  2. `server.py` 核心路由（health、bootstrap、内置数据集、`Admin/random/infer`、`Admin/cat-dog-classifier/infer`、`Admin/{algo_name}/infer`）。
  3. `evals_router`（`evals/api.py`）与 `standards_router`（`standards/api.py`）。
  4. 模板下载、自助数据集/算法/基准 CRUD 与 Studio 路由。

### 6.2 完整 HTTP 端点清单

#### A. 系统、引导与评测标准目录
| Method | Path | 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `GET` | `/real-api/health` | 无 | `200`: `{"ok": true, "hardware": str, "warmContainers": [...]}` |
| `GET` | `/real-api/bootstrap` | 无 | `200`: `{algorithm, algorithms, dataset, datasets, benchmark, benchmarks, evals, realAlgoIds, realDatasetIds, realBenchmarkIds, warmContainers}`（自定义资产排在内置资产前，`Admin/random` 置末；`evals` 中剥离 `vizPowerForecast`/`vizServerFault` 减小体积）。`503`: 缺失 `real_state.json` 或 `cat-dog-dataset/meta.json` |
| `GET` | `/real-api/standards` | 无 | `200`: `{"standards": EvalStandard[], "platformMetrics": StandardMetric[]}` |
| `GET` | `/real-api/standards/{task}` | Path `task` | `200`: 单个 `EvalStandard`（合并 `platformMetrics`）；`404`: 不存在 |

#### B. 内置数据集与时序标准数据集路由
| Method | Path | 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `GET` | `/real-api/datasets/Admin/{cat-dog-dataset\|dehaze-dataset\|sroie-ocr-dataset}/part/{part}` | `part: train\|test`, `limit=200` (1..500) | `200`: `{part, columns, total, rows: [{file_name, label, url, row?}]}`；`404`/`503` |
| `GET` | `/real-api/datasets/Admin/{ds}/files/{part}/{filename}` | `part`, `filename` | `200`: `FileResponse`（去雾/OCR 含 `Cache-Control: no-store`）；`400` 路径穿越；`404` |
| `GET` | `/real-api/datasets/Admin/dehaze-dataset/clear/{part}/{filename}` | `part`, `filename` | `200`: `clear/` 清晰真值图 `FileResponse`；`400`/`404` |
| `GET` | `/real-api/datasets/Admin/{ds}/download/{part}` | `part` | `200`: `application/zip`（惰性打包 `ZIP_STORED`，`.zip.tmp` 原子替换）；`404` |
| `GET` | `/real-api/datasets/{pf_or_sf_ds_id}/part/{part}` | `limit=200` (1..500) | `200`: 按场站/类型均衡采样的样本列表（由 `std_api_common` 自动为发现的数据集注册） |
| `GET` | `/real-api/datasets/{pf_or_sf_ds_id}/files/{part}/{filename}` | `part`, `filename` | `200`: 原始时序 CSV `FileResponse` |
| `GET` | `/real-api/datasets/{pf_or_sf_ds_id}/download/{part}` | `part` | `200`: ZIP `FileResponse` |
| `GET` | `/real-api/datasets/{pf_or_sf_ds_id}/series/{part}/{filename}` | `part`, `filename` | `200`: 结构化样本预览 JSON（含 `channels` 与 `gt`，供 `PfCaseView`/`SfCaseView` 渲染） |

#### C. 在线推理与垂直领域辅助端点
| Method | Path | Multipart / Query 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `POST` | `/real-api/algorithms/Admin/random/infer` | Form `task="image-classification"`, `labels?` | `200`: 适配任务格式的随机 `InferenceResult` |
| `POST` | `/real-api/algorithms/Admin/cat-dog-classifier/infer` | Form `version` (`v1.0.0\|v2.0.0\|v3.0.0`), `file?`, `sample_path?` | `200`: 分类概率与延迟；`400`/`404`/`500` |
| `POST` | `/real-api/algorithms/Admin/{algo_name}/infer` | Form `version="v1.0.0"`, `file?`, `sample_path?` | 若在 `DEHAZE_ALGOS`：返回去雾 `outputImage`（限制最长边 1024px）；否则委托自定义算法推理 `Admin/{algo_name}` |
| `POST` | `/real-api/algorithms/Admin/{power-dlinear\|power-lgbm-hybrid\|power-lgbm-direct\|power-lgbm-autoreg}/infer` | Form `version="v1.0.0"`, `file?`, `sample_path?`（限 `train`）, `kind?`, `capacity_mw?` | `200`: `{device, latencyMs, queuedMs: 0, raw: {..., forecast, gt, case, mean_mw, peak_mw, min_mw}}`；`400`/`404` |
| `POST` | `/real-api/algorithms/Admin/server-fault-tcn/infer` | Form `version="v1.0.0"`, `file?`, `sample_path?`（限 `train`）, `disk_max_mbps?`, `net_max_mbps?` | `200`: `{device, latencyMs, queuedMs: 0, raw: {..., status, diagnosis, first_fault_minute, max_fault_prob, risk_next_10min, channels, fault_prob, state, warn_prob, gt, warnGt}}` |
| `POST` | `/real-api/algorithms/{org}/{name}/infer` | Form `version="v1.0.0"`, `file?`, `sample_path?` | `200`: 标准化后的自定义 `predictor.py` 推理结果；`400`/`404`/`500` |
| `GET` | `/real-api/power-forecast/standard` & `/samples` | `samples`: `dataset`, `limit=5000` | 返回功率预测标准元信息、已发现数据集/算法列表及训练集样本清单 |
| `GET` | `/real-api/server-fault/standard` & `/samples` | `samples`: `dataset`, `label?`, `limit=60` | 返回服务器故障检测标准元信息、状态定义、默认规格及训练集样本清单 |

#### D. 评测任务调度与查询（`backend/evals/api.py`）
| Method | Path | 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `POST` | `/real-api/evals` | JSON `{algorithmId, algoVersion, benchmarkId, submittedBy="admin"}` | `200`: 已入队（`status="queued"`）的评测记录；`400`（跨通道不匹配或参数错误）/ `404` / `503` |
| `GET` | `/real-api/evals` | 无 | `200`: 按 `custom → cat-dog → dehaze → pf → sf` 合并的评测记录列表 |
| `GET` | `/real-api/evals/{eval_id}` | Path `eval_id` | `200`: 单条完整评测记录（含大体积 `vizPowerForecast`/`vizServerFault`）；`404` |

#### E. 模板下载与自助资产 CRUD（`backend/custom_registry.py`）
| Method | Path | 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `GET` | `/real-api/templates/dataset/{task}` | Query `part="train"\|"test"` | `200`: `application/zip` (`template-{task}-{part}.zip`) |
| `GET` | `/real-api/templates/algorithm/{task}` | Path `task` | `200`: `application/zip` (`template-algo-{task}.zip`，含统一 `algo.yaml` 与 `predictor.py`) |
| `GET` | `/real-api/templates/evaluator` | 无 | `200`: `text/x-python` (`evaluator_template.py`，符合 S6 契约) |
| `POST` | `/real-api/datasets/validate` | Form `task`, `part`, `classes_json`, `dataset_id?`; File `zip_file` | `200`: `{ok, checks, header, previewRows, rows, files, classCounts, sizeBytes, contentHash}` |
| `POST` | `/real-api/datasets` | Form `org, name, task, summary, classes_json, note, created_by`; File `zip_file` | `200`: 新建数据集卡片（发布 `train@v1.0`，`test: null`）；`400` |
| `POST` | `/real-api/datasets/{org}/{name}/{part}` | Form `note, created_by`; File `zip_file` | `200`: 递增版本（`v{N}.0`）后的自定义数据集卡片；`400` |
| `GET` | `/real-api/datasets/{org}/{name}/{part\|files\|download}/{part}` | 同内置接口 | `200` / `400` / `404`（自定义数据集浏览、图片与最新 ZIP 下载） |
| `DELETE` | `/real-api/datasets/{org}/{name}` | Path `org, name` | `200`: `{"ok": true}`（级联清除 `custom_state.json` 中关联基准与评测，不删磁盘目录） |
| `POST` | `/real-api/algorithms/validate` | Form `task`; File `package_file` (`.py`/`.zip`) | `200`: 解压加载 + 128×128 合成图冒烟测试结果 `{ok, checks, smokeLatencyMs?, smokeOutput?, files?, weightsSize?, weightsHash?}` |
| `POST` | `/real-api/algorithms` | Form `metadata_json`, `created_by`, `role`; File `package_file` | `200`: 自定义算法卡片（`role=="admin"` 直接 `ready`，否则 `pending_review`）；`400` |
| `POST` | `/real-api/algorithms/{org}/{name}/approve` | Form `version` | `200`: 审批通过置 `ready` 后的版本记录；`404` |
| `DELETE` | `/real-api/algorithms/{org}/{name}` | Path `org, name` | `200`: `{"ok": true}`（从 `custom_state.json` 移除算法与关联评测） |
| `POST` | `/real-api/benchmarks` | Form `metadata_json`; File `evaluator_script?` | `200`: 经 S3 配置校验与 S6 脚本冒烟校验后创建的基准卡片；`400` |
| `PATCH` | `/real-api/benchmarks/{bench_id}` | JSON `patch` | `200`: 更新后的基准卡片；若已有成功评测且修改了冻结字段返回 `400` |

#### F. 低代码 Studio 后端引擎（`backend/studio_engine.py`）
| Method | Path | JSON 入参 | 响应与状态码 |
| :--- | :--- | :--- | :--- |
| `POST` | `/real-api/studio/run-sample` | `{nodes, edges, sampleIndex?, sampleCount=12}` | `200`: `{"nodes": { [nodeId]: {nodeId, type, status, latencyMs, summary, inputs, outputs, previewImage?, inputPreview?, gtImage?, gtLabel?, classification?, branches?} }}`；环路/缺上游报 `400` |
| `POST` | `/real-api/studio/run-eval` | 同上 | `200`: 在测试集上均匀步长采样 `min(sampleCount, total, 50)` 张图，返回 `{datasetId, samplesEvaluated, durationSec, branches: [{branch, samples, metrics, latencyMs}]}`；`400` |
| `POST` | `/real-api/studio/preview-code` | `{nodes, edges, meta, createdBy?, role?}` | `200`: `{code: str, baseAlgorithmId: str}`（按拓扑收集所有 `preprocess`/`postprocess` 配置与首个 `algorithm` 节点生成完整 `predictor.py`） |
| `POST` | `/real-api/studio/publish` | 同上 | `200`: 将生成的 `predictor.py` 经 `save_custom_algorithm` 跑通冒烟测试并落盘，返回新算法卡片；`400` |

### 6.3 安全约束与当前原型边界说明

- **已实施的安全校验**：
  - 所有文件下载路由与 `safe_slug`/`safe_name` 拦截 `/`, `\`, `..` 路径穿越；ZIP 解压（`_extract_zip_normalized`）剥离单层包裹目录与 `__MACOSX/` 并丢弃含 `..` 的路径段。
  - 时序在线推理通过 `resolve_train_sample` 强制限制仅允许引用 `train` 分片样本，防止测试集泄漏。
  - 内置权重加载统一使用 `torch.load(..., weights_only=True)`；去雾在线推理限制输入最长边 `1024px` 防 OOM。
- **当前原型未隔离边界（重构若面向生产需评估是否保留或加固）**：
  - 上传的自定义 `predictor.py` 与 `evaluator.py` 通过 `importlib` 在 FastAPI 主进程内直接执行，无容器/子进程沙箱及超时限制。
  - 后端接口无真实 Token/JWT 鉴权，直接信任客户端传入的 `role`、`created_by`、`submittedBy`。

---

## 7. 评测标准体系、数学公式与五通道执行引擎

### 7.1 六套已注册评测标准（`backend/standards/`）与五套规划标准

| 任务类型 | 版本 | 自助上传 | 接口风格与入口 | 数据集必需列 | 核心指标（`*` 为可作主指标） | 参数 / 面板 |
| :--- | :---: | :---: | :--- | :--- | :--- | :--- |
| `image-classification` | `1.0.0` | 是 | `per_sample`: `predict(image_bytes, params) -> {classification}` | `file_name, label` | `top_k_acc*` (别名 `top1`), `f1`, `precision`, `recall` | 样本视图：`image-label`（错误样本） |
| `image-dehazing` | `1.0.0` | 是 | `per_sample`: `-> {image}` | `file_name, clear_file` | `psnr*` (dB), `ssim` | 样本视图：`image-label`（最差 PSNR） |
| `object-detection` | `1.0.0` | 是 | `per_sample`: `-> {detections}` (`[x,y,w,h]` 归一化) | `file_name, label, x_min, y_min, x_max, y_max` | `map*`, `map50*`, `precision`, `recall` | 参数：`iou=0.5` |
| `ocr` | `1.0.0` | 是 | `per_sample`: `-> {text}` | `file_name, text` | `char_acc*`, `exact_acc`, `cer` | 样本视图：`image-label`（错误样本） |
| `server-fault` | `1.0.0` | 否 | `batch`: `predict_batch(raw:[N,60,8], specs) -> {fault_prob, state?, warn_prob?}` | `file_name, label, server, role, onset_min, state_seq, warn_seq` | `fault_f1*`, `fault_auc`, `state_macro_f1` (需 `state`), `event_recall`, `false_alarm_rate`, `detect_delay_min`, `warn_auc` (需 `warn_prob`) | 参数：`min_fault_run=3` (1..10)；6 面板（`cases` 标 `exposes_test_data=True`） |
| `power-forecast` | `2.0.0` | 否 | `batch`: `predict_batch(raw:[N,24,9], specs) -> [N,24]` (MW) | `file_name, value, station, kind, weather, peak_mw, t0, target_24h` | `accuracy_rate*`, `nrmse`, `nmae`, `r2`, `peak_err_mw`, `qualified_rate`, `skill`, `night_mw` | 参数：`qualified_accuracy=85.0`；6 面板（`cases` 标 `exposes_test_data=True`） |

- **平台性能指标（`PLATFORM_METRICS`，不可作主指标）**：`latency_ms`（ms，越低越好，1 位小数）、`peak_mem_gb`（GB，越低越好，2 位小数，CUDA `torch.cuda.max_memory_allocated()` 实测，CPU 运行时不记录）。
- **5 套规划标准（前端 `PLANNED_STANDARDS`，`v0.1.0`）**：`semantic-segmentation`（`miou*`, `pixel_acc`）、`instance-segmentation`（`mask_map*`, `mask_map50`）、`keypoint-detection`（`oks_ap*`, `pck`）、`signal-processing`（`accuracy*`, `macro_f1`）、`optimization`（`gap*`, `feasible_rate`, `solve_time_s`）。

### 7.2 全部评测指标精确数学公式

1. **图像分类**：
   - `top1` = $\frac{1}{N}\sum_{i=1}^N \mathbf{1}[\hat{y}_i = y_i] \times 100$；`precision`、`recall`、`f1` 为所有类别宏平均（分母为 0 时记 `0.0`），均保留 2 位小数；`perClass` 为各类别召回率百分比。
2. **图像去雾（浮点范围 $[0, 1]$，RGB 三通道）**：
   - $\text{MSE} = \frac{1}{3HW}\sum(X-Y)^2$，$\text{PSNR} = 50.0$（当 $\text{MSE} \le 10^{-12}$）否则 $10\log_{10}(1/\text{MSE})$（保留 2 位小数）。
   - **SSIM**：每通道做 $11\times 11$（半径 $r=5$，reflect 填充）均匀盒式滤波，$C_1 = 10^{-4}, C_2 = 9\times 10^{-4}$，$\text{SSIM} = \frac{1}{3}\sum_{c=0}^2 \text{mean}\!\left(\frac{(2\mu_x\mu_y+C_1)(2\sigma_{xy}+C_2)}{\max((\mu_x^2+\mu_y^2+C_1)(\sigma_x^2+\sigma_y^2+C_2), 10^{-12})}\right)$（保留 4 位小数）。
   - `perClass` 按散射系数 $\beta$ 分三档统计均值 PSNR：`轻雾 (β<1.3)`、`中雾 (1.3≤β<1.75)`、`浓雾 (β≥1.75)`；`errorSamples` 取 PSNR 最低的 8 张。
3. **目标检测（`standards/detection_metrics.py`）**：
   - 按类别收集全部预测框并按 `score` 降序排列，1-to-1 贪心匹配同图未占用 GT 框（$\text{IoU} \ge \text{thr}$）。
   - **全点插值 AP**（PASCAL VOC 2010+ / COCO）：$p_k \leftarrow \max(p_k, p_{k+1})$ 从右向左单调包络后积分 $\sum (r_{k+1}-r_k)p_{k+1}$。
   - `map50` = $\text{mAP}(0.50)\times 100$（仅对测试集中 GT 数 $\ge 1$ 的类别取平均）；`map` = $\frac{1}{10}\sum_{t \in \{0.50,0.55,\dots,0.95\}} \text{mAP}(t)\times 100$；`precision`/`recall` 为 IoU 0.5 下全局 TP 占比（无 GT 类别的预测计入全局 FP）。
4. **OCR**：
   - 编辑距离 $d_i = \text{Levenshtein}(\hat{g}_i, g_i)$，有效长度 $L_i = \max(1, |g_i|)$。
   - $\text{CER} = \frac{\sum d_i}{\max(1, \sum L_i)}$；`cer` = $\text{CER}\times 100$；`char_acc` = $\max(0, 1 - \text{CER})\times 100$；`exact_acc` = 精确一致样本占比 $\times 100$。
5. **服务器故障检测（`server_fault_std.py`，$T=60$ 分钟）**：
   - `_prf` 约定：$TP+FP=0$ 时 $P=1.0$；$TP+FN=0$ 时 $R=0.0$。
   - **并列感知 ROC AUC**（Mann-Whitney U）：相同分数赋予平均中位秩，单类返回 `None`。
   - `fault_f1` = 逐分钟 `P >= 0.5` 与 `Y > 0` 的 F1（%）；`fault_auc` = 逐分钟 AUC（%）；`state_macro_f1` = 测试集出现过的各状态 F1 宏平均（%）。
   - `event_recall` & `detect_delay_min`：仅统计**窗口内首次起病**（$\exists t: Y_{i,t}>0$ 且 $Y_{i,0}=0$）的事件，在 $[t_{\text{start}}, t_{\text{end}}]$ 内存在 $P_{i,t}\ge 0.5$ 即算检出，时延为首次命中减 $t_{\text{start}}$ 的均值。
   - `false_alarm_rate`：正常窗口中存在连续 $\ge 3$ 分钟（`MIN_FAULT_RUN=3`）相同非零状态判定的窗口占比（%）。
   - `warn_auc`：仅在正常分钟（$Y=0$）上评估 `warn_prob` 对未来 10 分钟预警标签 `WG` 的 AUC（%）。
   - **强制因果性检验（`check_causal`）**：抽取至多 32 个窗口，在切点 $t \in \{15, 30, 45\}$ 将未来片段替换为循环移位样本，重跑 `predict_batch`，要求切点及之前输出差值不超过 `0.0`（`state`）或 `1e-3`（概率），违规即判评测失败。
   - **参照基线**：`all_normal`（全 0）与 `threshold_rule`（CPU≥90%、CPU温≥80℃、内存≥90%、GPU温≥85℃、显存≥90%、磁盘/网络≥90% 容量任一触发）。
6. **新能源功率预测（`power_forecast_std.py`，$H=24$ 小时）**：
   - **考核掩码 $M$**：风电全天 24 小时；光伏仅 `6:00–19:00`（`hour in range(6, 20)`）。
   - 归一化误差 $d_{i,h} = (\hat{Y}_{i,h} - Y_{i,h}) / C_i$：$\text{NRMSE} = \sqrt{\text{mean}_M(d^2)}$，$\text{NMAE} = \text{mean}_M(|d|)$。
   - `accuracy_rate` = $\max(0, (1 - \text{NRMSE})\times 100)$；`nrmse` = $\text{NRMSE}\times 100$；`nmae` = $\text{NMAE}\times 100$；`r2` = 按场站分别算 $R_s^2$ 后取平均再截断至 $\ge 0$（%）；`peak_err_mw` = 全天 24h 日峰值绝对误差均值；`qualified_rate` = 单日准确率 $\ge 85.0\%$ 的窗口占比；`skill` = $(1 - \text{NRMSE}/\text{NRMSE}_{\text{nominal}})\times 100$；`night_mw` = 光伏非考核时段预测绝对值均值。
   - **参照基线**：`nominal_power`（风电切入 3 / 额定 12 / 切出 25 m/s 三次方曲线；光伏 `clip(I/1000 * 0.9, 0, 1) * C`）与 `persistence`（次日等于前一天同小时实测功率）。

### 7.3 五通道分发、S2 结果校验与 S3 冻结机制

- **五通道分发优先级（`backend/evals/dispatch.py`）**：
  1. `SF`（`ev-sf-*` → `server_fault_evals.json`，单边命中报 400）
  2. `PF`（`ev-pf-*` → `power_forecast_evals.json`，要求 `algoVersion == "v1.0.0"`，单边命中报 400）
  3. `Dehaze`（`ev-dehaze-*` → `dehaze_state.json`，`algorithmId in DEHAZE_ALGOS and benchmarkId == "dehaze-bench"`）
  4. `Cat-Dog / Random`（`ev-real-*` → `real_state.json`，`cat-dog-classifier`/`random` × `cat-dog-cls-bench`）
  5. `Unified` 兜底（`ev-custom-*` → `custom_state.json`，支持全部内置与自定义图像算法/基准/自定义 `evaluator.py`；超 400 张图且非猫狗分类时均匀步长抽样上限 300 张）。
- **S2 输出校验（`standards/validation.py`）**：全部 5 条通道写入成功前必须经过 `validate_metrics()`——缺失必需指标或出现 NaN/Inf/非数值/bool 直接置任务为 `failed` 且不覆盖旧 `isLatestValid`；未声明的额外键自动丢弃并在 `[done]` 前追加 `[warn]` 日志。
- **S3 基准冻结（`standards/config.py`）**：创建基准时强制校验指标唯一性、恰好 1 个 `primary` 且在标准 `primary_ok` 内、平台指标不可作主指标、面板与参数范围合法；一旦存在成功评测，修改 `datasetVersion`/`metrics`/`params`/`evaluator`/`evaluatorVersion` 返回 HTTP 400。
- **`isLatestValid` 规则**：同一 `algorithmId × algoVersion × benchmarkId` 组合仅最新一次 `succeeded` 记录为 `True`；失败或运行中不覆盖旧记录。

---

## 8. 内置数据集、机器学习模型与初始化种子数据

### 8.1 六个内置真实数据集（`backend/data/` & `prepare_*.py`）

| 数据集 ID | 任务 | 样本规模（训练 / 测试） | 来源与防泄漏协议 | 关联基准 |
| :--- | :--- | :--- | :--- | :--- |
| `Admin/cat-dog-dataset` | `image-classification` | 19,972 / 4,993 | Microsoft Dogs vs. Cats，Pillow 校验 + SHA-256 去重 + 80/20 划分 | `cat-dog-cls-bench` |
| `Admin/dehaze-dataset` | `image-dehazing` | 716 / 179 | 室外实景 384×256 + 大气散射模型 $I=Je^{-\beta d}+A(1-e^{-\beta d})$，$\beta\in[0.95,2.15]$ | `dehaze-bench` |
| `Admin/sroie-ocr-dataset` | `ocr` | 26,791 / 6,409 | ICDAR-2019 SROIE（626 张收据按收据级 80/20 划分，防同单泄漏），2px 裁剪 | *(无内置)* |
| `Admin/wind-solar-power-dataset` | `power-forecast` | 1,200 / 300 | 纯仿真：6 场站（3 风 3 光，100MW），独立 NWP 误差（日偏置+±3h 相移+AR(1)），**48h 隔离间隙** | `power-forecast-bench` |
| `Admin/china-meteo-power-dataset` | `power-forecast` | 1,440 / 300 | 半实测：2024 Open-Meteo ERA5 真实气象（CC BY 4.0）+ 物理发电曲线（空气密度/NOCT），6 基地（100–200MW），**72h 隔离间隙** | `china-meteo-power-bench` |
| `Admin/server-telemetry-sim` | `server-fault` | 1,200 / 300 | 8 训练机型 + **2 测试集独有机型**（`edge-vps-01`/`hpc-node-01`），含正常毛刺、6–12m 前兆、1.2% 丢包、10% 窗口后故障 | `server-fault-sim-bench` |

### 8.2 内置真实算法与权重资产（11 个后端算法 + 6 个前端入库算法）

#### 后端 11 个真实可执行算法（`backend/models/`）
1. **`Admin/cat-dog-classifier`**（PyTorch，自研）：`v1.0.0` ResNet-18（224px，1.5GB）、`v2.0.0` ResNet-50（224px，3.2GB）、`v3.0.0` ConvNeXt-Tiny（256px，4.0GB），均在猫狗训练集 2 epoch AdamW 微调。
2. **`Admin/dehaze-dcp`**（NumPy，自研，CPU）：暗通道先验（`patch=15, omega=0.92, t0=0.12` + 积分图引导滤波 `r=24, eps=1e-3`）。
3. **`Admin/dehaze-aodnet`**（PyTorch，0.5GB）：5 层多尺度拼接 CNN，12 epoch，MSE+0.2·L1。
4. **`Admin/dehaze-ffanet`**（PyTorch，2.5GB）：3 组 × 3 块特征融合注意力网络（CA+PA），14 epoch，L1+0.08·(1-SSIM)。
5. **`Admin/dehaze-deanet`**（PyTorch，3.0GB）：3 级 U-Net（32→64→128）+ 高频细节增强块（`DEBlock`），16 epoch，L1+0.15·(1-SSIM)。
6. **`Admin/random`**（NumPy，CPU）：全任务随机下界基线。
7. **`Admin/power-dlinear`**（PyTorch，自研）：14 维时序特征，`MovingAvg(k=5)` 趋势/季节线性分解 + 3 层 1D Conv + 全局池化头，跨全量功率数据集联合训练 80 epoch（最后 20 天验证 + 2 天 purge 防重叠）。
8. **`Admin/power-lgbm-autoreg`**（LightGBM，自研，CPU）：风/光双模型，19 特征，教师强制训练 + 24 步自回归滚动推理（滞后 `1,2,3,6,12,24`）。
9. **`Admin/power-lgbm-direct`**（LightGBM，自研，CPU）：风/光双模型，29 特征直接多步回归 + 光伏夜间归零掩码。
10. **`Admin/power-lgbm-hybrid`**（LightGBM，自研，CPU）：风/光双模型，38 物理融合特征（空气密度、组件温度代理、场站历史偏差），Huber 损失学习相对名义功率曲线的残差 $\Delta p$ + 夜间掩码。
11. **`Admin/server-fault-tcn`**（PyTorch，自研）：严格因果 24 维特征（相对值、一阶差分、15 分钟因果滑动均值偏差、吞吐通道对数偏离），4 级膨胀因果卷积（`d=1,2,4,8`，逐分钟 LayerNorm 严格保因果）+ 单向 GRU + 6 类状态头 & 10 分钟预警头，60 epoch。

#### 前端初始种子数据（`src/mock/`）
- **组织/厂商（2 个）**：`Admin`（平台内部命名空间）、`FengyunShenlan`（浙江锋云深蓝科技有限公司，含完整入库申报信息）。
- **演示用户（4 个）**：`admin`（管理员）、`regional`（华中区域账号）、`demo`（演示账号）、`zhang.ll`（锋云深蓝厂商账号）。
- **6 项锋云深蓝巡检算法**（均为 `v0.1`、`pending_review`、带完整《算法标准 1.0》申报信息与 6 份 `.docx` 材料清单）：`LEDmeter`、`lightningmetermechnicalcount`、`terminalblock`、`LEDlight`、`openandcloseknob`、`outsideliquid`。
- **初始评测器（7 个）**：`pytorch-cls-evaluator`、`dehaze-psnr-ssim-evaluator`、`builtin-coco-detection`、`builtin-semantic-seg`、`custom-meter-ocr`（`uninitialized`）、`power-forecast-std-evaluator`、`server-fault-std-evaluator`。
- **初始标签库（9 个）**：`真实部署`、`基线算法`、`高精度`、`实时推理`、`边缘端`、`新能源场站`、`可见光巡检`、`表计读数`、`状态识别`。

---

## 9. 自动化测试体系与 1:1 复刻验收清单

### 9.1 后端 `pytest` 测试套件（`backend/tests/`）

运行命令：`cd backend; uv run pytest`

| 测试文件 | 覆盖范围与核心不变量 |
| :--- | :--- |
| `conftest.py` | 注入 `backend/` 至 `sys.path`，在首次导入 `server` 前将 `ensure_matrix_evals_pf`/`sf` 置为空操作，阻断测试期启动全量矩阵评测 |
| `test_standards.py` | 校验 6 套标准注册完整性、别名解析、单源一致性，并在最小 2 图合成数据集上端到端验证 4 类图像任务指标计算与 `/real-api/standards*` 路由 |
| `test_detection_metrics.py` | 校验 `iou_xywh`、全点插值 `average_precision`、置信度排序、1-to-1 匹配、0-GT 类别处理及 COCO `mAP@[.5:.95]` 已知真值 |
| `test_server_fault_metrics.py` | 校验并列感知 `_auc`（含与 $O(n_+ n_-)$ 暴力定义随机对齐）、`MIN_FAULT_RUN=3` 滤波、起病于第 0 分钟排除规则及规则基线因果性 |
| `test_eval_validation.py` | 校验 S2 `validate_metrics`（NaN/Inf/bool/缺失必需项报错、多余键丢弃并写 `[warn]`、可选输出允许 `None`）及 Runner 失败不覆盖旧 `isLatestValid` |
| `test_eval_api.py` | 通过内存 `eval_env` 与 `FakeThread` 隔离校验 `POST/GET /real-api/evals*` 5 通道分发优先级、状态码、合并顺序、模板接口、Studio 批评与 Lifespan 隔离 |
| `test_eval_runners.py` | 纯内存 `isolated_env` 同步测试 `_run_eval_bg`/`_run_dehaze_eval_bg`/`_run_unified_eval_bg` 的状态流转、进度回调、`isLatestValid` 作用域与 `EVAL_LOCK` 串行排队语义 |
| `test_s3_s5_s6.py` | 校验 S3 基准配置与冻结保护、S5 通用面板构造器、S6 自定义 `evaluator.py` 冒烟校验与 4 类图像算法模板 ZIP 的统一 `algo.yaml` + `standard` 结构 |

### 9.2 1:1 复刻端到端验收清单

1. **构建与静态检查**：
   - `npm run typecheck`（`vue-tsc -b`）零错误；`npm run build` 成功拆出 `vendor-vue`/`vendor-ui`/`vendor-marked`。
   - `cd backend; uv run pytest` 全部测试通过。
2. **双主题与多角色隔离**：
   - 刷新无亮暗闪烁；4 类角色 + 14 区域实时切换触发视图重载。
   - 厂商账号仅见自有算法与 `Admin` 算法、看不到测试集与评测敏感面板/错误样本、排行榜仅见自己行与真实全局名次。
   - 区域侧账号对未下发算法推理锁定并可提交试用申请；管理员审批通过后自动下发解锁。
3. **在线推理与评测闭环**：
   - 图像分类、图像去雾、功率预测、服务器故障检测、随机基线及自助上传 `predictor.py` 均可在详情页完成真实推理与对应可视化渲染。
   - 评测中心 700ms 轮询、评测详情 1200ms 轮询、瀑布流 Top-5 榜单、4 算法柱状对比、帕累托散点图、通用 `PanelRenderer` 与专用 `PfEvalViz`/`SfEvalViz` 全部正常工作。
   - 已有成绩的评测基准触发 S3/S4 冻结保护，仅允许编辑名称、说明与可视化面板勾选。
4. **低代码 Studio 闭环**：
   - 3 套预设一键加载、节点拖拽/5px 吸附/点击连线/撤销重做/快捷键完整可用；单图试跑、批量对比评测、生成 `predictor.py` 预览与一键发布为新算法全链路跑通。
5. **离线降级与数据重置**：
   - 关闭后端 `8000` 端口时，前端在 1.5s 内无感回退 `realBootstrapSnapshot.json` 与 `LOCAL_STANDARDS`，全站页面可完整浏览与演示；管理后台「重置演示数据」可恢复初始态。
