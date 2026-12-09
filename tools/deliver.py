"""Split at verified time boundaries and export SRT, a change log and listening notes."""

import argparse
import re
from pathlib import Path

from evidence import check_terms
from pages import review
from subtitles import load, put, save, stamp, validate, write_srt
from workflow import languages


def split(doc, plan, original):
    by_id = {r["id"]: r for r in original}
    targets = {e["id"]: e for e in plan}
    if len(targets) != len(plan) or not set(targets).issubset(
        {r["id"] for r in doc["rows"]}
    ):
        raise ValueError("重切清单编号重复或不存在")
    rows = []
    for r in doc["rows"]:
        if r["id"] not in targets:
            rows.append(dict(r, parent=r["id"]))
            continue
        edit = targets[r["id"]]
        parts = edit["parts"]
        if len(parts) < 2:
            raise ValueError("请提供至少两段")
        boundaries = {w[1] for i in r["refs"] for w in by_id[i].get("words", [])}
        start = r["start"]
        for k, p in enumerate(parts):
            end = r["end"] if k == len(parts) - 1 else p["end"]
            if not start < end <= r["end"] or (
                end != r["end"] and end not in boundaries and not edit.get("heard")
            ):
                raise ValueError("请指定词尾毫秒，或回听后在该条注明 heard 为 true")
            segment = dict(
                r,
                parent=r["id"],
                start=start,
                end=end,
                done=False,
                why=f"原第 {r['id']} 条，经确认重切。" + r["why"],
                risk=" ".join([r["risk"], "重切后请检查衔接和同步"]).strip(),
            )
            if r.get("plans"):
                raise ValueError(
                    "含 A/B 文案的句子应先按分歧确定文案，再将对应预案分配到新句"
                )
            for lang in languages(doc):
                segment[lang] = p[lang].strip()
                if not segment[lang]:
                    raise ValueError("重切不能产生空译文")
            rows.append(segment)
            start = end
    for n, r in enumerate(rows, 1):
        r["id"] = n
    return dict(doc, rows=rows, mode="已重切")


def warnings(r, doc):
    s = []
    if r["risk"]:
        s.append(r["risk"])
    for lang in languages(doc):
        text = r[lang].strip()
        if not text or re.search(r"\n\s*\n", text):
            raise ValueError(f"第 {r['id']} 条缺译或有空行")
        if re.search(r"待回听|待确认|待核|听不清|\[.*?/.*?\]", text):
            s.append("上屏稿含未决标记")
        if any(
            len(x) > doc["profile"].get("max" + lang.capitalize(), 9999)
            for x in text.splitlines()
        ):
            s.append(lang + " 超长")
        if len(text.splitlines()) > doc["profile"].get("maxLines", 999):
            s.append(lang + " 超行")
        if lang == "zh" and len(text.replace("\n", "")) * 1000 > 9 * (
            r["end"] - r["start"]
        ):
            s.append("阅读过快")
    if not 700 <= r["end"] - r["start"] <= 7000:
        s.append("时长异常")
    return s


