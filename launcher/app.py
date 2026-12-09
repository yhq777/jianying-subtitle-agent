"""Bootstrap a private runtime, then open the local guide or run a packaged command."""

from __future__ import annotations

import contextlib
import hashlib
import html
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch import (
    HERE,
    ROOT,
    fetch_models,
    fetch_wheels,
    load,
    model_items,
    sha,
    valid,
    wheel_items,
)

TOOLS = {"studio", "workflow", "deliver", "speech"}
EXT = {
    ".mp3",
    ".m4a",
    ".wav",
    ".mp4",
    ".mov",
    ".mkv",
    ".aac",
    ".flac",
    ".webm",
    ".ogg",
    ".m4v",
}
PORTABLE_ENV = {
    "PIP_CONFIG_FILE": os.devnull,
    "PIP_NO_INPUT": "1",
    "PIP_DISABLE_PIP_VERSION_CHECK": "1",
    "HF_HUB_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "TOKENIZERS_PARALLELISM": "false",
    "PYTHONNOUSERSITE": "1",
    "PYTHONUTF8": "1",
}


@contextlib.contextmanager
def locked(home):
    # OS locks are released even when the user closes the window during setup.
    with (home / "setup.lock").open("a+b") as f:
        if not f.tell():
            f.write(b"0")
            f.flush()
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise RuntimeError("另一个启动窗口正在工作，请等待它完成。") from e
        yield


def run_py(*args, cwd=ROOT):
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-u", *map(str, args)], cwd=cwd, check=True
    )


def install(home, key, source, offline):
    paths = fetch_wheels(home, key, source, offline)
    req = home / ("deps-" + key + ".txt")
    req.write_text(
        "".join(
            "./" + p.name + " --hash=sha256:" + info["sha256"] + "\n"
            for p, (_, info) in zip(paths, wheel_items(key))
        ),
        encoding="ascii",
    )
    run_py(
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--no-input",
        "--no-index",
        "--no-cache-dir",
        "--no-deps",
        "--no-compile",
        "--only-binary=:all:",
        "--require-hashes",
        "--force-reinstall",
        "--quiet",
        "--no-warn-script-location",
        "-r",
        req,
        cwd=paths[0].parent,
    )
    run_py("-m", "pip", "--isolated", "--disable-pip-version-check", "check")


def smoke(model=None):
    import av
    import imageio_ffmpeg
    import numpy as np
    from faster_whisper import WhisperModel
    from faster_whisper.vad import get_speech_timestamps

    audio = np.zeros(16000, dtype=np.float32)
    if model is None:
        get_speech_timestamps(audio)
        print(
            "  已检查音视频解码、语音检测与 FFmpeg",
            imageio_ffmpeg.get_ffmpeg_version(),
            av.__version__,
        )
    else:
        engine = WhisperModel(
            str(model), device="cpu", compute_type="int8", local_files_only=True
        )
        segments, _ = engine.transcribe(
            audio,
            language="en",
            beam_size=1,
            max_new_tokens=2,
            condition_on_previous_text=False,
        )
        list(segments)
        print("  " + model.name + " · 已通过本机推理测试")


def check_space(home, key, first):
    items = list(model_items()) + (wheel_items(key) if first else [])
    required = sum(
        max(
            0,
            info["size"]
            - max(
                (p.stat().st_size if p.is_file() else 0)
                for p in (home / rel, (home / rel).with_name(rel.name + ".part"))
            ),
        )
        for rel, info in items
    )
    required += 700_000_000 if first else 50_000_000
    if shutil.disk_usage(home).free < required:
        raise RuntimeError(
            f"用户目录空间不足，还需至少 {required / 1e9:.1f} GB 可用空间。请腾出空间后重新双击。"
        )


def setup(home, key, offline=False):
    home.mkdir(parents=True, exist_ok=True)
    private = (
        home / ("py-" + key + "-" + load("runtime")[key]["sha256"][:12]) / "python"
    )
    if Path(sys.prefix).resolve() != private.resolve() or sys.version_info[:2] != (
        3,
        12,
    ):
        raise RuntimeError("没有使用随包解释器，已停止。请双击系统对应的启动文件。")
    os.environ.update(PORTABLE_ENV)
    source = ROOT / "离线资源"
    offline = offline or (source / "只用离线.txt").is_file()
    marker = private / ".studio-ready"
    stamp = hashlib.sha256(
        (sha(HERE / (key + ".json")) + sha(HERE / "models.json") + sys.version).encode()
    ).hexdigest()
    first = not marker.is_file() or marker.read_text(encoding="ascii") != stamp
    print(
        "字幕校对 · 传媒版  |  " + key + "  |  " + ("仅离线" if offline else "本机识别")
    )
    print(
        "仅下载软件与模型。不会上传素材。首次约需 2.2 GB 网络流量，下载中断可再次双击。"
    )
    print("本机资源目录", home)
    check_space(home, key, first)
    print("[1/3] 准备独立运行环境。首次验证组件时可能需要一两分钟。")
    if first:
        install(home, key, source, offline)
    else:
        print("  复用已安装的依赖")
    try:
        run_py(HERE / "app.py", "_smoke")
    except subprocess.CalledProcessError:
        if first:
            raise
        print("  依赖检查失败，从已校验的缓存修复")
        marker.unlink(missing_ok=True)
        install(home, key, source, offline)
        run_py(HERE / "app.py", "_smoke")
        first = True
    print("[2/3] 核对两套模型。大文件校验可能需要几秒钟")
    changed = any(
        not (home / r).is_file() or (home / r).stat().st_size != meta["size"]
        for r, meta in model_items()
    )
    fetch_models(home, source, offline)
    print("[3/3] 验证本机识别能力")
    if first or changed:
        for model in load("models"):
            run_py(HERE / "app.py", "_smoke", home / "models" / model)
        marker.write_text(stamp, encoding="ascii")
    else:
        print("  两套模型已校验，沿用首次推理测试结果。")


