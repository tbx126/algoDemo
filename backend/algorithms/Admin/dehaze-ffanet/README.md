# 特征融合注意力去雾（FFA-Net）（Admin/dehaze-ffanet）

经典注意力 CNN 去雾算法（Qin et al., AAAI 2020）：引入通道注意力（CA）与像素注意力（PA）及多组特征融合，自适应处理空间不均匀浓雾。

## 算法与论文信息

- **技术路线**：FFA-Net（特征融合注意力 CNN）
- **代表论文**：Qin et al., FFA-Net: Feature Fusion Attention Network for Single Image Dehazing, AAAI 2020
- **推理框架**：PyTorch
- **运行设备**：{{hardware}}（声明显存 2.5 GB）
- **训练集 / 评测基准**：`Admin/dehaze-dataset@v1.0` / `dehaze-bench`（PSNR & SSIM）

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/dehaze-ffanet/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0`）、`file`（JPG / PNG 雾天图片）
- 返回：真实去雾后图像（`outputImage` Base64 Data URL）、耗时与设备信息
