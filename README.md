# 剪映中英字幕助手

把同版音轨或原声 SRT 交给 Agent，先用一小段定风格，再翻译、校对、按原声重切。先交能导入的建议稿，听不准的位置单列 A / B 两套处理办法。适合品牌访谈、发布会和中英混合圆桌。

| 如果你是 | 从这里开始 | 需要准备 |
| --- | --- | --- |
| 剪辑、编导、制片 | [下载传媒版](https://github.com/yhq777/jianying-subtitle-agent/releases/latest/download/subtitle-studio.zip)，解压后双击对应系统的启动文件 | 用浏览器试练习。正式制作使用获准的文件型 Agent |
| 熟悉 AI 和命令行的用户 | [下载自动化版](https://github.com/yhq777/jianying-subtitle-agent/releases/latest/download/subtitle-pro.zip)，看下方命令 | Python 3.11 或 3.12，可选 Node.js、模型和 API |
| 想看版本说明或校验文件 | [查看发布页](https://github.com/yhq777/jianying-subtitle-agent/releases/latest) | 两个 ZIP 共用核心，任选其一 |

预览版 v0.3.0。与剪映、CapCut 及字节跳动无隶属关系。项目不包含模型权重、客户音视频或 API 凭证。下载包里的练习均为虚构。

## 传媒版双击启动

下载发布页的 `subtitle-studio.zip`，完整解压到可写的本地文件夹。请选发布附件，GitHub 自动生成的 Source code 不带便携环境。传媒版不需要事先安装 Python、FFmpeg、模型管理器或编程工具。只改已有字幕时可以直接打开 `review.html`，无需下载模型。

| 系统 | 双击哪个文件 |
| --- | --- |
| Windows 10 22H2 / 11，Intel 或 AMD 64 位 | `双击启动-Windows.cmd` |
| Apple 芯片 Mac，macOS 14 起 | `双击启动-Mac.command` |
| Intel Mac，macOS 13 起 | `双击启动-Mac.command` |

1. 首次预留 5 GB 本地空间，需下载约 2.2 GB。自动解压随包 Python，安装对应的依赖并验证 small 与 large-v3-turbo 两套多语模型。默认 CPU，建议 16 GB 内存。启动窗口会显示进度，下载中断后重新双击。
2. 看到“启动完成”后，将一个音视频文件放进「待转写」，再双击同一个启动文件。也可以首次就放入。它会在本机跑双模型识别，记录结果到「本机转写」。未放文件时只准备环境，多份文件时不会擅自挑选。初稿和差异供核听使用。
3. 从启动完成页复制话术，将解压目录交给获准使用的文件型 Agent，确认语种、风格、专名及样片后再做全片。启动器不安装在线 Agent，不申请账号，不代发素材。在线 Agent 处理文本仍需满足公司的保密要求。

运行环境放在当前用户目录，不改系统 Python、PATH 或全局 pip 设置。依赖优先走清华和阿里镜像，模型优先走魔搭。无法下载时会切换备用站点，国内网络策略因单位而异。严格内网可让 IT 按[传媒版操作手册](传媒版操作.md)制作一次离线资源包。所有安装文件和模型都有固定 SHA-256，见[来源和许可](launcher/NOTICE.md)。

下方命令行说明供开发者和自动化版用户参考。传媒版用户按上面三步即可，遇到系统安全拦截请按公司规定核验来源，勿关闭系统安全防护。

## 第一次试用

双击 `review.html` 即可试用。打开第 3 条检查实验室条件、产品名和“最多”，第 4 条试选不同听法。示例没有录音。点击保存进度会下载 JSON，下次打开它恢复。校对页本身不调模型，不会上传文件。收到正式项目先打开交接中的「校对页.html」，稿件已经载入。未嵌入试听音频时再选择同版媒体。

在支持读写文件的 Agent 中选择解压目录，告诉它按本版的 `skills/subtitle-studio/SKILL.md` 或 `skills/subtitle-pro/SKILL.md` 做本片。也可使用下载包内同名的技能 ZIP。安装技能后需保留整个解压目录供脚本调用。只需其中一版技能。若客户端不支持导入，直接读文件即可。

> 先问我本片要交哪些语种和轨道。风格按自然访谈，也给我看看忠实和精简的差别。结合术语表，选一段有中英切换和数字的原声试排，等我确认再继续。修订时按原声切分，把新旧句对应起来。先交建议稿，听不准的地方给两个有依据的选项和具体操作。未经确认不上传音视频。

每片单独选轨。客户口径可复用，样片需要重新确认。原声、旧译和客户术语表分别保留。原声决定说了什么，脚本和品牌资料辅助确定专名。中文去句读也保留英文词间空格、连字符、小数点和百分号。数字、人名、否定、比较条件需要人工终审。

## 技术说明

下列命令在解压根目录运行。只校对已有 SRT、生成试排、由 Agent 直接翻译和导出，仅用 Python 标准库。语音识别和剪映 CLI 属于可选组件。脚本要求新输出路径，重复试验请用不同名字。Windows 可用 [Python 下载页](https://www.python.org/downloads/windows/)，Mac 用 [macOS 下载页](https://www.python.org/downloads/macos/)。以下示例用 `python` 表示当前解释器。

### 1. 安装与无密钥试跑

Windows PowerShell 在解压目录运行以下命令。

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe tools/deliver.py examples/demo.json --out delivery-demo
```

Windows 后续命令也可把 `python` 换成 `.venv\Scripts\python.exe`，无需更改执行策略。macOS 在终端进入解压目录后运行以下命令。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python tools/deliver.py examples/demo.json --out delivery-demo
```

打开 `delivery-demo`。应有 4 条建议字幕、两套听辨预案、修改对照、旧句到新句、操作说明和校对页。打开其中的校对页，选择同目录的 `review.json`。若安装受公司网络限制，请 IT 在同平台联网机用 `python -m pip download -r requirements.txt -d wheels` 准备依赖，目标机改用 `python -m pip install --no-index --find-links wheels -r requirements.txt`。

### 2. 从音视频取原声

已取得 UTF-8 原声 SRT 的项目直接去下一节。TXT 不带时间码，作为参考稿。带片头、变速或删剪的项目要使用同一版剪辑导出的素材。示例取默认音轨，多音轨项目先导出正确的混音。

**本机转写**用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 多语模型，默认 CPU INT8、原语种、多语识别、语音活动检测及词时间。长停顿前后分开识别，恢复原音轨的绝对时间，并标记检测到的语言切换。短句内混说、弱声和人名仍可能误识别。首次按名称使用时需下载权重。国内网络不能访问模型源时，在获准的联网机器准备 [多语 small 模型目录](https://huggingface.co/Systran/faster-whisper-small/tree/main)，复制完整文件，勿只复制缓存的符号链接。至少核对 model.bin、config.json、tokenizer.json 和 vocabulary.txt。不要用 .en 英语单语版。

```sh
python tools/speech.py "clip.wav" --model small --out transcript
# 已预置权重时改用本地路径
python tools/speech.py "clip.mp4" --model "./models/faster-whisper-small" --out transcript-local
```

**国内云识别**只在项目允许把音频传往阿里云百炼北京地域后使用。由管理员按[创建密钥](https://help.aliyun.com/zh/model-studio/get-api-key)、[获取 Workspace ID](https://help.aliyun.com/zh/model-studio/obtain-the-app-id-and-workspace-id)配置同地域的进程环境变量 `DASHSCOPE_API_KEY` 和 `BAILIAN_WORKSPACE_ID`。不需要公网音频链接。脚本在本机转为 16 kHz 单声道 WAV，约每 49 至 55 秒找低能量处切块，再把音频数据逐块发给 [Fun-ASR-Flash](https://help.aliyun.com/zh/model-studio/fun-asr-flash-recorded-speech-recognition-http-api)，累加毫秒偏移。长音频解码会占用内存，分块交界要回听。云识别计费见[模型页](https://help.aliyun.com/zh/model-studio/fun-asr-flash)。

```sh
python tools/speech.py "clip.mp4" --engine cloud --allow-audio-upload --out transcript-cloud
```

两条路径都输出 `source.json`（含可用词级时间和风险标记）与 `source.srt`。在线 Agent 读取文本仍可能把文字发到模型端。对外发受限的项目只在获准的本机环境执行相应步骤。

### 3. 试排和整片翻译

复制 `examples/profile.json` 为客户配置，修改 `style`（访谈、忠实、精简）、`maxZh`、`maxEn`、`punctuation`、`glossary`、`order`（zh-en 或 en-zh）及 `notes`。这些是模型要求和人工检查阈值。不会强删字符凑长度。每次显式指定 `--tracks`，可选 zh、en、bi、source 或逗号组合。原声始终另存，若只需原声直接取 source.srt。

```sh
python tools/workflow.py new examples/source.srt --old examples/old.srt --tracks zh --profile examples/profile.json --start 1 --count 2 --out work
```

新建去掉 `--old`。真实项目把第一个路径换成转写的 `transcript/source.json` 或同版原声 SRT。修订默认采用原声时间轴，旧句按时间交集关联，可多对多。旧工程只能改字时使用 `--lock-timing`，若原声跨多条旧句需要按上下文分摊，不能重复翻译。试排范围按字幕位置从 1 开始，默认 8 条。

**使用当前 Agent** 时让它根据技能填写 `work/sample.json` 的所选语言和审核字段，另存 `preview.json`。双语需要同时填写 zh 和 en。原 id、时间、原文和旧译不变。先在校对页或对话里看试排，接受后执行 approve。再让 Agent 按确认样片补齐 `full.json`，保留已认可的句子，另存 `review.json`。

**直接调用模型**时由管理员从 [DeepSeek 开放平台](https://platform.deepseek.com/api_keys)创建项目密钥，在当前进程环境安全注入 `DEEPSEEK_API_KEY`。不要把值发到聊天或写进仓库。每次 translate 都会把对应文字、配置、示例与上下文发给 DeepSeek，按量付费。默认 deepseek-flash，可加 `--model deepseek-v4-pro`。两种路径任选其一，均须确认样片。

```sh
python tools/workflow.py translate work/sample.json --allow-text-upload --out preview.json
# 先停下看样片。本人明确同意后才执行下一条
python tools/workflow.py approve work preview.json --confirm-sample --out full.json
python tools/workflow.py translate full.json --allow-text-upload --out review.json
python tools/deliver.py review.json --out delivery
```

脚本按批携带相邻句、客户口径与已确认示例，验证编号、顺序和缺译。让 Agent 再通读整段检查误译、漏句、指代和承诺。若出现两种会改变原意的听法，应在 `plans` 提供 A、B 两项，包含 `when`、相应语言文案和 `action`。参看 `examples/demo.json`。第一版采用可上屏的建议写法，风险单列。无另一种可靠读法时只写核对说明。模型调用中断时不会输出半份定稿，重新运行可能重复计费。

### 4. 用词级时间细切与导出

默认重切使用原声分段。需要在段内再拆时，让 Agent 查 `work/original.json` 中的 words（起点毫秒、终点毫秒、词），结合试排选择词尾，生成下列形式的 `cuts.json`。仅当人确实听出切点时才给该项增加 `"heard":true`。下例为结构示意，实际毫秒必须来自本片。最后一段继承原句终点。双语每段都要填 zh、en。带 A/B 候选的句子先处理分歧。

```json
[{"id":3,"parts":[{"end":6800,"zh":"实验室测试中"},{"zh":"续航最多延长20%"}]}]
```

```sh
python tools/deliver.py review.json --split cuts.json --original work/original.json --confirm-recut --out delivery-recut
```

打开交付目录中的「校对页.html」并载入同目录的 `review.json`。按时间回听，选择候选、修改并确认，保存进度。用页面导出 SRT，或运行 `python tools/deliver.py "字幕校对进度.json" --final --out delivery-final`。若有孤立旧句，先查「旧句到新句.txt」逐一确认遗漏或删除，再由 Agent 记录 `oldGapsChecked: true`。锁时模式的未匹配原声需补回或另行确认后重建。不要把未核实的内容标为确认。

### 5. 剪映 CLI

自动化版使用社区项目 [capcut-cli](https://github.com/renezander030/capcut-cli)，非官方。安装 [Node.js LTS](https://nodejs.org/zh-cn/download)，在自动化版目录运行以下命令。项目锁定 0.39.1，无需全局安装。

```sh
npm ci --ignore-scripts
# 从支持的明文草稿只读导出，请检查是否混入标题
python tools/workflow.py bridge read "同版草稿目录" --out extracted.srt
# 在隔离目录导入并逐条回读字幕，输出 check.json
python tools/workflow.py bridge sandbox delivery/建议稿_zh.srt --out sandbox
```

草稿格式随系统和版本变化。只读导出如遇加密或标题轨冲突，改用剪映手动导出的 SRT。sandbox 使用上游自带的 CapCut 模板，不触碰真实工程。若有兼容、可写的剪映明文工程副本，可在关闭编辑器后用以下原生命令预演并导入新轨。只对专门复制的副本操作，拦截时停止，不强写或解密。

```sh
npx --no-install capcut version "草稿副本" --jianying
npx --no-install capcut import-srt "草稿副本" delivery/建议稿_zh.srt --track-name review --jianying --dry-run
npx --no-install capcut import-srt "草稿副本" delivery/建议稿_zh.srt --track-name review --jianying
```

最终交付以 UTF-8 SRT 为准。剪映专业版复制工程，在「文本」或「字幕」内找本地字幕导入，对齐音轨起点，关闭重复旧轨，查首中尾、最快、最长、英文混排及样式。SRT 不包含剪映原字效。见[版本支持矩阵](https://github.com/renezander030/capcut-cli/blob/master/docs/version-support.md)。

## 验证和开发

在源码目录执行 `python -m unittest discover -s tests -v`。测试使用虚构数据及模拟网络响应，覆盖时间、试排确认、旧新映射、双语、A/B、上传开关和重切。用 `python build.py` 生成两个独立 ZIP。构建时会下载并核验运行文件，也可用 `--runtime-dir` 指向预置的三个 tar.gz 和 filelock wheel。真实客户文件放仓库外。不要提交素材、工作目录、账号、密钥或模型。

macOS 上已测本机语音识别、Chrome 校对与 SRT 下载、CLI 隔离模板回读。Windows 一键版尚需实机验收。目标剪映专业版的打开与字效、云端识别和付费模型的真实响应需要在部署环境用获准样片验收。没有跨模型准确率排名。项目代码使用 MIT，依赖、模型和在线服务各自适用其许可及条款。
