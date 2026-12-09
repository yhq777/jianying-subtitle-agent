"""Keep evidence separate from captions. Alignment uses time windows, then word order."""

import difflib
import re
import unicodedata
from collections import defaultdict

from subtitles import stamp, validate

TOKEN = re.compile(
    r"[A-Za-z]+(?:['’][a-zA-Z]+)?|\d+(?:[.,]\d+)*%?|[\u3400-\u9fff]|[^\W_]", re.UNICODE
)
POLARITY = {
    "now",
    "no",
    "not",
    "never",
    "cannot",
    "can't",
    "isn't",
    "aren't",
    "won't",
    "don't",
    "没有",
    "不",
    "没",
    "未",
    "无",
    "不能",
}
NAME = re.compile(
    r"(?<![a-zA-Z])(?:[A-Z]{2,}[0-9-]*|[A-Za-z]*[A-Z][a-z]+[A-Z][A-Za-z]*|[A-Z][a-z]+(?:[ -][A-Z][a-z]+){1,3}|[A-Za-z]+\d+[A-Za-z0-9-]*)(?![a-zA-Z])"
)


def norm(text):
    return unicodedata.normalize("NFKC", text).casefold().replace("’", "'")


def contains(text, term):
    # ASCII boundaries without breaking terms embedded in Chinese.
    t = norm(term).strip()
    if not t:
        return False
    return bool(
        re.search(
            (r"(?<![a-z0-9])" if t[0].isascii() and t[0].isalnum() else "")
            + r"\s+".join(map(re.escape, t.split()))
            + (r"(?![a-z0-9])" if t[-1].isascii() and t[-1].isalnum() else ""),
            norm(text),
        )
    )


def terms(profile):
    out = []
    for name, zh in profile.get("glossary", {}).items():
        out.append(
            {
                "name": name,
                "zh": zh,
                "en": name,
                "status": "确认",
                "aliases": [],
                "source": "客户术语表",
            }
        )
    for x in profile.get("terms", []):
        if (
            not isinstance(x, dict)
            or not isinstance(x.get("name"), str)
            or not x["name"].strip()
        ):
            raise ValueError("术语必须有非空 name")
        t = {
            "aliases": [],
            "status": "待核",
            "source": "",
            "zh": x["name"],
            "en": x["name"],
        }
        t.update(x)
        if (
            not isinstance(t["aliases"], list)
            or any(
                not isinstance(v, str) or not v.strip()
                for v in t["aliases"] + [t["zh"], t["en"]]
            )
            or t["status"] not in ("确认", "待核")
            or not isinstance(t["source"], str)
        ):
            raise ValueError("请检查专名的别名、标准写法、来源和确认状态")
        if t["status"] == "确认" and not t["source"].strip():
            raise ValueError("确认专名前需标明来源")
        out.append(t)
    return out


def hits(text, entries):
    return [
        t for t in entries if any(contains(text, v) for v in [t["name"], *t["aliases"]])
    ]


def check_terms(rows, profile, langs):
    glossary = terms(profile)
    for r in rows:
        found = hits(r["source"] + " " + r.get("alternate", ""), glossary)
        for t in found:
            msg = "核对专名 " + t["name"]
            if (
                t["status"] != "确认"
                or any(not contains(r[k].replace("\n", " "), t[k]) for k in langs)
            ) and msg not in r["risk"]:
                r["risk"] = (r["risk"] + " · " + msg).strip(" ·")
        if found:
            r["terms"] = found
        for t in found:
            for k in langs:
                if contains(r[k], t[k]) and t[k] not in " ".join(r[k].split()):
                    msg = "核对专名大小写 " + t[k]
                    if msg not in r["risk"]:
                        r["risk"] = (r["risk"] + " · " + msg).strip(" ·")
        for k in langs:
            for t in glossary:
                if " " in t[k] and contains(r[k], t[k].replace(" ", "")):
                    msg = "恢复专名空格 " + t[k]
                    if msg not in r["risk"]:
                        r["risk"] = (r["risk"] + " · " + msg).strip(" ·")


