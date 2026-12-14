# 细节增强注意力去雾（DEA-Net）（Admin/dehaze-deanet）

现代强基线去雾算法（Chen et al., IEEE TIP 2024）：结合高频细节增强块（DEBlock）、内容引导注意力（CGA）与多尺度 U-Net，兼具高 PSNR 与清晰纹理恢复。

## 算法与论文信息

- **技术路线**：DEA-Net（细节增强注意力 U-Net）
- **代表论文**：Chen et al., DEA-Net: Single Image Dehazing Based on Detail-Enhanced Convolution and Content-Guided Attention, IEEE TIP 2024
- **推理框架**：PyTorch
- **运行设备**：{{hardware}}（声明显存 3.0 GB）
- **训练集 / 评测基准**：`Admin/dehaze-dataset@v1.0` / `dehaze-bench`（PSNR & SSIM）

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/dehaze-deanet/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0`）、`file`（JPG / PNG 雾天图片）
- 返回：真实去雾后图像（`outputImage` Base64 Data URL）、耗时与设备信息
