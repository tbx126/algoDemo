# 暗通道先验去雾（DCP）（Admin/dehaze-dcp）

经典物理先验去雾算法（He et al., CVPR 2009）：基于暗通道先验估计透射率并用快速导向滤波细化，纯 CPU 零显存、无需训练。

## 算法与论文信息

- **技术路线**：DCP（暗通道先验 + 导向滤波）
- **代表论文**：He et al., Single Image Haze Removal Using Dark Channel Prior, CVPR 2009
- **推理框架**：NumPy
- **运行设备**：纯 CPU（NumPy + 积分图导向滤波，0 GB 显存）
- **训练集 / 评测基准**：`Admin/dehaze-dataset@v1.0` / `dehaze-bench`（PSNR & SSIM）

## 在线推理接口

- 路由：`POST /real-api/algorithms/Admin/dehaze-dcp/infer`（`multipart/form-data`）
- 参数：`version`（`v1.0.0`）、`file`（JPG / PNG 雾天图片）
- 返回：真实去雾后图像（`outputImage` Base64 Data URL）、耗时与设备信息