def deliver(doc, dest, final, media=None):
    if dest.exists():
        raise ValueError("交付目录已存在，请另选新目录")
    rows = doc["rows"]
    if not rows or not doc["tracks"] or set(doc["tracks"]) == {"source"}:
        raise ValueError("原声单轨请使用项目内 source.srt")
    check_terms(rows, doc["profile"], languages(doc))
    issues, changes = [], []
    table = []
    blocked = bool(doc.get("gaps")) or doc.get("phase") != "全片"
    for r in rows:
        loc = f"#{r['id']} {stamp(r['start'])} → {stamp(r['end'])}"
        risk = warnings(r, doc)
        if risk:
            done = r.get("done") is True
            issues.append(
                loc + " " + ("已确认 " if done else "待核 ") + " · ".join(risk)
            )
            if (
                not done
                or "上屏稿含未决标记" in risk
                or any(x.endswith((" 超行", " 超长")) for x in risk)
            ):
                blocked = True
        if r.get("plans"):
            for label, plan in zip("AB", r["plans"]):
                lines = " / ".join(plan.get(k, "") for k in languages(doc))
                issues.append(
                    f"方案 {label} ｜听到 {plan['when']} ｜替换为 {lines} ｜{plan['action']}"
                )
        elif r.get("risk"):
            issues.append("请先回听并向校对员核实。没有可靠的另一种听法时不要编造。")
        changes.append(
            f"{loc}\n原声 {r['source']}\n上版 {r['old']}\n中文 {r['zh']}\n英文 {r['en']}\n说明 {r['why']}"
        )
    if final and doc.get("phase") != "全片":
        raise ValueError("试排不能交付为定稿")
    for old in doc.get("oldAxis", []):
        linked = [
            r for r in rows if r["end"] > old["start"] and r["start"] < old["end"]
        ]
        header = f"旧 #{old['id']} {stamp(old['start'])} → {stamp(old['end'])}  {old['text']}"
        newlines = [
            f"  新 #{r['id']} {stamp(r['start'])} → {stamp(r['end'])}  "
            + (" / ".join(r[k] for k in languages(doc)))
            for r in linked
        ]
        if not linked:
            issues.append(
                header
                + (
                    " 已核实，见漏段处置。"
                    if doc.get("oldGapsChecked")
                    else " 未匹配新句，请核实是否应删或补回。"
                )
            )
            if not doc.get("oldGapsChecked"):
                blocked = True
        table.append("\n".join([header] + (newlines or ["  未匹配，请人工核对"])))
    for g in doc.get("gaps", []):
        issues.append(f"{stamp(g['start'])} 未匹配原声 {g['text']}")
    if final and blocked:
        raise ValueError("仍有疑点、漏句、未决标记或尚在试排，仅允许待审导出")
    results = {}
    for k in doc["tracks"]:
        if k == "source":
            continue
        if k not in ("zh", "en", "bi"):
            raise ValueError("不支持的轨道")
        keys = (
            (["en", "zh"] if doc["profile"].get("order") == "en-zh" else ["zh", "en"])
            if k == "bi"
            else [k]
        )
        results[k] = validate(
            [dict(r, text="\n".join(r[x].strip() for x in keys)) for r in rows]
        )
    dest.mkdir(parents=True)
    for k, lines in results.items():
        write_srt(dest / (("定稿_" if final else "建议稿_") + k + ".srt"), lines)
    if "source" in doc["tracks"] and doc.get("sourceAxis"):
        write_srt(dest / "source.srt", doc["sourceAxis"])
    if table:
        put(dest / "旧句到新句.txt", "\n\n".join(table))
    put(dest / "修改对照.txt", "\n\n".join(changes))
    put(dest / "回听清单.txt", "\n".join(issues) or "未发现自动标记的疑点，仍需抽检。")
    put(
        dest / "如何操作.txt",
        (
            "校对页已包含试听音频，只在获准的团队内使用。"
            if media
            else "校对页已载入项目，请选择同版音视频。"
        )
        + "双击校对页，筛选需复核、插话和漏句、专名或正反义与数字。先回听前后两秒，再慢放。两遍识别有分歧时查看原声、独立复核和换窗结果。A/B 只改当前条，需增补插话请让 Agent 按实际时间拆句。听不清先保留疑点。核实后点确认并继续。离开前保存进度，下次打开下载的 JSON。导出 UTF-8 SRT 后复制剪映工程，在文本或字幕区导入本地字幕，对齐同版音轨零点，隐藏旧轨，检查首中尾同步、换行、姓名条和图表遮挡。只发字幕时单独发送选定的 SRT。",
    )
    if media:
        import uuid

        doc.setdefault("audioKey", uuid.uuid4().hex)
    if doc.get("decisions"):
        save(dest / "漏段处置.json", doc["decisions"])
    save(dest / "review.json", doc)
    review(doc, dest / "校对页.html", media)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("review", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--final", action="store_true")
    p.add_argument("--split", type=Path)
    p.add_argument("--original", type=Path)
    p.add_argument("--confirm-recut", action="store_true")
    args = p.parse_args()
    try:
        doc = load(args.review)
        if args.split:
            if (
                not args.original
                or not args.confirm_recut
                or doc.get("phase") != "全片"
            ):
                raise ValueError(
                    "只对已确认重切的全片使用 --original 和 --confirm-recut"
                )
            doc = split(doc, load(args.split), load(args.original))
        deliver(doc, args.out, args.final)
    except (ValueError, OSError, KeyError, TypeError) as e:
        raise SystemExit(f"未完成交付。{e}")