# Titles and self-introductions are cues for review, not identity confirmation.
CHINESE_NAME = re.compile(
    r"(?:我叫|有请|欢迎|这位是|我是)([\u3400-\u9fff]{2,4})(?=[，、。！： \n]|$)|([\u3400-\u9fff]{1,3}(?:教授|老师|博士|总监|女士|先生))"
)


def candidates(rows):
    index = defaultdict(list)
    for row in rows:
        text = row["text"] + " " + row.get("alternate", "")
        names = set(NAME.findall(text))
        names.update((a or b) for a, b in CHINESE_NAME.findall(text))
        names.update(
            e[k]
            for e in row.get("evidence", [])
            if e["kind"] == "专名分歧"
            for k in ("primary", "secondary")
            if e[k] and len(e[k]) <= 50
        )
        for x in names:
            if len(x) > 1 and x not in (
                "Like",
                "Let",
                "So",
                "My",
                "Now",
                "Yes",
                "What",
                "And",
                "But",
                "Thank",
                "Very",
                "You",
                "This",
                "From",
                "Here",
                "Just",
            ):
                index[x].append(row["start"])
    return [
        {
            "name": x,
            "count": len(v),
            "first": stamp(v[0]),
            "aliases": [],
            "status": "待核",
            "source": "",
        }
        for x, v in sorted(index.items(), key=lambda p: (-len(p[1]), p[0]))
    ]


def words(win):
    out = []
    for s in win["segments"]:
        for w in s["words"] or [[s["start"], s["end"], s["text"], 1]]:
            a, b, text = w[:3]
            if win["a"] <= (a + b) / 2 < win["b"] or a == b == win["b"]:
                out.extend((norm(x), a, b, x) for x in TOKEN.findall(text))
    return out


def differences(first, second):
    a, b = words(first), words(second)
    match = difflib.SequenceMatcher(
        None, [x[0] for x in a], [x[0] for x in b], autojunk=False
    )
    changes = []
    for tag, i, j, k, l in match.get_opcodes():
        if tag == "equal":
            continue
        left, right = a[i:j], b[k:l]
        all_words = left + right
        tokens = {x[0] for x in all_words}
        begin = min(x[1] for x in all_words)
        end = max(x[2] for x in all_words)
        one = not left or not right
        # A short speaker turn can be joined to a corrected word on either side.
        extra = abs(len(left) - len(right))
        burst = extra >= 3 and min(len(left), len(right)) <= 2 and end - begin <= 6500
        if tokens & POLARITY:
            kind = "正反义"
        elif any(x[0].isdigit() for x in tokens):
            kind = "数字"
        elif burst or (
            one
            and (
                max(len(left), len(right)) >= 2
                or tokens & {"yes", "thanks", "yeah", "right", "好", "对", "嗯"}
            )
        ):
            kind = "疑似插话或漏句"
        elif any(
            x[0]
            not in {
                "yes",
                "this",
                "that",
                "the",
                "these",
                "those",
                "to",
                "we",
                "you",
                "so",
                "and",
                "it",
                "in",
                "but",
                "well",
                "he",
                "she",
                "then",
                "there",
                "my",
                "with",
                "thank",
                "okay",
                "oh",
                "is",
                "of",
                "they",
                "what",
                "just",
                "for",
                "right",
                "if",
                "can",
                "yeah",
                "as",
                "on",
                "from",
                "how",
                "at",
                "are",
                "when",
                "do",
                "because",
                "or",
                "have",
                "why",
                "all",
                "very",
            }
            and re.fullmatch(r"[A-Z][A-Za-z0-9-]+", x[3])
            for x in all_words
        ):
            kind = "专名分歧"
        elif max(len(left), len(right)) >= 3:
            kind = "内容分歧"
        else:
            kind = "词语差异"

        def join(seq):
            return re.sub(
                r"(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])",
                "",
                " ".join(x[3] for x in seq),
            )

        changes.append(
            {
                "kind": kind,
                "start": begin,
                "end": end,
                "primary": join(left),
                "secondary": join(right),
                "extra": extra,
                "burst": burst,
                "lang": second["lang"] if right else first["lang"],
            }
        )
    return changes


