# 猫狗图像识别（cat-dog-classifier）

基于 PyTorch 真实训练与部署的猫狗二分类算法，在真实猫狗图像数据集 `Admin/cat-dog-dataset` 上训练，支持在线上传任意图片执行实时前向推理。

## 版本路线说明

| 版本 | 技术路线 | 输入尺寸 | 显存占用 |
| --- | --- | --- | --- |
| `v1.0.0` | ResNet-18 轻量级残差基线（冻结主干微调分类头） | 224×224 | 1.5 GB |
| `v2.0.0` | ResNet-50 深层残差网络（解冻顶层块 + 数据增强 + 标签平滑） | 224×224 | 3.2 GB |
| `v3.0.0` | ConvNeXt-Tiny 现代卷积主干（256×256 + 余弦退火 + 标签平滑） | 256×256 | 4.0 GB |

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/cat-dog-classifier/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0` / `v2.0.0` / `v3.0.0`）、`file`（JPG / PNG 图片）
- 运行设备：{{hardware}}

```json
{
  "predictions": [
    { "label": "猫", "score": 0.9912 },
    { "label": "狗", "score": 0.0088 }
  ]
}
```
