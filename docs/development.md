# 从源码运行

桌面版使用 Python 3.9–3.11、PySide6 和 [ExifTool](https://exiftool.org/)。在仓库根目录运行：

```sh
python -m pip install -r requirements-desktop.txt
python film_desktop.py --exiftool /path/to/exiftool
```

开发模式下可通过 `FILMLOG_MODEL` 指向 `mobilenetv2-12.onnx`，用 `--data` 指定独立测试片库。发行版已包含这两个离线组件。

```sh
python -m unittest discover -s tests -v
python -m pip install pyinstaller
python tools/pack_desktop.py --exiftool /path/to/exiftool --output /path/to/empty-dist
```

打包需在目标平台运行。Mac 使用 ExifTool 的 Perl 脚本及相邻的 `lib/`；Windows 将官方 64 位包中的 `exiftool(-k).exe` 改名为 `exiftool.exe`，保留相邻的 `exiftool_files/`。可用 `--model` 指定已有的官方模型，打包脚本会核对文件摘要。

`--local-preview` 会构建可并行安装的「胶片手记验证版」。首次启动在 `FilmLogbook-Preview` 建独立片库；若已有正式版，使用 SQLite 快照复制索引并复用缓存预览，不升级正式版数据库。两个片库仍引用同一批原始 JPG。指定 `--data` 可直接使用单独的测试目录。

发布时，推送 `release/vX.Y.Z` 分支会在 Windows x64 机器上打包并启动 EXE。将同名 Release 草稿的目标设为这个提交的完整 SHA，再推送 `publish/vX.Y.Z` 分支，即可从已通过的任务取出原文件、上传并校验摘要。工作流只添加草稿附件，不自动公开版本。

安装包只作为最新版稳定 Release 的附件，不提交到 Git。README 保留两个固定的 `releases/latest/download` 入口。将 Mac DMG 和 Windows EXE 都附到草稿后再公开；发布后的 `latest-installers.yml` 从这两个公开入口下载文件，核对版本、大小和 SHA-256，均通过后才移除较旧稳定版的同名安装包。历史标签、发布说明和其他附件保留。如果一个下载不可用，先修复最新版，再手动运行该工作流并填入最新标签；若用 `GITHUB_TOKEN` 发布而未触发工作流，也可从 Actions 手动运行。

本地可先用 `python3 tools/retain_latest_installers.py vX.Y.Z --dry-run` 只读核对链接和待清理清单；脚本使用已登录的 GitHub CLI。

仓库中另有早期的只读 HTML 试用页，可用 `python tools/make_trial.py --help` 查看生成方式。个人照片、生成的页面和片库数据库不随发行版分发。
