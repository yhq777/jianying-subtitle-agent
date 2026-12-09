![剪映中英字幕助手 · 听原声，定语气，逐句校对后交付 SRT](docs/cover.svg)

# 剪映中英字幕助手

把中英混说的访谈、圆桌或发布会做成剪映字幕。先听两段试排，定下语气、字数和专名，再让 Agent 做全片。听不清的地方保留两种听法和对应操作，剪辑同事可以先拿建议稿试片。

**[下载传媒版](https://github.com/yhq777/jianying-subtitle-agent/releases/latest/download/subtitle-studio.zip)**　 ·　 **[下载自动化版](https://github.com/yhq777/jianying-subtitle-agent/releases/latest/download/subtitle-pro.zip)**　 ·　 [版本与校验值](https://github.com/yhq777/jianying-subtitle-agent/releases/latest)

| 你要做什么 | 从哪里开始 | 需要准备 |
| --- | --- | --- |
| 试改几句已有字幕 | 解压任一版，打开 `review.html` | 浏览器，练习无需安装 |
| 从音视频开始制作 | **传媒版**　[制作与离线部署手册](传媒版操作.md) | Windows 或 Mac，能读写文件的获准 Agent |
| 批量制作、接模型或剪映 CLI | **自动化版**　[命令手册](docs/命令行.md) | Python 3.11 / 3.12，剪映 CLI 另需 Node.js |

两个版本共用校对和导出逻辑，选一个即可。请下载上面的 ZIP。GitHub 自动生成的 Source code 缺少传媒版随附的运行环境。

## 第一次打开，先看第 3 条

双击 `review.html`，随附的四条虚构字幕没有录音。第 3 条展示品牌片最容易遗漏的两处限定。

| 对照 | 内容 |
| --- | --- |
| 原声 | In our lab, Echo Air lasted up to 20% longer. |
| 旧稿 | EchoAir 续航提升了 20%。 |
| 建议稿 | 实验室测得 Echo Air 续航最多延长 20% |

先核实 **实验室条件** 和 **“最多”**，再处理超长提示。品牌名保留空格。到第 4 条试选 A 或 B，看看 `now` 和 `not` 会怎样改变发货承诺。选方案只会填入当前句，回听后再确认。

## 用自己的片子

1. **解压并启动。** 把一份同版音视频放进「待转写」，旧 SRT 和术语表放进「素材」。Windows 双击 `双击启动-Windows.cmd`，Mac 双击 `双击启动-Mac.command`。没有素材也能先配置。
2. **确认试排。** 从启动完成页复制话术，交给获准的 Agent。先选新建或修订，再选语言、轨道、语气、标点和行长。可以沿用客户偏好，每条片重新确认试排。
3. **回听和导出。** 打开交接中的 `校对页.html`，筛选专名、插话、否定和数字。点「保存进度」下载 JSON，点「导出建议稿 SRT」试片。修订时可查旧句到新句的映射。
4. **在剪映里检查。** 复制工程，导入本地 SRT，按音轨零点对齐并隐藏旧轨。检查首、中、尾和最长一句。SRT 不携带剪映字效。

<details>
<summary><strong>首次配置、国内网络和保密要求</strong></summary>

- Windows 10 22H2 / 11（Intel 或 AMD 64 位），Apple 芯片 Mac 需 macOS 14 起，Intel Mac 需 macOS 13 起。预留 5 GB，建议 16 GB 内存。
- 传媒版随附 Python，首次启动下载约 2.2 GB 的依赖和模型，默认 CPU 依次识别 small 和 large-v3-turbo。中断后再次双击，已校验文件可复用。无需修改系统 Python 或 PATH。
- 依赖优先走清华和阿里镜像，模型优先走魔搭。受限网络可请 IT 准备[离线资源](传媒版操作.md)。遇到系统拦截，按公司安全流程核验来源。见[来源、校验与许可](launcher/NOTICE.md)。
- 本机识别和校对页面不上传素材。在线 Agent、文本 API 和云转写各有授权范围及费用。只允许文字外发时，另建只含获准文本和工具的工作区。含回听音频的 HTML 和交接包也属于客户素材。

</details>

## 给 Agent 和维护者

在解压目录中让 Agent 读取当前版本的 `skills/<版本名>/SKILL.md`。也可导入包内同名技能 ZIP，脚本仍需完整目录。开工时可直接发送下面这段话。

> 先问我新建还是修订、本片要交哪些语言和轨道。用自然访谈风格，核对客户术语，挑两段包含中英切换和数字的原声试排。等我确认再做全片。先交建议稿，听不清的地方给两种有依据的方案和具体操作。发送素材或文字给外部服务前，先确认授权范围。

[传媒版技能](https://github.com/yhq777/jianying-subtitle-agent/blob/main/skills/subtitle-studio/SKILL.md)　·　[自动化版技能](https://github.com/yhq777/jianying-subtitle-agent/blob/main/skills/subtitle-pro/SKILL.md)　·　[源码与模板维护](https://github.com/yhq777/jianying-subtitle-agent/blob/main/AGENTS.md)　·　[示例数据](examples/demo.json)

预览版 v0.4.0 · [MIT](LICENSE) · 独立社区项目，与剪映、CapCut 及字节跳动无隶属关系。Windows 首次启动、目标剪映版本和付费服务仍需在部署环境验收。
