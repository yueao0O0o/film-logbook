# 胶片手记 · Film Logbook

给拍胶片的人用的本地相册。一卷扫完，把装着 JPG 的文件夹加进来，就能翻底片、挑出五星照片，或回头看看哪几卷拍得最满意。照片和片库都留在自己的电脑上。

## 下载

| 你的电脑 | 下载最新版 | 怎么打开 |
| --- | --- | --- |
| Mac · Apple 芯片（M 系列） | [下载 macOS 版（DMG）](https://github.com/yueao0O0o/film-logbook/releases/latest/download/Film-Logbook-macOS-arm64.dmg) | 打开磁盘映像，把「胶片手记」拖到「应用程序」 |
| Windows · 64 位 Intel / AMD | [下载 Windows 版（EXE）](https://github.com/yueao0O0o/film-logbook/releases/latest/download/Film-Logbook-Windows-x64.exe) | 下载后双击运行，无需另装 Python |

[所有版本与发布说明](https://github.com/yueao0O0o/film-logbook/releases)

## 从第一卷开始

1. 点 **添加胶卷**，选中直接存放 JPG/JPEG 的文件夹，再点 **导入所选胶卷**。Windows 按住 `Ctrl`、Mac 按住 `⌘` 可选多卷，`Shift` 可连选。每个文件夹单独成卷，已有评分和标签会一起读入。
2. 点卷封面看片，双击放大，用左右方向键换张。想补地点、相机或评分，可以在 **待补资料** 里一次选多张。修改先存成草稿；只有在 **待写入 → 写入元数据** 确认后才会修改 JPG，写入前会备份原片。
3. 打开 **拍摄统计**，沿时间线看每卷均分和各型号的张数、卷数。横拖圈选月份，下方的数量明细会一起更新；点图就能回到对应的照片。

左下角的 **设置** 可以切换日间或夜间模式，也可以减少动态效果。选好后立即生效，下次打开仍会保留。

## 更新日志

**[v0.1.2](https://github.com/yueao0O0o/film-logbook/releases/tag/v0.1.2) · 2026-12-29 · 日间与夜间模式**

- 「设置」里可以切换日间 / 夜间模式。片库、看大图、统计图和弹窗会一起换色，照片本身保持原色。
- 「减少动态效果」也移到了这个菜单，升级后保留原有选择。

**[v0.1.1](https://github.com/yueao0O0o/film-logbook/releases/tag/v0.1.1) · 2026-12-29 · 一次导入多卷**

- Windows 和 Mac 都能一次选多个文件夹。比如同时选中「春游」和「夜景」，片库会出现两卷，即使照片同名也不会混在一起。
- 再选同一文件夹只更新原卷。空文件夹会提示原因，不影响其余卷导入。

**[v0.1.0](https://github.com/yueao0O0o/film-logbook/releases/tag/v0.1.0) · 2026-12-29 · 首个桌面版**

- 按卷浏览扫描照片，自选封面，在首页集中回看五星照片。
- 批量补主题、胶片、相机、地点和评分；可只填空项，保留已有记录。
- 按胶卷或标签筛选统计，一键切换柱状图、折线图和饼图。`5219` 和 `5219 除碳` 分开计数。

[使用说明](docs/guide.md) · [从源码运行](docs/development.md) · [第三方组件](docs/desktop-notices.md)
