"""UTF-8 SRT and review file utilities. All internal times are integer milliseconds."""

import json
import re
from pathlib import Path


def stamp(t):
    h, r = divmod(t, 3600000)
    m, r = divmod(r, 60000)
    return f"{h:02d}:{m:02d}:{r // 1000:02d},{r % 1000:03d}"


def ms(s):
    h, m, sec, milli = map(int, re.split("[:,.]", s))
    if m > 59 or sec > 59:
        raise ValueError("非法时间 " + s)
    return ((h * 60 + m) * 60 + sec) * 1000 + milli


def validate(rows):
    if not rows:
        raise ValueError("没有有效字幕")
    end = 0
    seen = set()
    for i, r in enumerate(rows, 1):
        if type(r["id"]) is not int or r["id"] in seen:
            raise ValueError(f"第 {i} 条编号无效或重复")
        seen.add(r["id"])
        if (
            type(r["start"]) is not int
            or type(r["end"]) is not int
            or not end <= r["start"] < r["end"]
        ):
            raise ValueError(f"第 {i} 条时间倒置或重叠，请先核对原轨")
        if (
            not isinstance(r["text"], str)
            or not r["text"].strip()
            or re.search(r"\n\s*\n", r["text"])
        ):
            raise ValueError(f"第 {i} 条为空或含空行")
        end = r["end"]
    return rows


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def put(path, text):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("x", encoding="utf-8", newline="") as f:
        f.write(text)


def save(path, obj):
    put(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read(path):
    if str(path).lower().endswith(".json"):
        return validate(load(path))
    s = Path(path).read_text(encoding="utf-8-sig").strip()
    rows = []
    t = r"(\d{2,}:\d\d:\d\d[,.]\d{3})"
    for n, block in enumerate(re.split(r"\n[ \t]*\n+", s), 1):
        lines = block.splitlines()
        m = (
            re.fullmatch(t + r"\s*-->\s*" + t, lines[1].strip())
            if len(lines) > 2
            else None
        )
        if not m or not lines[0].strip().isdigit():
            raise ValueError(f"无法识别第 {n} 个字幕块，需带编号和时间的 UTF-8 SRT")
        rows.append(
            {
                "id": int(lines[0]),
                "start": ms(m[1]),
                "end": ms(m[2]),
                "text": "\n".join(lines[2:]).strip(),
            }
        )
    return validate(rows)


def write_srt(path, rows):
    s = (
        "\n\n".join(
            f"{r['id']}\n{stamp(r['start'])} --> {stamp(r['end'])}\n{r['text']}"
            for r in validate(rows)
        )
        + "\n"
    )
    put(path, "\ufeff" + s.replace("\n", "\r\n"))