def split_long(s, limit=6500):
    ws = s["words"]
    if not ws or s["end"] - s["start"] <= limit:
        return [s]
    chunks = []
    pos = 0
    start = s["start"]
    while s["end"] - start > limit:
        choices = [
            i
            for i in range(pos, len(ws) - 1)
            if 1350 <= ws[i][1] - start <= limit and s["end"] - ws[i][1] >= 850
        ]
        if not choices:
            break

        def score(i, start=start):
            return (
                int(bool(re.search(r"[，,。.!?;；]$", ws[i][2]))) * 1600
                + min(900, ws[i + 1][0] - ws[i][1])
                - abs(ws[i][1] - start - 4300) * 0.35
            )

        cut = max(choices, key=score)
        end = ws[cut][1]
        chunks.append((start, end, ws[pos : cut + 1]))
        start = max(end, min(ws[cut + 1][0], s["end"] - 800))
        pos = cut + 1
    chunks.append((start, s["end"], ws[pos:]))
    return [
        dict(s, start=a, end=b, words=w, text="".join(t[2] for t in w).strip())
        for a, b, w in chunks
    ]


def analyze(first, second=None):
    if second is not None:
        if first["model"] == second["model"]:
            raise ValueError("两遍需使用不同模型，不能把同模型重跑当作双模型")
        if (first["media"], first["duration"]) != (
            second["media"],
            second["duration"],
        ) or [(x["a"], x["b"]) for x in first["windows"]] != [
            (x["a"], x["b"]) for x in second["windows"]
        ]:
            raise ValueError("两遍识别的输入或语音边界不同")
    rows = []
    events = []
    missing = []
    last_lang = None
    for i, w in enumerate(first["windows"]):
        other = second["windows"][i] if second else None
        ds = differences(w, other) if other else []
        events.extend(ds)
        if not w["segments"] or (other and not other["segments"]):
            missing.append(
                {
                    "start": w["a"],
                    "end": w["b"],
                    "text": "有语音窗口未识别，请单独复核",
                    "window": i + 1,
                }
            )
        segment_rows = []
        for s in w["segments"]:
            for piece in split_long(s):
                a = max(piece["start"], rows[-1]["end"] if rows else 0)
                b = piece["end"]
                txt = piece["text"]
                if b <= a or not txt:
                    missing.append(
                        {
                            "start": s["start"],
                            "end": s["end"],
                            "text": txt or "无有效时间",
                            "window": i + 1,
                        }
                    )
                    continue
                flags = []
                if last_lang and last_lang != w["lang"]:
                    flags.append("语种切换")
                last_lang = w["lang"]
                if s.get("low"):
                    flags.append("识别把握低")
                if (
                    b - a < 700
                    or len(TOKEN.findall(txt)) * 1000 > 12 * (b - a)
                    or re.search(r"\b(\w+)(?:[,\s]+\1){3}", txt, re.IGNORECASE)
                ):
                    flags.append("短回应或异常重复，核听前后文")
                alt = ""
                if other:
                    alt = "".join(
                        word[2]
                        for z in other["segments"]
                        for word in z["words"]
                        if a <= (word[0] + word[1]) / 2 < b
                    ).strip()
                row = {
                    "id": len(rows) + 1,
                    "start": a,
                    "end": b,
                    "text": txt,
                    "flags": flags,
                    "words": [t[:3] for t in piece["words"]],
                    "alternate": alt,
                    "evidence": [],
                    "window": i + 1,
                }
                rows.append(row)
                segment_rows.append(row)
        for event in ds:
            if not segment_rows:
                continue
            mid = (event["start"] + event["end"]) / 2
            near = min(
                segment_rows, key=lambda r: max(r["start"] - mid, mid - r["end"], 0)
            )
            near["evidence"].append(event)
            if event["burst"] and "疑似插话或漏句" not in near["flags"]:
                near["flags"].append("疑似插话或漏句")
            if event["kind"] != "词语差异" and event["kind"] not in near["flags"]:
                near["flags"].append(event["kind"])
    return validate(rows), events, missing


