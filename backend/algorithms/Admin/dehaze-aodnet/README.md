# 轻量物理网络去雾（AOD-Net）（Admin/dehaze-aodnet）

经典轻量物理 CNN 去雾算法（Li et al., ICCV 2017）：将透射率与大气光合并为单变量 K(x) 端到端反演，仅 1.8K 参数、单图毫秒级极速推理。

## 算法与论文信息

- **技术路线**：AOD-Net（轻量物理 CNN）
- **代表论文**：Li et al., AOD-Net: All-in-One Dehazing Network, ICCV 2017
- **推理框架**：PyTorch
- **运行设备**：{{hardware}}（声明显存 0.5 GB）
- **训练集 / 评测基准**：`Admin/dehaze-dataset@v1.0` / `dehaze-bench`（PSNR & SSIM）

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/dehaze-aodnet/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0`）、`file`（JPG / PNG 雾天图片）
- 返回：真实去雾后图像（`outputImage` Base64 Data URL）、耗时与设备信息
