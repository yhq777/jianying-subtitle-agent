"""Build two user bundles from an allowlist, never package a working directory."""

import argparse
import hashlib
import io
import json
import shutil
import urllib.request
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from tools.render_ui import build as render_ui

ROOT = Path(__file__).resolve().parent
COMMON = [
    "LICENSE",
    "README.md",
    "docs/命令行.md",
    "docs/cover.svg",
    "launcher/NOTICE.md",
    "requirements.txt",
    "review.html",
    "compare.html",
    "requirements-mlx.txt",
    "传媒版操作.md",
    "examples/studio-profile.json",
    "examples/sample-items.json",
    "examples/rest-items.json",
    "tools/listen.py",
    "tools/evidence.py",
    "tools/studio.py",
    "tools/pages.py",
    "examples/source.srt",
    "examples/old.srt",
    "examples/profile.json",
    "examples/demo.json",
    "tools/speech.py",
    "tools/subtitles.py",
    "tools/workflow.py",
    "tools/deliver.py",
]


LAUNCHER = ["双击启动-Mac.command", "双击启动-Windows.cmd"] + [
    "launcher/" + x
    for x in (
        "app.py",
        "fetch.py",
        "runtime.json",
        "models.json",
        "mac-arm64.json",
        "mac-x64.json",
        "win-x64.json",
        "welcome.html",
    )
]


def digest(path):
    with path.open("rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def portable_files(directory):
    runtimes = json.loads((ROOT / "launcher/runtime.json").read_text(encoding="utf-8"))
    wheels = json.loads((ROOT / "launcher/mac-arm64.json").read_text(encoding="utf-8"))
    entries = {key + ".tar.gz": value for key, value in runtimes.items()}
    for name, info in wheels.items():
        if name.startswith("filelock-"):
            entries[name] = dict(
                info, url="https://files.pythonhosted.org/packages/" + info["path"]
            )
    directory.mkdir(parents=True, exist_ok=True)
    for name, meta in entries.items():
        f = directory / name
        if not f.exists():
            tmp = f.with_suffix(".part")
            with (
                urllib.request.urlopen(meta["url"], timeout=90) as source,
                tmp.open("wb") as target,
            ):
                shutil.copyfileobj(source, target)
            if digest(tmp) != meta["sha256"]:
                raise ValueError("下载校验失败 " + name)
            tmp.replace(f)
        if f.is_symlink() or digest(f) != meta["sha256"]:
            raise ValueError("运行文件校验失败 " + name)
        yield f


def build(runtime_dir=None):
    render_ui(check=True)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for name, extra in [
        ("subtitle-studio", ["先读我.html", *LAUNCHER]),
        ("subtitle-pro", ["package.json", "package-lock.json"]),
    ]:
        inner = io.BytesIO()
        definition = "skills/" + name + "/SKILL.md"
        with ZipFile(inner, "w", ZIP_DEFLATED) as arc:
            arc.write(ROOT / definition, name + "/SKILL.md")
        with ZipFile(dist / (name + ".zip"), "w", ZIP_DEFLATED) as arc:
            for f in [*COMMON, definition, *extra]:
                path = ROOT / f
                if path.is_symlink() or ROOT not in path.resolve().parents:
                    raise ValueError(f)
                arc.write(path, name + "/" + f)
            if name == "subtitle-studio":
                for runtime in portable_files(runtime_dir or ROOT / ".runtimes"):
                    arc.write(
                        runtime,
                        name + "/launcher/python/" + runtime.name,
                        compress_type=ZIP_STORED,
                    )
                arc.writestr(name + "/待转写/", "")
                arc.writestr(name + "/素材/", "")
            arc.writestr(name + "/" + name + ".zip", inner.getvalue())
        print(name + ".zip")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-dir", type=Path)
    build(parser.parse_args().runtime_dir)