def describe(events):
    return "\n".join(
        f"{stamp(x['start'])}–{stamp(x['end'])}  {x['kind']}  主轨「{x['primary'] or '未识别'}」  复核「{x['secondary'] or '未识别'}」"
        for x in events
    )


def recut(src, edits):
    """An ordered edit decision list. Every original ID is accounted for exactly once."""
    result = []
    at = 0
    notes = []
    for change in edits:
        ids = change["ids"]
        if not ids:
            raise ValueError("每个重切组应指定原声编号")
        while at < len(src) and src[at]["id"] != ids[0]:
            result.append(src[at].copy())
            at += 1
        group = src[at : at + len(ids)]
        if [x["id"] for x in group] != ids:
            raise ValueError("重切编号不存在、重复或未按原声顺序排列")
        at += len(group)
        if not change.get("why", "").strip():
            raise ValueError("重切请说明依据")
        pieces = change["parts"]
        if not pieces and not change.get("exclude"):
            raise ValueError("省略非发言片段需明确 exclude 并注明依据")
        notes.append(
            {"ids": ids, "why": change["why"], "original": [x["text"] for x in group]}
        )
        allocations = [[] for _ in pieces]
        if pieces:
            for e in (e for r in group for e in r.get("evidence", [])):
                mid = (e["start"] + e["end"]) / 2
                best = min(
                    range(len(pieces)),
                    key=lambda i: max(
                        pieces[i]["start"] - mid, mid - pieces[i]["end"], 0
                    ),
                )
                allocations[best].append(e)
        for idx, piece in enumerate(pieces):
            a, b = piece["start"], piece["end"]
            if a < group[0]["start"] - 2500 or b > group[-1]["end"] + 2500:
                raise ValueError("超出原声组，请重新核对范围")
            events = allocations[idx]
            result.append(
                {
                    "text": piece["text"],
                    "start": a,
                    "end": b,
                    "rawIds": ids,
                    "words": [
                        w
                        for r in group
                        for w in r.get("words", [])
                        if a <= (w[0] + w[1]) / 2 < b
                    ],
                    "evidence": events,
                    "alternate": " ".join(
                        r.get("alternate", "") for r in group
                    ).strip(),
                    "flags": list(
                        dict.fromkeys(f for r in group for f in r.get("flags", []))
                    ),
                    "editReason": change["why"],
                    "originalText": " ".join(x["text"] for x in group),
                }
            )
    result.extend(r.copy() for r in src[at:])
    for n, r in enumerate(result, 1):
        if "rawIds" not in r:
            r["rawIds"] = [r["id"]]
        r["id"] = n
    return validate(result), notes


def select(rows, spec):
    ids = []
    for part in spec.split(","):
        a, sep, b = part.partition("-")
        if not a.isdigit() or (sep and not b.isdigit()):
            raise ValueError("选段示例 1-4,12,20-22")
        lo, hi = int(a), int(b) if sep else int(a)
        if hi < lo or hi - lo >= 60:
            raise ValueError("选段范围无效")
        ids.extend(range(lo, hi + 1))
    if (
        not 1 <= len(ids) <= 60
        or len(set(ids)) != len(ids)
        or ids != [r["id"] for r in rows if r["id"] in ids]
    ):
        raise ValueError("试排编号重复、乱序或不存在")
    return ids