def offline_copy(home, key, dest, all_systems=False, offline=False):
    if dest.exists():
        raise ValueError("离线资源目录已存在，请另选新目录。")
    entries = list(model_items())
    keys = list(load("runtime")) if all_systems else [key]
    for system in keys:
        fetch_wheels(
            home,
            system,
            ROOT / "离线资源",
            offline or (ROOT / "离线资源/只用离线.txt").is_file(),
        )
        entries.extend(wheel_items(system))
    if not all(valid(home / p, m) for p, m in entries):
        raise ValueError("缓存不完整，无法生成离线包。请先恢复所需文件。")
    dest.mkdir(parents=True)
    for rel, info in entries:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(home / rel, target)
        if not valid(target, info):
            raise ValueError("复制后校验失败，请检查目标存储设备。")
    (dest / "只用离线.txt").write_text(
        "适用平台 " + "、".join(keys) + "。仅含模型和安装依赖，不含用户素材。",
        encoding="utf-8",
    )
    print("离线包已验证", dest)


def route(home, argv):
    if len(argv) < 2 or argv[0] not in TOOLS:
        raise ValueError("请指定随包工具，例如 run studio demo --out 练习")
    tool, *args = argv
    if tool == "studio" and args[0] in ("listen", "retry"):
        secondary = str(home / "models/large-v3-turbo")

        def given(k):
            return any(a == k or a.startswith(k + "=") for a in args)

        if args[0] == "listen":
            if not given("--model"):
                args.extend(["--model", str(home / "models/small")])
            if (
                not given("--check-model")
                and "--single" not in args
                and "mlx" not in args
                and "--backend=mlx" not in args
            ):
                args.extend(["--check-model", secondary])
        elif not given("--model"):
            args.extend(["--model", secondary])
    return [
        sys.executable,
        "-E",
        "-s",
        "-X",
        "utf8",
        "-u",
        str(ROOT / "tools" / (tool + ".py")),
        *args,
    ]


def command(home, argv):
    subprocess.run(route(home, argv), check=True, cwd=ROOT)


def welcome(home, key, open_page):
    inbox = ROOT / "待转写"
    inbox.mkdir(exist_ok=True)
    files = [
        p
        for p in inbox.iterdir()
        if p.suffix.lower() in EXT
        and p.is_file()
        and not p.name.startswith(".")
        and not p.is_symlink()
    ]
    result = None
    notice = "把一份音视频放进「待转写」，再次双击启动文件即可开始本机双听。"
    if len(files) == 1:
        media = files[0]
        result = ROOT / "本机转写" / sha(media)[:16]
        print("正在本机转写", media.name, "。请保留这个窗口，原件不会改动。")
        command(home, ["studio", "listen", str(media), "--out", str(result)])
        notice = (
            "两遍识别已完成。请交给 Agent 查看差异并做试排，自动识别稿不能直接上屏。"
        )
    elif len(files) > 1:
        notice = "「待转写」内有多份媒体，未自动处理。请只保留本次需要的一份后再双击。"
    ready = ROOT / "启动完成.html"
    page = (HERE / "welcome.html").read_text(encoding="utf-8")
    resultlink = (
        ""
        if not result
        else f'<a class="action" href="{result.relative_to(ROOT).as_posix()}/dual/先核对.txt">查看本片分歧</a>'
    )
    page = (
        page.replace("{{key}}", key)
        .replace("{{notice}}", html.escape(notice))
        .replace("{{result}}", resultlink)
    )
    page = page.replace(
        "{{entry}}",
        "双击启动-Windows.cmd" if key.startswith("win") else "双击启动-Mac.command",
    )
    page = page.replace(
        "{{handoff}}",
        f"请复用「{result.relative_to(ROOT).as_posix()}」里的本次双听记录。"
        if result
        else "尚未自动转写，请先确认本片要用的文件。",
    )
    ready.write_text(page, encoding="utf-8")
    print("已就绪。", notice, "\n若浏览器未自动显示，请双击", ready.name)
    if open_page:
        webbrowser.open(ready.resolve().as_uri())


def main(argv):
    if argv[0] == "_smoke":
        smoke(Path(argv[1]) if len(argv) > 1 else None)
        return
    key, base, *args = argv
    home = Path(base).resolve()
    home.mkdir(parents=True, exist_ok=True)
    offline = False
    open_page = True
    while args and args[0] in ("--offline", "--no-open"):
        opt = args.pop(0)
        if opt == "--offline":
            offline = True
        else:
            open_page = False
    with locked(home):
        setup(home, key, offline)
        if not args:
            welcome(home, key, open_page)
        elif args == ["run", "studio", "doctor"]:
            print("随包环境与模型检查完成。")
        elif args[0] == "run":
            command(home, args[1:])
        elif args[0] in ("export", "export-all") and len(args) == 2:
            offline_copy(
                home, key, Path(args[1]).resolve(), args[0] == "export-all", offline
            )
        else:
            raise ValueError("直接双击即可启动，技术参数请查阅传媒版操作手册。")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        sys.exit("\n已暂停，重新双击可以继续。")
    except subprocess.CalledProcessError as exc:
        sys.exit(
            f"步骤未完成（退出码 {exc.returncode}）。请查看上方提示，检查系统版本、空间和企业安全策略后重试。"
        )
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as exc:
        sys.exit("未完成。" + str(exc))
