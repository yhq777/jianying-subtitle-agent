"""Build a private, self-contained listening page. Previews include selected clips only."""

import base64
import json
import statistics
import subprocess
from pathlib import Path

from listen import sha
from subtitles import put, read

ROOT = Path(__file__).resolve().parents[1]


def js(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )


def soundtrack(media, rows=None):
    import imageio_ffmpeg

    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin"]
    timeline = []
    if rows is not None:
        groups = []
        for r in rows:
            if not groups or r["start"] > groups[-1][1]:
                groups.append([r["start"], r["end"]])
            else:
                groups[-1][1] = r["end"]
        offset = 0
        for a, b in groups:
            cmd += [
                "-ss",
                str(a / 1000),
                "-t",
                str((b - a) / 1000),
                "-i",
                str(Path(media).resolve()),
            ]
            timeline.append({"a": a, "b": b, "offset": offset})
            offset += b - a
        cmd += [
            "-filter_complex",
            "".join(f"[{i}:a:0]" for i in range(len(groups)))
            + f"concat=n={len(groups)}:v=0:a=1[mix]",
            "-map",
            "[mix]",
        ]
    else:
        cmd += ["-i", str(Path(media).resolve()), "-map", "0:a:0"]
    buf = subprocess.check_output(
        cmd
        + [
            "-vn",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "64k",
            "-f",
            "mp3",
            "pipe:1",
        ]
    )
    if len(buf) < 200:
        raise ValueError("没有可播放音轨")
    return {"data": base64.b64encode(buf).decode("ascii"), "timeline": timeline}


def review(doc, path, media=None):
    page = (ROOT / "review.html").read_text(encoding="utf-8")
    marker = '<script id="seed" type="application/json">'
    head, _, tail = page.partition(marker)
    if (
        not head
        or "</script>" not in tail
        or head.count("练习示例") != 1
        or page.count(marker) != 1
        or page.count('<script id="audioData" type="application/json">{}</script>') != 1
    ):
        raise ValueError("校对页模板的数据或音频位置不正确")
    audio = {}
    if media:
        digest = sha(media)
        if doc.get("mediaHash", digest) != digest:
            raise ValueError("回听文件与识别时的素材不一致")
        audio = soundtrack(media, doc["rows"] if doc.get("phase") == "试排" else None)
        audio["key"] = doc["audioKey"]
    page = (
        head.replace("练习示例", "重开随附稿")
        + marker
        + js(doc)
        + "</script>"
        + tail.split("</script>", 1)[1]
    )
    page = page.replace(
        '<script id="audioData" type="application/json">{}</script>',
        f'<script id="audioData" type="application/json">{js(audio)}</script>',
        1,
    )
    put(path, page)


def summary(rows):
    times = [(r["end"] - r["start"]) / 1000 for r in rows]
    counts = [len(r["text"].replace("\n", "")) for r in rows]
    widths = [max(map(len, r["text"].splitlines())) for r in rows]
    speeds = [n / d for n, d in zip(counts, times)]
    return {
        "条数": len(rows),
        "最长单行": max(widths),
        "多行条数": sum("\n" in r["text"] for r in rows),
        "停留中位数（秒）": round(statistics.median(times), 2),
        "不足1.5秒": sum(t < 1.5 for t in times),
        "读速中位数": round(statistics.median(speeds), 2),
        "最快读速": round(max(speeds), 2),
        "超过9字符/秒": sum(t > 9 for t in speeds),
    }


def compare(old, new, media, out, manifest):
    # Verify before opening any previous version.
    lock = json.loads(Path(manifest).read_text(encoding="utf-8"))
    if lock["files"].get(new.name) != sha(new) or lock["media"] != sha(media):
        raise ValueError("独立稿或音轨与锁定清单不符，未打开旧稿")
    before, after = read(old), read(new)
    data = {
        "rows": [before, after],
        "stats": [summary(before), summary(after)],
        "names": [old.name, new.name],
        "sound": soundtrack(media)["data"],
    }
    page = (ROOT / "compare.html").read_text(encoding="utf-8")
    marker = '<script id="versions" type="application/json">null</script>'
    if page.count(marker) != 1:
        raise ValueError("对照页模板缺少唯一的数据位置")
    put(
        out,
        page.replace(
            marker,
            '<script id="versions" type="application/json">' + js(data) + "</script>",
            1,
        ),
    )


def sample_video(doc, media, path, track=None):
    """Create a shareable audio-only sample with captions on a dark background."""
    import platform
    import tempfile

    import imageio_ffmpeg
    from subtitles import write_srt

    if not media or doc.get("phase") != "试排":
        raise ValueError("样片视频需要试排稿和本机音视频")
    track = track or next((x for x in doc["tracks"] if x != "source"), "source")
    if track not in doc["tracks"]:
        raise ValueError("未选该轨道")
    keys = (
        (["en", "zh"] if doc["profile"].get("order") == "en-zh" else ["zh", "en"])
        if track == "bi"
        else [track]
    )
    sound = soundtrack(media, doc["rows"])
    captions = []
    for r in doc["rows"]:
        g = next(g for g in sound["timeline"] if g["a"] <= r["start"] < g["b"])
        delta = g["offset"] - g["a"]
        captions.append(
            {
                "id": len(captions) + 1,
                "start": r["start"] + delta,
                "end": r["end"] + delta,
                "text": "\n".join(r[k] for k in keys),
            }
        )
    font = {"Darwin": "Hiragino Sans GB", "Windows": "Microsoft YaHei"}.get(
        platform.system(), "Noto Sans CJK SC"
    )
    path = Path(path).resolve()
    if path.exists():
        raise ValueError("视频文件已存在")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        dest = Path(tmp)
        write_srt(dest / "trial.srt", captions)
        (dest / "audio.mp3").write_bytes(base64.b64decode(sound["data"]))
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-nostdin",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=0x102b35:s=1280x720:r=25",
                "-i",
                "audio.mp3",
                "-vf",
                f"subtitles=trial.srt:force_style='FontName={font},FontSize=19,Alignment=2,MarginV=44,Outline=1'",
                "-t",
                str(captions[-1]["end"] / 1000),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                "video.mp4",
            ],
            check=True,
            cwd=tmp,
        )
        (dest / "video.mp4").rename(path)
