# GrepzzTranslate：给 Claude 的项目说明

Windows 离线屏幕查词工具（英语、日语 → 中文；中文 → 日语 + 英语）。Python 3.12 + PySide6，打包成 `dist/GrepzzTranslate/GrepzzTranslate.exe` 日常使用。用户不写代码细节，希望你直接把事情做完，用中文简短汇报。

## 在新电脑上部署（用户只做了 git clone）

用户说"部署 / 配好环境 / 一键安装"时，按顺序做完下面的步骤，不用每步都问。只在标明"先问"的地方停下来问。

1. **Python 3.12 x64**：运行 `py -0p`，列表里要有 3.12。没有就安装：
   `winget install --id Python.Python.3.12 -e --scope user --silent --accept-package-agreements --accept-source-agreements`
   必须是 3.12（依赖的预编译包只在 3.12 上验证过），电脑上有别的版本不影响。装完 `py -0p` 仍看不到 3.12 时，开一个新的 PowerShell 再试。
2. **先问**用户有没有从旧电脑带来资源文件。带了就先放到相同路径再进行下一步，脚本会复用，不再下载：
   - `resources/translation/en_zh/`、`ja_zh_nano/`、`zh_ja/`、`zh_en/`（整个文件夹）
   - `resources/dictionaries/english.db`
   - 没带也没关系：下一步会自动下载约 1.4 GB（来源 raw.githubusercontent.com、argos-net.com、huggingface.co、object.pouta.csc.fi；其中中→日原始包 776 MB，转换后只保留约 219 MB）。
3. **运行设置脚本**（PowerShell，耗时几分钟，超时设到 600000 ms 或放后台）：
   `powershell -ExecutionPolicy Bypass -File scripts/setup-dev.ps1`
   它会建 `.venv`、按 `requirements.lock.txt` 装依赖、可编辑安装本项目、准备词库和四个模型，最后运行 `scripts/check-dev.py`。成功时最后一行是"开发环境就绪"。失败就修好原因后重跑，已完成的部分会跳过。
4. **Windows OCR**：如果检查结果里 `Windows OCR` 是 `[FAIL]`（缺 `en`、`ja` 或 `zh-Hans`），这是系统组件，需要管理员权限。不要自己改系统设置，把下面三条命令给用户，让用户在"以管理员身份运行"的 PowerShell 里执行，然后重跑 `scripts/check-dev.py`：
   `Add-WindowsCapability -Online -Name 'Language.OCR~~~en-US~0.0.1.0'`
   `Add-WindowsCapability -Online -Name 'Language.OCR~~~ja-JP~0.0.1.0'`
   `Add-WindowsCapability -Online -Name 'Language.OCR~~~zh-CN~0.0.1.0'`
5. **跑测试**：`.\.venv\Scripts\python.exe -m pytest -q`，应全部通过（2026-12-13 为 102 passed）。如果报 `PermissionError` 且路径含 `pytest-of-<用户名>`，那是系统临时目录权限问题，不是代码问题：加 `-p no:cacheprovider --basetemp <一个可写的临时目录>` 重跑。
6. **打包日常使用的 exe**：`powershell -ExecutionPolicy Bypass -File scripts/build.ps1`，生成 `dist/GrepzzTranslate/GrepzzTranslate.exe`。脚本只覆盖程序文件，保留 `dist/GrepzzTranslate/` 里的 `config.json`、`data/`、`logs/`。
7. **先问**用户有没有从旧电脑带来设置和历史（旧电脑的 `dist/GrepzzTranslate/config.json` 和 `dist/GrepzzTranslate/data/`）。有就在程序没运行时复制到新的 `dist/GrepzzTranslate/` 里。
8. **先问**要不要在桌面建快捷方式，指向 `dist\GrepzzTranslate\GrepzzTranslate.exe`，工作目录设为同一文件夹。
9. **Git 身份**：`git config --global user.name` 为空时，名字用 `Adilic`；邮箱**先问**用户，不要猜。
10. 最后用几行告诉用户：哪些步骤成功了、测试结果、哪些还需要用户自己做（通常只有 OCR）。

