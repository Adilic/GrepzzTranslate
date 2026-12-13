# 第三方组件

GrepzzTranslate 在运行时不调用云服务。以下依赖及数据遵循各自的许可；本文件不改变上游许可。

- Python：PSF License。https://www.python.org/psf/license/
- PySide6 / Qt for Python：LGPLv3 / GPLv3 或商业许可，具体组件见随包许可及 https://doc.qt.io/qtforpython-6/licenses.html 。本项目使用动态链接 Qt Core / Gui / Widgets，允许替换相应动态库。源代码及对应版本可从 https://download.qt.io/official_releases/QtForPython/ 获取。
- SudachiPy：Apache License 2.0。https://github.com/WorksApplications/SudachiPy
- SudachiDict：Apache License 2.0 及上游词典声明。https://github.com/WorksApplications/SudachiDict
- PyWinRT：MIT License。https://github.com/pywinrt/pywinrt
- PyInstaller：GPL 2.0，含生成应用的分发例外。https://pyinstaller.org/en/stable/license.html
- Windows OCR 引擎与语言资源：系统组件，由 Microsoft 授权提供，不包含在本项目分发目录中。

英语词库由 [ECDICT](https://github.com/skywind3000/ECDICT) 的 `ecdict.csv` 转换为 SQLite。保留词条释义、音标与词形，增加本项目表结构与数据来源记录。上游许可证原文随包保存在 `resources/licenses/ECDICT-LICENSE.txt`。来源 CSV SHA256：`1a6947e04785db63613a92e14903cdae7954f7e84860b10e68e5c7cbb3f9c3cf`。演示日语词条为本项目手工编写的少量测试数据；JMdict 尚未引入。

打包脚本将已安装 Python 依赖的许可文件收集到 `licenses/`。公开分发前应保留本说明、上游许可和修改说明，检查所用确切版本的许可要求。
# 离线翻译模型（v0.1.4）

使用 Argos 官方索引 https://github.com/argosopentech/argospm-index 中的 English→Chinese 1.9 模型。原始包下载地址与 SHA256 保存在 resources/translation/*/provenance.json，原作者说明保存在同目录 README.md；仅提取推理模型与分词器，未改动权重。英中包声明其 OPUS-MT 原始模型为 CC-BY 4.0，作者 Jörg Tiedemann、Santhosh Thottingal。运行时使用 CTranslate2（MIT）与 SentencePiece（Apache-2.0），依赖许可证随包附带。日语由下文 NanoSakura 直接译为中文。

## 日中直译（v0.1.8）

NanoSakura-0.3B-Onnx 由 telecomadm1145 发布，使用作者发布的 INT8 ONNX 权重，模型卡声明 MIT；上游未单列 LICENSE 文件，原始声明完整保存在模型目录 `README-upstream.md`。固定来源：https://huggingface.co/telecomadm1145/NanoSakura-0.3B-Onnx/tree/a46f2ed2dd1b8a601f0d8f5cb381804e745fae72 。权重不作修改，文件校验值见 `provenance.json`。运行代码由本项目实现，不加载仓库中的自定义 Python 代码，不使用 trust_remote_code。

## 中文→日语 / 英语（v0.2.0）

中→日使用 OPUS-MT 模型 `opusTCv20210807-sepvoc_transformer-big_2022-07-28`（zho-jpn），作者 Language Technology Research Group at the University of Helsinki（Jörg Tiedemann 等，OPUS-MT / Tatoeba-Challenge 项目），许可 CC-BY 4.0。来源：https://object.pouta.csc.fi/Tatoeba-MT-models/zho-jpn/opusTCv20210807-sepvoc_transformer-big_2022-07-28.zip ，SHA256 `bee6b96f9ab1abe50808374d926c2211798a2437ed684d700fc37f5da4d7d1da`。修改说明：使用 CTranslate2 MarianConverter 转为 INT8 量化格式，未重新训练；输入按上游 preprocess.sh 折叠标点，输出把 ASCII 标点还原为日文标点。上游 LICENSE 与 README 随模型目录 `resources/translation/zh_ja/` 保存。

中→英使用 Argos 官方索引中的 Chinese→English 1.9 模型，下载地址与 SHA256 保存在 `resources/translation/zh_en/provenance.json`，原作者说明保存在同目录 README.md；仅提取推理模型与分词器，未改动权重。

ONNX Runtime（MIT）与 Hugging Face Tokenizers（Apache-2.0）使用预编译 CPU 依赖，许可证由打包脚本收集到 `licenses/`。只加载本地 ONNX / JSON 文件，ONNX Runtime 遥测已禁用。当前默认发行包包含 NanoSakura、Argos 英中 / 中英与 OPUS-MT 中日模型，不包含 LFM、CAT 或其他评估候选。
