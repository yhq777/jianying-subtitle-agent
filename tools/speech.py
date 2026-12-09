"""Transcribe locally by default. Cloud use is a separate, explicit opt-in."""

import argparse
import base64
import io
import json
import os
import re
import subprocess
import urllib.request
import wave
from pathlib import Path

from subtitles import save, stamp, validate, write_srt


def speech_regions(chunks, sample_rate=16000):
    """Keep real time across pauses; never concatenate distant speakers."""
    pending = None
    for c in chunks:
        a, b = c["start"], c["end"]
        if pending is None:
            pending = (a, b)
        elif a - pending[1] < sample_rate * 1.1 and b - pending[0] <= sample_rate * 27:
            pending = (pending[0], b)
        else:
            yield pending
            pending = (a, b)
    if pending:
        yield pending


def local(path, model):
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    engine = WhisperModel(model, device="cpu", compute_type="int8")
    audio = decode_audio(str(path), sampling_rate=16000)
    windows = get_speech_timestamps(
        audio,
        VadOptions(
            min_silence_duration_ms=650, speech_pad_ms=250, max_speech_duration_s=25
        ),
    )
    prev_language = None
    for a, b in speech_regions(windows):
        segments, info = engine.transcribe(
            audio[a:b],
            task="transcribe",
            vad_filter=False,
            word_timestamps=True,
            condition_on_previous_text=False,
        )
        offset = round(a / 16)

        def timed(t, b=b, offset=offset):
            return min(round(b / 16), offset + round(t * 1000))

        found = False
        for s in segments:
            if not s.text.strip():
                continue
            words = [[timed(w.start), timed(w.end), w.word] for w in s.words or []]
            flags = []
            if not found and prev_language and prev_language != info.language:
                flags.append("识别语种切换，核对接缝与专名")
            found = True
            if s.avg_logprob < -0.8 or any(w.probability < 0.35 for w in s.words or []):
                flags.append("识别把握低，需回听")
            yield timed(s.start), timed(s.end), s.text.strip(), words, flags
        if not found:
            raise ValueError(
                f"{stamp(offset)} 附近检测到语音但未返回文字，请单独复听或改用另一模型。"
            )
        prev_language = info.language


def parts(pcm):
    # 16 kHz mono signed int16. Seek a quiet 100 ms window before each cut.
    import array
    import sys

    a = array.array("h", pcm)
    if sys.byteorder != "little":
        a.byteswap()
    start = 0
    while start < len(a):
        end = min(len(a), start + 16000 * 55)
        if end < len(a):
            end = (
                min(
                    range(end - 16000 * 6, end, 1600),
                    key=lambda k: sum(abs(x) for x in a[k : k + 1600]),
                )
                + 800
            )
        buf = io.BytesIO()
        with wave.open(buf, "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", ""))
            f.writeframes(pcm[start * 2 : end * 2])
        yield start // 16, buf.getvalue()
        start = end


def parse_cloud(out, offset):
    sentences = out.get("sentences") or [out.get("sentence", {})]
    if not out.get("text", "").strip() and not any(
        s.get("text", "").strip() for s in sentences
    ):
        return
    for s in sentences:
        if not s.get("text", "").strip():
            if out.get("text", "").strip() or not s:
                raise ValueError("识别结果缺少句子时间，未猜测时间码")
            continue
        if s.get("sentence_end") is False:
            raise ValueError("识别结果尚未完成")
        words = [
            [
                offset + w["begin_time"],
                offset + w["end_time"],
                w["text"] + w.get("punctuation", ""),
            ]
            for w in s.get("words", [])
        ]
        group = []
        for i, w in enumerate(words):
            group.append(w)
            if (
                re.search(r"[。！？!?.,，；;]$", w[2])
                and w[1] - group[0][0] >= 1200
                or i + 1 == len(words)
                or w[1] - group[0][0] >= 6800
                or words[i + 1][0] - w[1] >= 500
            ):
                yield group[0][0], w[1], "".join(x[2] for x in group).strip(), group, []
                group = []
        if not words:
            yield (
                offset + s["begin_time"],
                offset + s["end_time"],
                s["text"].strip(),
                [],
                ["仅句级时间"],
            )


def cloud(path):
    import imageio_ffmpeg

    space = os.environ.get("BAILIAN_WORKSPACE_ID", "")
    key = os.environ.get("DASHSCOPE_API_KEY", "")
    if not key or not re.fullmatch("[a-zA-Z0-9-]+", space):
        raise ValueError(
            "请在本机配置北京地域的 BAILIAN_WORKSPACE_ID 与 DASHSCOPE_API_KEY"
        )
    url = f"https://{space}.cn-beijing.maas.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
    # Do not send file names, video frames or a public media URL.
    pcm = subprocess.check_output(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-nostdin",
            "-i",
            str(path.resolve()),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-",
        ]
    )
    for t, data in parts(pcm):
        audio = {
            "type": "input_audio",
            "input_audio": {
                "data": "data:audio/wav;base64," + base64.b64encode(data).decode()
            },
        }
        payload = {
            "model": "fun-asr-flash-2026-06-15",
            "input": {"messages": [{"role": "user", "content": [audio]}]},
            "parameters": {"format": "wav", "sample_rate": "16000"},
        }
        req = urllib.request.Request(
            url,
            json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Authorization": "Bearer " + key},
        )
        with urllib.request.urlopen(req, timeout=150) as r:
            out = json.load(r)["output"]
        items = list(parse_cloud(out, t))
        if t and items:
            items[0][4].append("云识别分块接缝，检查漏字或重复")
        yield from items


def transcribe(args):
    dest = Path(args.out)
    if dest.exists():
        raise ValueError("输出目录已存在，请换一个新目录")
    if not args.file.is_file():
        raise ValueError("找不到本机音视频")
    if args.engine == "local" and not (
        Path(args.model).is_dir()
        or args.model
        in ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo")
    ):
        raise ValueError("请用存在的多语模型目录或支持的多语模型名")
    if args.engine == "cloud" and not args.allow_audio_upload:
        raise ValueError(
            "未授权上传音频。确认允许阿里云北京识别后加 --allow-audio-upload"
        )
    if args.engine == "local" and args.allow_audio_upload:
        raise ValueError("本机识别无需上传参数")
    src = local(args.file, args.model) if args.engine == "local" else cloud(args.file)
    rows = []
    for start, end, text, words, flags in src:
        if not text:
            continue
        if rows and start < rows[-1]["end"]:
            start = rows[-1]["end"]
            flags.append("原始时间交叠，核对起点")
        rows.append(
            {
                "id": len(rows) + 1,
                "start": start,
                "end": end,
                "text": text,
                "words": words,
                "flags": flags,
            }
        )
    validate(rows)
    dest.mkdir(parents=True)
    save(dest / "source.json", rows)
    write_srt(dest / "source.srt", rows)
    print(f"{args.engine} · {len(rows)} 条原声 · {stamp(rows[-1]['end'])} · {dest}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("file", type=Path)
    p.add_argument("--engine", choices=["local", "cloud"], default="local")
    p.add_argument(
        "--model", default="small", help="本地多语言模型目录或 faster-whisper 模型名"
    )
    p.add_argument("--allow-audio-upload", action="store_true")
    p.add_argument("--out", required=True)
    try:
        transcribe(p.parse_args())
    except (ValueError, OSError, KeyError, RuntimeError, ImportError) as e:
        raise SystemExit(f"转写中止，未生成完整字幕。{e}")
