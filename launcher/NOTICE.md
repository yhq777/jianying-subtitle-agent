# 随包运行环境

发行包附带 Astral 的 [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261201) CPython 3.12.16 可移植构建，原始压缩文件及 SHA-256 记录在 runtime.json。Windows 版的 Python 许可在 python/LICENSE.txt，Mac 版在 python/lib/python3.12/LICENSE.txt。各组件的声明和许可证随原始发行文件保留。另附 filelock 4.4.1 的原始 wheel，MIT 许可见其中的 .dist-info/licenses/LICENSE。

其余依赖按平台清单下载，逐个校验 SHA-256，保留原始包及许可。首次下载的语音模型分别为 [Systran/faster-whisper-small](https://modelscope.cn/models/Systran/faster-whisper-small) 和 [faster-whisper-large-v3-turbo](https://modelscope.cn/models/mobiuslabsgmbh/faster-whisper-large-v3-turbo)，具体文件及哈希见 models.json。请按各项目的许可和使用条件使用。项目自身的 MIT 许可仅适用于本项目代码。

网络地址限于环境准备。依赖优先使用[清华 PyPI 镜像](https://mirrors.tuna.tsinghua.edu.cn/help/pypi/)，再尝试阿里和 PyPI 官方文件服务。模型优先使用[魔搭](https://modelscope.cn/docs/models/download)，再尝试 HF-Mirror 和 Hugging Face。内网如禁止访问外部站点，请使用已校验的离线资源目录。
