"""Local, resumable independent recognition. No transcript or prompt is fed back."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from speech import speech_regions
from subtitles import load, save


def sha(path):
    with Path(path).open("rb") as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(2**20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decode(path):
    from faster_whisper.audio import decode_audio

    return decode_audio(str(path), sampling_rate=16000)


def regions(audio):
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    chunks = get_speech_timestamps(
        audio,
        VadOptions(
            min_silence_duration_ms=650, speech_pad_ms=250, max_speech_duration_s=25
        ),
    )
    return [[round(a / 16), round(b / 16)] for a, b in speech_regions(chunks)]


def model_id(name, backend):
    path = Path(name)
    if path.is_dir():
        weights = sorted(
            p for p in path.iterdir() if p.suffix in (".bin", ".npz", ".safetensors")
        )
        if not weights:
            raise ValueError("模型目录中没有权重文件")
        return (
            "weights:"
            + hashlib.sha256("".join(sha(w) for w in weights).encode()).hexdigest()
        )
    if backend == "mlx":
        if name != "mlx-community/whisper-large-v3-turbo-q4":
            raise ValueError("请指定 MLX 多语模型的本机目录，或使用默认 MLX 模型")
        return name
    if name not in ("tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"):
        raise ValueError("请使用多语模型名或本机模型目录")
    return name


def recognizer(name, backend):
    if backend == "mlx":
        from mlx_whisper import transcribe

        def run(x, lang):
            d = transcribe(
                x,
                path_or_hf_repo=name,
                language=lang,
                task="transcribe",
                temperature=0.0,
                condition_on_previous_text=False,
                word_timestamps=True,
                verbose=None,
            )
            return d["language"], d["segments"]
    else:
        from faster_whisper import WhisperModel

        engine = WhisperModel(name, device="cpu", compute_type="int8")

        def run(x, lang):
            seq, info = engine.transcribe(
                x,
                language=lang,
                task="transcribe",
                vad_filter=False,
                word_timestamps=True,
                condition_on_previous_text=False,
            )
            return info.language, [
                {
                    "start": s.start,
                    "end": s.end,
                    "text": s.text,
                    "avg_logprob": s.avg_logprob,
                    "words": [vars(w) for w in s.words or []],
                }
                for s in seq
            ]

    return run


def window(run, audio, lo, hi, lang=None, gain=False):
    x = audio[lo * 16 : hi * 16]
    if gain:
        x = x.copy()
        x *= min(25, 0.85 / max(float(abs(x).max()), 0.001))
    language, segments = run(x, lang)

    def ms(t):
        return max(lo, min(hi, lo + round(t * 1000)))

    result = []
    for s in segments:
        if not s["text"].strip():
            continue
        words = [
            [
                ms(w["start"]),
                ms(w["end"]),
                w["word"],
                round(float(w.get("probability", 1)), 3),
            ]
            for w in s.get("words", [])
        ]
        result.append(
            {
                "start": ms(s["start"]),
                "end": ms(s["end"]),
                "text": s["text"].strip(),
                "words": words,
                "low": s.get("avg_logprob", 0) < -0.8,
            }
        )
    return {"lang": language, "segments": result}


def recognize(media, out, name, backend="cpu", pad=0):
    media = Path(media)
    out = Path(out)
    if not media.is_file():
        raise ValueError("找不到音视频")
    identity = {
        "schema": 1,
        "media": sha(media),
        "backend": backend,
        "model": model_id(name, backend),
        "pad": pad,
    }
    out.mkdir(parents=True, exist_ok=True)
    flag = out / "identity.json"
    if flag.exists():
        if identity != load(flag):
            raise ValueError("媒体、模型或参数已改变，请换一个工作目录")
    else:
        if any(out.iterdir()):
            raise ValueError("未知工作目录，请使用新目录")
        save(flag, identity)
    if (out / "pass.json").exists():
        cached = load(out / "pass.json")
        if any(cached.get(k) != v for k, v in identity.items()) or not cached.get(
            "windows"
        ):
            raise ValueError("分段汇总与本次识别不符，请另用工作目录")
        return cached
    audio = decode(media)
    length = len(audio) // 16
    cuts = regions(audio)
    if not cuts:
        raise ValueError("未检测到语音，请检查音轨")
    run = None
    records = []
    for i, (a, b) in enumerate(cuts):
        p = out / f"part-{i + 1:05d}.json"
        if p.exists():
            obj = load(p)
            if [obj["a"], obj["b"]] != [a, b]:
                raise ValueError("语音边界有变化，请使用新工作目录")
        else:
            if run is None:
                run = recognizer(name, backend)
            obj = dict(
                a=a, b=b, **window(run, audio, max(0, a - pad), min(length, b + pad))
            )
            tmp = p.with_suffix(".part")
            tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
            tmp.replace(p)
            print(
                f"{backend} {i + 1}/{len(cuts)} · {a / 1000:.1f}–{b / 1000:.1f} 秒",
                flush=True,
            )
        records.append(obj)
    data = dict(identity, duration=length, windows=records)
    tmp = out / "pass.part"
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out / "pass.json")
    return data


def retry(media, identity, model, points, out):
    """Rerun a potential interjection three times. Do not vote on identical models."""
    if (
        sha(media) != identity["media"]
        or model_id(model, identity["backend"]) != identity["model"]
    ):
        raise ValueError("换窗复核必须使用本轮音轨和对应模型")
    if not points:
        raise ValueError("没有可复核的位置")
    audio = decode(media)
    run = recognizer(model, identity["backend"])
    results = []
    for point in points:
        a, b = point["start"], point["end"]
        if not 0 <= a <= b <= len(audio) // 16 or b - a > 20000:
            raise ValueError("片段越界或超过20秒")
        takes = []
        for left, right in [(2000, 2800), (650, 1000), (320, 500)]:
            lo = max(0, a - left)
            hi = min(len(audio) // 16, b + right)
            d = window(run, audio, lo, hi, point.get("lang"), True)
            takes.append(
                {
                    "start": lo,
                    "end": hi,
                    "text": " ".join(s["text"] for s in d["segments"]),
                }
            )
        results.append(dict(point, takes=takes))
        print("已核对", a, b, flush=True)
    save(
        out, {"media": identity["media"], "model": identity["model"], "items": results}
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("media", type=Path)
    p.add_argument("--model", required=True)
    p.add_argument("--backend", choices=("cpu", "mlx"), default="cpu")
    p.add_argument("--pad", type=int, choices=(0, 650), default=0)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    try:
        recognize(args.media, args.out, args.model, args.backend, args.pad)
    except (
        OSError,
        ImportError,
        RuntimeError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        subprocess.SubprocessError,
    ) as e:
        sys.exit(f"本机识别中止。保留分段，修复后用同一命令继续。{e}")
