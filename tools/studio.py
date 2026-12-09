"""Agent-operated studio workflow. Commands never submit media or text to an API."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from deliver import deliver
from evidence import analyze, candidates, check_terms, describe
from listen import recognize, retry, sha
from pages import compare, review, sample_video, summary
from subtitles import load, put, read, save, write_srt
from workflow import audit, languages, new


def doctor(args):
    """Offline preflight only. Reading the local cache does not fetch weights."""
    import importlib.util
    import platform
    import shutil

    print(
        "Python",
        platform.python_version(),
        platform.system(),
        platform.machine(),
        "当前盘可用空间",
        round(shutil.disk_usage(".").free / 2**30, 1),
        "GiB",
    )
    modules = ["faster_whisper", "imageio_ffmpeg", "av", "huggingface_hub"]
    if args.backend == "mlx":
        modules += ["mlx_whisper"]
    missing = [x for x in modules if importlib.util.find_spec(x) is None]
    if missing:
        raise ValueError(
            "缺少 "
            + ", ".join(missing)
            + "。请在项目虚拟环境安装 "
            + ("requirements-mlx.txt" if args.backend == "mlx" else "requirements.txt")
        )
    import imageio_ffmpeg
    from faster_whisper.utils import _MODELS
    from huggingface_hub import try_to_load_from_cache

    print("FFmpeg", imageio_ffmpeg.get_ffmpeg_version())
    models = [
        (_MODELS["small"], "model.bin"),
        ("mlx-community/whisper-large-v3-turbo-q4", "weights.npz")
        if args.backend == "mlx"
        else (_MODELS["large-v3-turbo"], "model.bin"),
    ]
    for repo, filename in models:
        cached = try_to_load_from_cache(repo, filename)
        if (
            args.backend == "mlx"
            and filename.endswith("npz")
            and not isinstance(cached, str)
        ):
            cached = try_to_load_from_cache(repo, "weights.safetensors")
        print(
            repo,
            "找到默认权重缓存"
            if isinstance(cached, str)
            else "没有找到默认权重，首次运行需下载或提供本机目录",
        )
    print("仅检查本机环境和默认缓存，未下载、加载或识别模型。")


def listen(args):
    root = args.out
    first = recognize(args.media, root / "primary", args.model)
    other = None
    if not args.single:
        model = args.check_model or (
            "mlx-community/whisper-large-v3-turbo-q4"
            if args.backend == "mlx"
            else "large-v3-turbo"
        )
        if model == args.model:
            raise ValueError("请选择不同的主模型和复核模型")
        other = recognize(args.media, root / "secondary", model, args.backend, 650)
    target = root / ("single" if args.single else "dual")
    if (target / "complete.json").exists():
        saved = load(target / "complete.json")
        if (
            saved.get("media") != first["media"]
            or saved.get("models") != [d["model"] for d in (first, other) if d]
            or saved.get("sourceHash") != sha(target / "source.json")
        ):
            raise ValueError("结果与识别记录不匹配，请使用新的录音目录")
        print("已完成，沿用同一轮结果", target)
        return
    rows, events, gaps = analyze(first, other)
    meta = {
        "backends": [d["backend"] for d in (first, other) if d],
        "media": first["media"],
        "duration": first["duration"],
        "models": [d["model"] for d in (first, other) if d],
        "gaps": gaps,
    }
    # Stage the result atomically so an interrupted write never looks complete.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        dest = Path(tmp) / "data"
        save(dest / "source.json", rows)
        write_srt(dest / "source.srt", rows)
        save(dest / "候选专名.json", candidates(rows))
        save(dest / "差异.json", events)
        save(dest / "漏段.json", gaps)
        put(
            dest / "先核对.txt",
            (
                "单模型，未交叉复核。"
                if args.single
                else "已用两套本机模型。差异只供核听，无需逐字照抄。"
            )
            + f"\n共 {len(rows)} 条，{len(gaps)} 个窗口待补查。\n"
            + describe([x for x in events if x["kind"] != "词语差异"]),
        )
        meta["sourceHash"] = sha(dest / "source.json")
        save(dest / "complete.json", meta)
        dest.rename(target)
    print("已完成", target, meta["models"])


def recheck(args):
    folder = args.recording
    identity = load(folder / "secondary/pass.json")
    events = load(folder / "dual/差异.json")
    chosen = []
    if args.points:
        chosen = load(args.points)
    else:
        priority = {"正反义": 1, "疑似插话或漏句": 2, "数字": 3, "专名分歧": 4}
        if args.limit < 1:
            raise ValueError("复核数量至少为 1")

        def rank(x):
            one = (
                x["kind"] == "疑似插话或漏句"
                and not x["primary"]
                and x["end"] - x["start"] <= 1800
            )
            burst = x.get("burst") and len(x["secondary"]) > len(x["primary"])
            flip = {x["primary"].lower(), x["secondary"].lower()} in (
                {"now", "not"},
                {"no", "now"},
                {"can", "can't"},
                {"can", "cannot"},
            )
            if flip:
                return (
                    -4
                    if "not" in (x["primary"].lower(), x["secondary"].lower())
                    else -3,
                    0,
                    x["start"],
                )
            score = (
                -2
                if burst and x["end"] - x["start"] <= 2200
                else -1
                if burst
                else 0
                if one
                else priority.get(x["kind"], 5)
            )
            return (score, -x.get("extra", 0), x["start"])

        # Reserve slots for conflicting polarity, figures and names even in a noisy panel.
        ordered = sorted(events, key=rank)
        heads = [
            next(
                (
                    x
                    for x in ordered
                    if x["kind"] == k and x["end"] - x["start"] <= 20000
                ),
                None,
            )
            for k in ("疑似插话或漏句", "正反义", "数字", "专名分歧")
        ]
        for e in [x for x in heads if x] + ordered:
            if e["kind"] not in priority or e["end"] - e["start"] > 20000:
                continue
            if any(
                abs(e["start"] - x["start"]) < 800 and e["kind"] == x["kind"]
                for x in chosen
            ):
                continue
            chosen.append(e)
            if len(chosen) >= args.limit:
                break
    model = args.model or identity["model"]
    if model.startswith("weights:"):
        raise ValueError("复核使用的是本机模型目录，请用 --model 再指定该目录")
    retry(args.media, identity, model, chosen, args.out)


def prepare(args):
    source = read(args.source)
    marker = args.source.parent / "complete.json"
    meta = None
    if marker.is_file() and args.source.name == "source.json":
        meta = load(marker)
        if meta.get("sourceHash") and meta["sourceHash"] != sha(args.source):
            raise ValueError("识别原件被更改，请另用 --cuts 重切")
    if args.takes and meta is None:
        raise ValueError("换窗证据需与本机识别的 source.json 配套")
    if args.takes:
        for p in args.takes:
            report = load(p)
            if (
                len(meta["models"]) != 2
                or report["model"] != meta["models"][1]
                or report["media"] != meta["media"]
            ):
                raise ValueError("换窗录音和原声不一致")
            for item in report["items"]:
                mid = (item["start"] + item["end"]) / 2
                r = min(source, key=lambda s: max(s["start"] - mid, mid - s["end"], 0))
                evt = next(
                    (
                        e
                        for e in r.get("evidence", [])
                        if (e["start"], e["end"]) == (item["start"], item["end"])
                    ),
                    None,
                )
                if evt is None:
                    evt = {
                        "start": item["start"],
                        "end": item["end"],
                        "kind": "人工选段",
                        "primary": "",
                        "secondary": "",
                    }
                    r.setdefault("evidence", []).append(evt)
                evt["takes"] = item["takes"]
                r.setdefault("flags", []).append("换窗复核，请确认原意")
    args.source_rows = source
    args.recognition = meta
    new(args)


def fill(args):
    doc = load(args.input)
    if doc.get("phase") not in ("试排", "全片"):
        raise ValueError("请用试排或确认后的全片文件")
    by_id = {r["id"]: r for r in doc["rows"]}
    seen = set()
    for path in args.items:
        data = load(path)
        items = data["items"] if isinstance(data, dict) else data
        for item in items:
            i = item["id"]
            if i in seen or i not in by_id:
                raise ValueError(f"编号重复或不属于当前阶段 {i}")
            seen.add(i)
            row = by_id[i]
            if row.get("sampleApproved") or row["done"]:
                raise ValueError(f"不能覆盖已确认的第 {i} 条")
            audit(doc, [dict({"risk": "", "why": ""}, **item)], [row])
    if not seen:
        raise ValueError("没有要填的字幕")
    save(args.out, doc)
    print(
        "本批填写",
        len(seen),
        "剩余",
        sum(any(not r[k].strip() for k in languages(doc)) for r in doc["rows"]),
    )


def resolve(args):
    """Keep the human decision and its evidence when clearing an unmatched interval."""
    doc = load(args.input)
    if doc.get("phase") != "全片":
        raise ValueError("请使用已确认试排的全片稿")
    changes = load(args.decisions)
    if not changes:
        raise ValueError("请提供处理依据")
    for change in changes:
        if change.get("heard") is not True or not change.get("why", "").strip():
            raise ValueError("需由校对员回听并说明原因")
        pool = doc["unmatchedOld"] if change["type"] == "old" else doc["gaps"]
        if change["type"] not in ("old", "gap"):
            raise ValueError("类别应为 old 或 gap")
        match = [
            x
            for x in pool
            if (x["start"], x["end"]) == (change["start"], change["end"])
        ]
        if len(match) != 1:
            raise ValueError("找不到唯一待核时间段")
        if change.get("action") == "已补入":
            ids = change.get("ids", [])
            linked = [
                r
                for r in doc["rows"]
                if r["id"] in ids
                and r["start"] < change["end"]
                and r["end"] > change["start"]
            ]
            if (
                not ids
                or len(linked) != len(ids)
                or any(not r[k].strip() for r in linked for k in languages(doc))
            ):
                raise ValueError("请关联已填译文且时间相交的补句编号")
        elif change.get("action") != "无需补句":
            raise ValueError("需选择已补入或无需补句")
        doc.setdefault("decisions", []).append(dict(change, original=match[0]))
        pool.remove(match[0])
    doc["oldGapsChecked"] = not doc.get("unmatchedOld")
    save(args.out, doc)


def validate_job(doc, media):
    if media:
        digest = sha(media)
        if digest != doc.get("mediaHash", digest):
            raise ValueError("请使用同一版音轨")
        doc["mediaHash"] = digest
    rows = doc["rows"]
    if not rows or any(not r[k].strip() for r in rows for k in languages(doc)):
        raise ValueError("仍有空译文，请补齐本阶段再输出")
    if doc.get("duration") and rows[-1]["end"] > doc["duration"]:
        raise ValueError("字幕超出录音时长")
    check_terms(rows, doc["profile"], languages(doc))


def preview(args):
    doc = load(args.input)
    if doc.get("phase") != "试排":
        raise ValueError("请用已填写的 sample.json")
    validate_job(doc, args.media)
    review(doc, args.out, args.media)
    if args.video:
        sample_video(doc, args.media, args.video, args.track)
    print(
        "试排页已生成。"
        + ("仅嵌入所选片段。" if args.media else "未嵌入音频。")
        + "确认前请停在这里。"
    )


def package(args):
    doc = load(args.input)
    if doc.get("phase") != "全片":
        raise ValueError("请先确认样片并用 approve 创建全片")
    validate_job(doc, args.media)
    dest = args.out
    if dest.exists() or dest.with_name(dest.name + ".zip").exists():
        raise ValueError("交接目录或 ZIP 已存在，请另取名称")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        folder = Path(tmp) / dest.name
        deliver(doc, folder, args.final, media=args.media)
        stats = {p.name: summary(read(p)) for p in folder.glob("*.srt")}
        save(folder / "验收.json", stats)
        save(
            folder / "锁定.json",
            {
                "media": doc.get("mediaHash"),
                "models": doc.get("models", []),
                "files": {
                    p.name: sha(p) for p in sorted(folder.iterdir()) if p.is_file()
                },
            },
        )
        zipped = Path(tmp) / (dest.name + ".zip")
        with ZipFile(zipped, "w", ZIP_DEFLATED) as z:
            for path in sorted(folder.iterdir()):
                z.write(path, dest.name + "/" + path.name)
        with ZipFile(zipped) as z:
            if z.testzip():
                raise ValueError("交接 ZIP 回读异常")
        folder.rename(dest)
        zipped.rename(dest.parent / zipped.name)
    print("交接目录及 ZIP 已生成", dest, stats)


def demo(args):
    """Exercise all editorial steps with a fictional, pre-approved fixture."""
    from argparse import Namespace

    from workflow import approved

    root = args.out
    if root.exists():
        raise ValueError("练习目录已存在，请改用新目录")
    ex = Path(__file__).resolve().parents[1] / "examples"
    work = root / "练习工程"
    prepare(
        Namespace(
            source=ex / "source.srt",
            old=ex / "old.srt",
            tracks="zh",
            profile=ex / "studio-profile.json",
            out=work,
            start=1,
            count=8,
            samples="1,3",
            lock_timing=False,
            takes=None,
            cuts=None,
        )
    )
    fill(
        Namespace(
            input=work / "sample.json",
            items=[ex / "sample-items.json"],
            out=root / "试排.json",
        )
    )
    preview(
        Namespace(
            input=root / "试排.json", media=None, out=root / "试排.html", video=None
        )
    )
    approved(
        Namespace(
            project=work,
            sample=root / "试排.json",
            confirm_sample=True,
            out=root / "全片.json",
        )
    )
    fill(
        Namespace(
            input=root / "全片.json",
            items=[ex / "rest-items.json"],
            out=root / "校对稿.json",
        )
    )
    package(
        Namespace(
            input=root / "校对稿.json", media=None, out=root / "交接", final=False
        )
    )
    print(
        "仅本练习使用预填虚构译文、模拟确认，不含录音。正式项目请在试排后等用户明确同意。"
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(required=True)
    a = sub.add_parser("demo", help="无需模型，用虚构文稿演练试排、审核、导出")
    a.set_defaults(func=demo)
    a = sub.add_parser("listen", help="从音视频进行双模型识别，可断点续跑")
    a.set_defaults(func=listen)
    a.add_argument("media", type=Path)
    a.add_argument("--model", default="small")
    a.add_argument("--single", action="store_true", help="明确改为单模型")
    a.add_argument("--backend", choices=["cpu", "mlx"], default="cpu")
    a.add_argument("--check-model")
    a = sub.add_parser("retry", help="选择高风险位置或指定时间，三次换窗复核")
    a.set_defaults(func=recheck)
    a.add_argument("media", type=Path)
    a.add_argument("recording", type=Path)
    a.add_argument("--model")
    a.add_argument("--points", type=Path)
    a.add_argument("--limit", type=int, default=6)
    a = sub.add_parser("prepare", help="保留识别证据、名词表和切分依据，准备样片")
    a.set_defaults(func=prepare)
    a.add_argument("source", type=Path)
    a.add_argument("--old", type=Path)
    a.add_argument("--lock-timing", action="store_true")
    a.add_argument("--tracks", required=True)
    a.add_argument("--profile", type=Path, required=True)
    a.add_argument("--takes", nargs="+", type=Path)
    a.add_argument("--cuts", type=Path)
    a.add_argument("--samples")
    a.add_argument("--start", type=int, default=1)
    a.add_argument("--count", type=int, default=8)
    a = sub.add_parser("fill", help="按编号填入 Agent 译文，保留时间、证据和样片")
    a.set_defaults(func=fill)
    a.add_argument("input", type=Path)
    a.add_argument("items", nargs="+", type=Path)
    for action, fn in [("preview", preview), ("package", package)]:
        a = sub.add_parser(action)
        a.set_defaults(func=fn)
        a.add_argument("input", type=Path)
        a.add_argument("--media", type=Path)
        if action == "package":
            a.add_argument("--final", action="store_true")
        else:
            a.add_argument("--video", type=Path)
            a.add_argument("--track", choices=["zh", "en", "bi", "source"])
    a = sub.add_parser("resolve", help="为未匹配原声或旧句登记人工回听结论")
    a.add_argument("input", type=Path)
    a.add_argument("decisions", type=Path)
    a.set_defaults(func=resolve)
    a = sub.add_parser("compare")
    a.add_argument("new", type=Path)
    a.add_argument("old", type=Path)
    a.add_argument("--media", type=Path, required=True)
    a.set_defaults(
        func=lambda a: compare(a.old, a.new, a.media, a.out, a.new.parent / "锁定.json")
    )
    for a in sub.choices.values():
        a.add_argument("--out", required=True, type=Path)
    a = sub.add_parser("doctor", help="离线检查本机环境和默认模型缓存")
    a.add_argument("--backend", choices=["cpu", "mlx"], default="cpu")
    a.set_defaults(func=doctor)
    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    try:
        main()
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
        sys.exit(f"操作未完成。{e}")
