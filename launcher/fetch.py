"""Content-addressed downloads for the portable edition. No audio or account input."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CURL = (
    str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/curl.exe")
    if os.name == "nt"
    else "/usr/bin/curl"
)


def sha(p):
    with Path(p).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(name):
    return json.loads((HERE / (name + ".json")).read_text(encoding="utf-8"))


def valid(path, meta):
    return (
        path.is_file()
        and path.stat().st_size == meta["size"]
        and sha(path) == meta["sha256"]
    )


def urls(meta):
    if "path" in meta:
        return [
            base + "/packages/" + meta["path"]
            for base in (
                "https://pypi.tuna.tsinghua.edu.cn",
                "https://mirrors.aliyun.com/pypi",
                "https://files.pythonhosted.org",
            )
        ]
    name = meta["name"]
    repo = meta["repo"]
    mirror = meta.get("mirrorRepo", repo)
    return [
        f"https://modelscope.cn/{mirror}/resolve/master/{name}",
        f"https://hf-mirror.com/{mirror}/resolve/main/{name}",
        f"https://huggingface.co/{repo}/resolve/{meta['revision']}/{name}",
    ]


def transfer(url, partial, size, notify=print):
    # Let the OS handle the certificate trust store and TLS. Never use .curlrc or -k.
    cmd = [
        CURL,
        "-q",
        "--fail",
        "--location",
        "--silent",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--connect-timeout",
        "10",
        "--speed-limit",
        "1024",
        "--speed-time",
        "40",
        "--max-redirs",
        "8",
        "--max-filesize",
        str(size),
        "--output",
        str(partial),
    ]
    if partial.exists() and partial.stat().st_size:
        cmd += ["--continue-at", "-"]
    cmd.append(url)
    with subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as proc:
        try:
            while proc.poll() is None:
                try:
                    return proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    if size > 10_000_000:
                        n = partial.stat().st_size if partial.exists() else 0
                        notify(
                            f"  {n / 1e6:.1f} / {size / 1e6:.1f} MB  ({100 * n / size:.1f}%)"
                        )
            return proc.returncode
        except BaseException:
            proc.terminate()
            raise


def obtain(path, meta, local=None, offline=False, notify=print):
    path = Path(path)
    if valid(path, meta):
        return "缓存"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    if valid(tmp, meta):
        tmp.replace(path)
        return "续传"
    if local and local.is_file() and local.resolve() != path.resolve():
        if valid(local, meta):
            shutil.copyfile(local, tmp)
            if valid(tmp, meta):
                tmp.replace(path)
                return "离线包"
        if offline:
            raise ValueError(
                f"离线文件校验未通过，请从已验证的电脑重新复制 {local.name}"
            )
    if offline:
        raise ValueError("离线资源缺失或损坏，请补齐 " + str(path.name))
    problems = []
    for url in urls(meta):
        host = urlparse(url).hostname
        for attempt in range(2):
            if tmp.exists() and tmp.stat().st_size >= meta["size"]:
                tmp.unlink()
            resume = tmp.stat().st_size if tmp.exists() else 0
            if meta["size"] > 10_000_000:
                notify(f"  {host} · {path.name} · 从 {resume / 1e6:.1f} MB 继续")
            rc = transfer(url, tmp, meta["size"], notify)
            if valid(tmp, meta):
                tmp.replace(path)
                return host
            problems.append(f"{host} ({rc or '校验失败'})")
            if tmp.exists() and (tmp.stat().st_size >= meta["size"] or rc == 33):
                tmp.unlink()
                continue
            if rc in (6, 7, 22, 60) or attempt:
                break
            time.sleep(0.5)
    raise RuntimeError(
        f"{path.name} 未下载完成。已保留可续传的部分，请检查网络再双击，或复制离线资源。"
        + "、".join(problems)
    )


def model_items():
    for model, data in load("models").items():
        for name, info in data["files"].items():
            yield (
                Path("models") / model / name,
                dict(
                    info, name=name, **{k: v for k, v in data.items() if k != "files"}
                ),
            )


def wheel_items(key):
    return [(Path("wheels") / key / name, meta) for name, meta in load(key).items()]


def fetch_wheels(cache, key, source, offline, notify=print):
    entries = wheel_items(key)

    def fetch(pair):
        rel, meta = pair
        bundled = HERE / "python" / rel.name
        local = bundled if bundled.is_file() else source / rel
        return rel.name, obtain(cache / rel, meta, local, offline, notify)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for n, (name, via) in enumerate(pool.map(fetch, entries), 1):
            notify(f"  {n}/{len(entries)} · {name.split('-')[0]} · {via}")
    return [cache / path for path, _ in entries]


def fetch_models(cache, source, offline, notify=print):
    for rel, meta in model_items():
        via = obtain(cache / rel, meta, source / rel, offline, notify)
        notify(f"  {rel.parent.name} / {rel.name} · {via}")
