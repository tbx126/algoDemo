# AlgoHub · 算法评测平台（前端原型）

平台支持算法与数据集管理、在线推理、Studio 编排及评测展示。评测中心全部在浏览器内模拟。算法上传、在线推理和 Studio 等独立功能仍可使用 FastAPI 后端。

## 评测中心演示

已有前端依赖时执行 `npm run dev`，打开 [评测中心](http://127.0.0.1:5173/#/evals)。无需启动 Python 服务或准备模型、测试集。

- 5 个示例基准和 21 条初始任务由 `src/mock/benchmarks.ts`、`src/mock/evals.ts` 提供。进度、耗时、分数和图表均为模拟数据。
- 创建基准、发起任务、取消、重跑和排名更新只修改浏览器内的数据。刷新会中断未完成的模拟任务。旧服务端成绩不会导入。
- 执行 `node tests/evaluation-demo.mjs` 验证断网时的完整数据流程。

## 后端算法目录

内置算法以组织、算法名和版本号定位。以功率直接预测为例，修改特征或训练逻辑只涉及当前版本的目录。

```text
backend/
  algorithms/
    Admin/power-lgbm-direct/
      algorithm.json                    # 算法标识、任务、默认版本
      versions/v1.0.0/
        manifest.json                   # 入口、权重文件名、版本说明
        predictor.py                    # 预测与训练入口
        training.py                     # 此版本私有的辅助函数
        weights/                        # 本地模型文件
        metadata/training.json          # 本地训练记录
    uploads/<组织>/<算法>/versions/<版本>/  # 上传包按 SHA-256 分目录
  server.py                             # 启动和路由注册
  api/                                  # HTTP 接口与请求参数
  services/                             # 资产管理、模板、工作室流程
  app/                                  # 注册、状态、设备选择和工作进程
  standards/                            # 时序数据规范与通用文件读写
  scripts/                              # 迁移与训练调度
  data/                                 # 共享数据集
```

猫狗分类和可训练的去雾模型将训练入口放在版本内的 `train.py`。DCP 和随机基线无需权重。三种 LightGBM 各自维护辅助文件。共用的时序数据格式由 `standards/power_forecast.py` 和 `standards/server_fault.py` 定义。禁止跨版本导入算法实现。

服务按需启动工作进程，每个版本使用独立的工作目录、模块缓存和模型实例。最多保留两个空闲进程。冒烟测试单独启动临时进程。平台和算法共用 `backend/.venv`，进程仍拥有当前系统用户的文件访问权限，只应运行可信代码。修改版本清单、代码或权重后应重启后端。

在项目根目录使用已有的 uv 环境执行以下命令。

```powershell
# 旧版升级时停服执行。校验后保留旧文件，已有目标不一致时停止
uv --offline --directory backend run --no-sync python scripts/migrate_assets.py

# 检查单版本训练入口，去掉 --check 会实际训练并写入权重
uv --offline --directory backend run --no-sync python scripts/train.py Admin/power-lgbm-direct v1.0.0 --check

# 按任务检查所有可训练版本。去掉 --check 会开始训练
uv --offline --directory backend run --no-sync python scripts/train.py --task image-classification --check
uv --offline --directory backend run --no-sync python scripts/train.py --task image-dehazing --check

# 回归测试
uv --offline --directory backend run --no-sync python -m pytest tests -q
```

原 train_and_eval.py 和 train_dehaze.py 已合并到 scripts/train.py。批量入口还支持 power-forecast 和 server-fault。六个数据准备脚本集中在 scripts/datasets/，仅在需要重新制作数据时运行。它们可能下载原始数据或覆盖已有分片。

数据集、权重、训练记录、上传包都不入 Git。迁移脚本从本机旧版 `backend/models/` 与 `backend/state/` 读取资产。新环境需单独部署这些本地资产，前端评测演示可独立运行。

## 锋云深蓝双盒交付

以下厂商数据来自《六项巡检算法入库材料》（浙江锋云深蓝科技有限公司，2026-11-18）：

- 厂商：锋云深蓝（vendor.id `FengyunShenlan`），厂商账号 张蕾蕾
- 算法 6 项（均为 v0.1、已登记管理员审核通过）：红色LED数显识别 `LEDmeter`、避雷器电流表与放电计数识别 `lightningmetermechnicalcount`、柱状压板状态识别 `terminalblock`、GIS汇控状态灯亮灭识别 `LEDlight`、旋钮档位状态识别 `openandcloseknob`、主变油位识别 `outsideliquid`
- [双盒对比报告、数据来源与复测步骤](docs/inspection-comparison.md)
- 账号：管理员 admin、演示账号 demo

源码与权重存放在项目外的本机私有库。算法详情页的双盒评测独立于演示评测中心。

## 运行

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # 类型检查 + 生产构建
```

> 如果 `npm install` 因网络中断漏装了原生依赖（报错 `Cannot find module '@rolldown/binding-win32-x64-msvc'`），重新执行一次 `npm install` 即可。项目 `.npmrc` 使用 npmmirror 镜像。

## 技术栈

Vue 3 + Vite + TypeScript · Tailwind CSS v4 · Reka UI（无样式交互组件）· lucide 图标 · marked（README 渲染）。依赖均为 MIT / ISC 许可。

## 目录

```
src/
  api/index.ts      # 服务层：资产同步与本地模拟评测
  mock/             # 组织/用户、数据集、算法、评测基准、评测记录
  types/            # 领域模型
  stores/session.ts # 当前身份（角色切换器）、主题、权限判断
  utils/synth.ts    # 程序化生成预览图（无外部图片）
  components/       # 布局、卡片、推理组件、排行榜图表等
  views/            # 页面
```

## 页面

| 路由 | 页面 |
| --- | --- |
| `/` | 首页 / 探索 |
| `/algorithms`、`/algorithms/:org/:name` | 算法列表、算法详情（卡片 / 文件与版本 / 评测记录 + 在线推理） |
| `/datasets`、`/datasets/:org/:name` | 数据集列表、详情（卡片 / 训练集 / 测试集 / 版本） |
| `/benchmarks`、`/benchmarks/:id` | 评测中心重定向、基准排行榜（对比、精度/速度散点、规则） |
| `/evals`、`/evals/new`、`/evals/:id` | 评测任务队列、发起评测、任务详情（指标、复现信息、日志、错误样例） |
| `/algorithms/new`、`/datasets/new`、`/benchmarks/new` | 创建向导 |
| `/orgs/:id` | 厂商 / 内部命名空间主页 |
| `/admin/{users,reviews,vendors}`、`/vendors/new` | 管理后台：账号管理、厂商提交审核、厂商入库 |
| `/login` | 静态登录页 |

## 数据集结构

每个数据集分为**训练集**和**测试集**，分开上传、各自有版本，内部结构一致：

```
train/ 或 test/
├── images/        # 具体数据（图片 / 信号文件等）
├── masks/         # 仅分割任务：掩码 PNG
└── labels.csv     # 真值，UTF-8（兼容 BOM），必有 file_name 列
```

| 任务 | labels.csv 必需列 | 行规则 |
| --- | --- | --- |
| 分类 / 信号 | file_name, label | 一个文件一行 |
| 检测 / OCR / 关键点 | file_name, label, x_min, y_min, x_max, y_max | 一个框一行；无目标的图写一行且 label 留空 |
| 分割 | file_name, mask_file | 一个文件一行 |
| 优化求解 | file_name, best_known | 一个算例一行 |

可选条件列（weather、light、occlusion、scene 等）填写后，评测可按条件拆分结果。上传时校验：必需列、label 是否在类别表内、框坐标、与另一部分表头一致、文件存在、训练 / 测试间按哈希去重。训练集所有账号可下载；测试集仅管理员可查看与下载，评测时算法只读取 `images/`。

## 厂商与算法申报（《智能运维平台算法中心算法标准 1.0》）

- **新建厂商** `/vendors/new`（仅管理员）：标准第四部分 1–7 项（企业主体、联系方式、对接人、资质 / 软著 / 专利 / 其他知识产权）+ `packageinfo.xml` 中的 `vendor.id / zh_CN / en_US`，可同时为对接人开通厂商账号。
- **新建算法** `/algorithms/new`：6 步向导，字段、必选 / 可选与最大长度（按 UTF-8 字节）取自第一部分表 A.1–A.7；第二部分声明支持的分析参数；第四部分 8–17 项交付材料与 18–34 项内容自查。提交前可预览自动生成的 `packageinfo.xml`、`managementinfo.json`、`technicalinfo.json`，提交后在算法详情“申报信息”页签查看。
- 标准未规定的部分由平台约定：算法分类的行业编码表为示例；资源占用单位为 MB / 核。
- 管理员与演示账号不属于任何组织；厂商账号必须归属某个厂商。

## 账号类型与权限

右上角头像菜单可切换演示身份，页面的可见范围与可用操作随之变化。

| | 管理员 | 演示账号 | 厂商账号 |
| --- | --- | --- | --- |
| 算法 | 全部可见 | 全部可见 | 仅自己的 |
| 提交算法 | ✓（直接构建） | ✗ | ✓（需管理员审核） |
| 训练 / 验证集 | 查看、下载 | 查看、下载 | 查看、下载 |
| 测试集 | 查看、下载、编辑 | 不可见 | 不可见，但可在其上发起评测 |
| 发起评测 | 任意算法 | ✗ | 仅自己的算法 |
| 排行榜 | 全部 | 全部 | 仅自己的成绩与名次 |
| 在线推理 | ✓ | ✓ | ✓（自己的算法） |
| 数据集 / 评测基准 / 账号 / 审核 | ✓ | ✗ | ✗ |

## 管理员编辑与数据保存

管理员可以修改所有数据：厂商信息（`/vendors/:id/edit`，修改厂商标识会同步更新其算法 ID、评测记录与厂商账号）、算法基本信息与算法卡片、数据集信息与类别表、评测基准（名称、说明、测试集版本、指标）、用户账号（姓名、邮箱、角色、所属厂商）。版本内容（镜像、权重、图片与 labels.csv）通过提交 / 上传新版本更新。

原型中的新建与修改保存在浏览器 localStorage，刷新后仍在；在“管理 → 用户与账号 → 重置演示数据”可恢复初始数据。

## 接入真实后端

只需替换 `src/api/index.ts` 中各函数的实现为 `fetch` 调用，页面代码无需修改。权限过滤目前在 mock 层模拟，真实环境应由后端完成。
