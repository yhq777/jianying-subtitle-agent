# 维护剪映中英字幕助手

制作具体影片时先按对应版本读取 [传媒版技能](skills/subtitle-studio/SKILL.md) 或 [自动化版技能](skills/subtitle-pro/SKILL.md)。[传媒版操作](传媒版操作.md) 和 [命令手册](docs/命令行.md) 给出完整调用示例。下文用于修改源码。

## 从任务定位文件

| 任务 | 入口 | 保持不变的约定 |
| --- | --- | --- |
| 首次启动、下载与校验 | `launcher/app.py`、`launcher/fetch.py`、`launcher/*.json` | 区分平台，安装前校验 SHA-256 |
| 双听、专名、短回应 | `tools/listen.py`、`tools/evidence.py` | 原声、第二遍识别和核听依据分别留存 |
| 试排、确认、整片 | `tools/studio.py`、`tools/workflow.py` | 每片选轨，明确确认样片后再处理全片 |
| 交接、映射、对照 | `tools/deliver.py`、`tools/pages.py` | 毫秒时间码，同声对照先验锁定清单 |
| 用户页面 | `ui/`、`tools/render_ui.py` | 离线单文件，可直接双击，不依赖前端服务 |
| 两个发布包 | `build.py` | 按文件清单打包，每版携带自己的技能 |

## 修改页面

四个页面共用 `ui/base.css`、`ui/brand.svg` 和 `ui/icons.json`。布局、局部样式和交互分别在同名前缀的 HTML、CSS、JS 中。直接修改 `ui/`，再生成下表的成品文件。开发时无需安装前端依赖。

| 模板 | 生成文件 | 动态数据 |
| --- | --- | --- |
| `welcome` | `launcher/welcome.html` | 启动器填入平台、启动文件、结果链接和交接话术 |
| `guide` | `先读我.html` | 六个章节锚点和可复制话术 |
| `review` | `review.html` | `seed` 来自 `examples/demo.json`，项目页通过 `tools/pages.py` 替换 `seed`、`audioData` |
| `compare` | `compare.html` | `versions` 携带两版字幕、统计和音频，按时间交集显示 |

项目文本写入 DOM 使用 `textContent`。嵌入 JSON 通过 `pages.js(data)` 转义小于号，保留单一数据槽。界面筛选只改变显示范围，导出使用完整稿件和选中轨道。点击候选只改当前句，保留原始证据和人工确认步骤。

## 本地验证

在仓库根目录运行，源码与生成文件一起提交。

```sh
python tools/render_ui.py
python tools/render_ui.py --check
python -m unittest discover -s tests -v
python build.py
```

构建会下载并核验便携运行文件。已有缓存时可用 `python build.py --runtime-dir <目录>`。浏览器检查通用练习和由 `studio.py demo` 生成的项目，覆盖超长、A/B、保存恢复、试排定稿限制和 SRT。不同切点的对照页应显示单边空档。只在仓库外处理真实音视频、客户术语和交接文件。公开样例与测试使用虚构数据。