如果用户在旧电脑上直接复制了整个 `dist/GrepzzTranslate/` 文件夹过来，那个 exe 不依赖 Python 就能运行，第 6、7 步可以跳过；开发环境（第 1 到 5 步）仍然要装。

## 必须遵守

- `dist/GrepzzTranslate/` 是用户每天在用的程序，其中 `config.json` 和 `data/history.db` 是真实设置和查询历史，绝不删除或覆盖。项目根目录的 `config.json`、`data/` 只是源码运行时的测试数据。
- 不要复制或修补 `.venv`。它写死了基础 Python 的绝对路径，换电脑或基础 Python 被删就会报 `No Python at '...'`。处理办法永远是删掉 `.venv` 重跑 `setup-dev.ps1`。
- 不要提交 `.venv/`、模型、词库 `.db`、`config.json`、`data/`、`logs/`、`build/`、`dist/`、`*.lnk`，`.gitignore` 已经排除。
- 程序只使用四个模型：`en_zh`（Argos，英→中，CTranslate2）、`ja_zh_nano`（NanoSakura，日→中，ONNX Runtime）、`zh_ja`（OPUS-MT zho-jpn，中→日，CTranslate2）、`zh_en`（Argos，中→英，CTranslate2）。旧的 LFM、Argos 日英后端已在 2026-12 删除，不要恢复。`zh_ja` 必须从 Helsinki 官方原始 Marian 包转换（`install_chinese_japanese.py`），Hugging Face 上的 `opus-mt-tc-big-zh-ja` 词表损坏，输出乱码。
- `scripts/*.ps1` 必须保存为带 BOM 的 UTF-8。没有 BOM 时，Windows PowerShell 5.1 会按系统编码（如日文系统的 cp932）读取，中文变乱码并报语法错误。`tests/test_scripts_encoding.py` 会检查。
- 依赖改动要同时更新 `pyproject.toml`（版本范围）和 `requirements.lock.txt`（确切版本）。
- 运行 `build.ps1` 会改动 `dist/GrepzzTranslate/` 里的程序文件。部署时可以直接跑；平时改完代码要重新打包时，先告诉用户。

## 两台电脑之间接力

开始前 `git pull`；拉下来的改动涉及 `pyproject.toml` 或 `requirements.lock.txt` 时重跑 `setup-dev.ps1`。结束后提交并 `git push`。推送被拒就 `git pull --rebase` 后再推。模型、设置和历史不随 Git 同步。

## 常用命令

| 用途 | 命令 |
| --- | --- |
| 从源码启动 | `.\.venv\Scripts\python.exe run.py` |
| 环境检查 | `.\.venv\Scripts\python.exe scripts/check-dev.py` |
| 测试 | `.\.venv\Scripts\python.exe -m pytest -q` |
| 打包 | `powershell -ExecutionPolicy Bypass -File scripts/build.ps1` |
| 重装日中模型 | `.\.venv\Scripts\python.exe scripts/install_japanese_direct.py` |
| 重装英中、中英模型 | `.\.venv\Scripts\python.exe scripts/install_translation_models.py` |
| 重装中日模型 | `.\.venv\Scripts\python.exe scripts/install_chinese_japanese.py` |
| 重建英语词库 | `.\.venv\Scripts\python.exe scripts/install_ecdict.py` |

## 代码在哪

- `src/grepzztranslate/`：`app.py` 托盘和总控，`hotkey.py` 全局快捷键，`capture.py` Alt+Q 截图框选，`selection.py` Alt+1 读取选中文字，`ocr.py` Windows OCR，`worker.py` 后台查词线程，`lookup.py` 查词流程，`dictionary.py` SQLite 词典，`language.py` 语言判断（中日区分），`translation.py`、`japanese_direct.py`、`chinese.py` 离线翻译，`ui.py` 浮窗和设置窗口。
- `scripts/`：环境搭建、资源安装、打包。
- 更详细的说明见 `docs/DEVELOPMENT.md` 和 `README.md`。
