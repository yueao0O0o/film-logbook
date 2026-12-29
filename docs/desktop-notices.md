# 本地组件

- 视觉特征使用 ONNX Model Zoo 的 MobileNetV2-12（Apache 2.0），[模型说明与许可证](https://github.com/onnx/models/tree/main/validated/vision/classification/mobilenet)，[Apache 2.0 全文](https://www.apache.org/licenses/LICENSE-2.0.txt)。将 1000 维分类输出居中、归一，用于检索相似照片；不使用 ImageNet 类别作为用户的主题词
- 模型运行在本机 ONNX Runtime CPU 后端（MIT）；不调用外部识图服务
- 元数据读写使用 Phil Harvey 的 ExifTool，[官方发布与许可](https://exiftool.org/)，按 Perl 自身的许可条款提供
- 窗口和图表使用 Qt 6 / Qt for Python（PySide6 Essentials，动态链接），[Qt 开源许可](https://www.qt.io/licensing/open-source-lgpl-obligations)。本地试用包不包含用户原片或图库数据库
