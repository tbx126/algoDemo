import type { Benchmark } from '@/types'

export const benchmarks: Benchmark[] = [
  {
    "id": "cat-dog-cls-bench",
    "name": "cat-dog-cls-bench",
    "displayName": "猫狗图像识别评测基准",
    "description": "猫狗图像分类示例，展示准确率和 Macro F1 等模拟指标。",
    "task": "image-classification",
    "datasetId": "Admin/cat-dog-dataset",
    "datasetVersion": "v1.0",
    "split": "test",
    "evaluator": "pytorch-cls-evaluator",
    "evaluatorVersion": "v1.2.0",
    "metrics": [
      {
        "key": "top1",
        "label": "准确率",
        "higherIsBetter": true,
        "unit": "%",
        "primary": true
      },
      {
        "key": "f1",
        "label": "Macro F1",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "precision",
        "label": "精确率",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "recall",
        "label": "召回率",
        "higherIsBetter": true,
        "unit": "%"
      }
    ],
    "createdAt": "2026-11-18T15:30:00+08:00",
    "org": "Admin"
  },
  {
    "id": "dehaze-bench",
    "name": "dehaze-bench",
    "displayName": "图像去雾标准评测基准（PSNR / SSIM）",
    "description": "图像去雾示例，展示峰值信噪比（PSNR）和结构相似度（SSIM）模拟指标。",
    "task": "image-dehazing",
    "datasetId": "Admin/dehaze-dataset",
    "datasetVersion": "v1.0",
    "split": "test",
    "evaluator": "dehaze-psnr-ssim-evaluator",
    "evaluatorVersion": "v1.0.0",
    "metrics": [
      {
        "key": "psnr",
        "label": "PSNR",
        "higherIsBetter": true,
        "unit": "dB",
        "primary": true
      },
      {
        "key": "ssim",
        "label": "SSIM",
        "higherIsBetter": true,
        "unit": ""
      }
    ],
    "createdAt": "2026-11-20T10:10:00+08:00",
    "org": "Admin"
  },
  {
    "id": "china-meteo-power-bench",
    "name": "china-meteo-power-bench",
    "displayName": "中国六大新能源基地功率预测评测基准（ERA5 + 仿真 NWP）",
    "description": "基于 Admin/china-meteo-power-dataset 测试集 v1.0（300 个日前预测窗口），模拟新能源功率预测指标：考核准确率按装机容量归一化，风电计全天、光伏只计 6:00–19:00。",
    "task": "power-forecast",
    "datasetId": "Admin/china-meteo-power-dataset",
    "datasetVersion": "v1.0",
    "split": "test",
    "evaluator": "power-forecast-std-evaluator",
    "evaluatorVersion": "v2.0.0",
    "metrics": [
      {
        "key": "accuracy_rate",
        "label": "考核准确率",
        "higherIsBetter": true,
        "unit": "%",
        "primary": true
      },
      {
        "key": "nrmse",
        "label": "归一化 RMSE",
        "higherIsBetter": false,
        "unit": "%"
      },
      {
        "key": "nmae",
        "label": "归一化 MAE",
        "higherIsBetter": false,
        "unit": "%"
      },
      {
        "key": "r2",
        "label": "决定系数 R²",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "peak_err_mw",
        "label": "日峰值误差",
        "higherIsBetter": false,
        "unit": "MW"
      },
      {
        "key": "qualified_rate",
        "label": "单日合格率",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "skill",
        "label": "相对 NWP 基线提升",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "night_mw",
        "label": "光伏夜间误报出力",
        "higherIsBetter": false,
        "unit": "MW"
      }
    ],
    "createdAt": "2026-11-25T18:45:00+08:00",
    "org": "Admin"
  },
  {
    "id": "power-forecast-bench",
    "name": "power-forecast-bench",
    "displayName": "新能源场站短期功率预测评测基准（仿真数据）",
    "description": "基于 Admin/wind-solar-power-dataset 测试集 v1.0（300 个日前预测窗口），模拟新能源功率预测指标：考核准确率按装机容量归一化，风电计全天、光伏只计 6:00–19:00。",
    "task": "power-forecast",
    "datasetId": "Admin/wind-solar-power-dataset",
    "datasetVersion": "v1.0",
    "split": "test",
    "evaluator": "power-forecast-std-evaluator",
    "evaluatorVersion": "v2.0.0",
    "metrics": [
      {
        "key": "accuracy_rate",
        "label": "考核准确率",
        "higherIsBetter": true,
        "unit": "%",
        "primary": true
      },
      {
        "key": "nrmse",
        "label": "归一化 RMSE",
        "higherIsBetter": false,
        "unit": "%"
      },
      {
        "key": "nmae",
        "label": "归一化 MAE",
        "higherIsBetter": false,
        "unit": "%"
      },
      {
        "key": "r2",
        "label": "决定系数 R²",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "peak_err_mw",
        "label": "日峰值误差",
        "higherIsBetter": false,
        "unit": "MW"
      },
      {
        "key": "qualified_rate",
        "label": "单日合格率",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "skill",
        "label": "相对 NWP 基线提升",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "night_mw",
        "label": "光伏夜间误报出力",
        "higherIsBetter": false,
        "unit": "MW"
      }
    ],
    "createdAt": "2026-11-25T16:00:00+08:00",
    "org": "Admin"
  },
  {
    "id": "server-fault-sim-bench",
    "name": "server-fault-sim-bench",
    "displayName": "服务器运行故障检测评测基准（仿真数据）",
    "description": "基于 Admin/server-telemetry-sim 测试集 v1.0（300 个 60 分钟窗口、18,000 个逐分钟真值），展示故障检测、预警和时延的模拟指标。",
    "task": "server-fault",
    "datasetId": "Admin/server-telemetry-sim",
    "datasetVersion": "v1.0",
    "split": "test",
    "evaluator": "server-fault-std-evaluator",
    "evaluatorVersion": "v1.0.0",
    "metrics": [
      {
        "key": "fault_f1",
        "label": "逐分钟故障检测 F1",
        "higherIsBetter": true,
        "unit": "%",
        "primary": true
      },
      {
        "key": "fault_auc",
        "label": "故障检测 AUC",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "state_macro_f1",
        "label": "故障类型 Macro-F1",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "event_recall",
        "label": "故障事件检出率",
        "higherIsBetter": true,
        "unit": "%"
      },
      {
        "key": "false_alarm_rate",
        "label": "正常窗口误报率",
        "higherIsBetter": false,
        "unit": "%"
      },
      {
        "key": "detect_delay_min",
        "label": "平均检测时延",
        "higherIsBetter": false,
        "unit": "分钟"
      },
      {
        "key": "warn_auc",
        "label": "10 分钟预警 AUC",
        "higherIsBetter": true,
        "unit": "%"
      }
    ],
    "createdAt": "2026-11-25T01:00:00+08:00",
    "org": "Admin"
  }
]
