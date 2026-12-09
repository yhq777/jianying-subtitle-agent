import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as Args
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from deliver import deliver
from evidence import (
    analyze,
    candidates,
    check_terms,
    contains,
    differences,
    recut,
    select,
    terms,
)
from listen import recognize, sha
from pages import compare, review
from studio import demo, fill, prepare, recheck, resolve
from subtitles import load, read, save
from workflow import approved, audit


def window(text, start=100):
    words = [
        [start + i * 120, start + (i + 1) * 120, " " + w, 0.91]
        for i, w in enumerate(text.split())
    ]
    return {
        "a": 0,
        "b": 4000,
        "lang": "en",
        "segments": [{"text": text, "start": 100, "end": 2400, "words": words}]
        if text
        else [],
    }


def rec(model, w):
    return {"media": "audio", "duration": 4000, "model": model, "windows": [w]}


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.ex = ROOT / "examples"
        self.src = read(self.ex / "source.srt")
        self.profile = load(self.ex / "studio-profile.json")
        self.doc = load(self.ex / "demo.json")

    def test_alias_boundary_and_source(self):
        self.assertFalse(contains("chair", "AI"))
        self.assertTrue(contains("用ＡＩ转写", "AI"))
        row = {"source": "Eco Air", "alternate": "", "zh": "EchoAir", "risk": ""}
        check_terms([row], self.profile, ["zh"])
        self.assertIn("恢复专名空格", row["risk"])
        self.assertEqual(row["terms"][0]["source"], "虚构产品手册第 2 页")
        self.profile["terms"][0]["source"] = ""
        with self.assertRaises(ValueError):
            terms(self.profile)
        self.assertIn(
            "林舟",
            {
                x["name"]
                for x in candidates([{"start": 0, "text": "我叫林舟，欢迎大家。"}])
            },
        )

    def test_mixed_replacement_is_also_a_short_turn(self):
        a = window("on this really good")
        b = window("on these I lead the group yes really good")
        rows, events, gaps = analyze(rec("small", a), rec("large", b))
        self.assertFalse(gaps)
        self.assertEqual(events[0]["kind"], "疑似插话或漏句")
        self.assertIn("lead the group", events[0]["secondary"])
        self.assertEqual(rows[0]["evidence"], events)
        self.assertEqual(rows[0]["text"], "on this really good")

    def test_negative_and_numeric(self):
        result = differences(
            window("we are now ready for 20%"), window("we are not ready for 30%")
        )
        self.assertEqual([e["kind"] for e in result], ["正反义", "数字"])
        r = self.doc["rows"][2]
        audit(
            self.doc, [{"id": 3, "zh": "Echo Air提升120%", "risk": "", "why": ""}], [r]
        )
        self.assertIn("核对数字 20%", r["risk"])

    def test_single_duplicate_and_missing(self):
        first = rec("small", window("okay"))
        with self.assertRaises(ValueError):
            analyze(first, first)
        other = rec("other", window(""))
        rows, _ev, gaps = analyze(first, other)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(rows[0]["text"], "okay")
        other["media"] = "changed"
        with self.assertRaises(ValueError):
            analyze(first, other)
        self.assertEqual(analyze(first)[1], [])

    def test_recut_no_lost_evidence_in_pause(self):
        self.src[0]["evidence"] = [{"start": 1190, "end": 1210}]
        plan = [
            {
                "ids": [1],
                "why": "pause",
                "parts": [
                    {"start": 0, "end": 1100, "text": "a"},
                    {"start": 1400, "end": 2400, "text": "b"},
                ],
            }
        ]
        rows, notes = recut(self.src, plan)
        self.assertEqual([len(x.get("evidence", [])) for x in rows[:2]], [1, 0])
        self.assertEqual(rows[2]["rawIds"], [2])
        self.assertEqual(len(notes), 1)
        plan[0]["parts"] = []
        with self.assertRaises(ValueError):
            recut(self.src, plan)
        with self.assertRaises(ValueError):
            select(self.src, "2,2,4")
        self.assertEqual(select(self.src, "1,3-4"), [1, 3, 4])

    def test_resume_without_repeating_a_window(self):
        media = self.d / "input.wav"
        media.write_bytes(b"dummy")
        output = self.d / "run"

        def engine(x, lang):
            return "en", [{"text": "ok", "start": 0, "end": 0.5, "words": []}]

        with (
            patch("listen.decode", return_value=bytes(32000)),
            patch("listen.regions", return_value=[[0, 1000], [1000, 2000]]),
            patch("listen.recognizer") as model,
        ):
            model.return_value = engine
            result = recognize(media, output, "small")
            self.assertEqual(len(result["windows"]), 2)
            (output / "pass.json").unlink()
            model.reset_mock()
            self.assertEqual(recognize(media, output, "small"), result)
            model.assert_not_called()
            media.write_bytes(b"another")
            with self.assertRaises(ValueError):
                recognize(media, output, "small")

    def test_retry_priority_and_attachment(self):
        data = self.d / "dual"
        events = [
            {
                "kind": "正反义",
                "start": 0,
                "end": 220,
                "primary": "now it is",
                "secondary": "nowadays",
            },
            {
                "kind": "正反义",
                "start": 2800,
                "end": 3120,
                "primary": "now",
                "secondary": "not",
            },
        ]
        save(self.d / "secondary/pass.json", {"model": "base"})
        save(data / "差异.json", events)
        with patch("studio.retry") as retry:
            recheck(
                Args(
                    media="clip",
                    recording=self.d,
                    limit=1,
                    model=None,
                    points=None,
                    out="result",
                )
            )
            self.assertEqual(retry.call_args.args[3], [events[-1]])
        save(data / "source.json", self.src)
        save(
            data / "complete.json",
            {
                "media": "demo",
                "models": ["small", "base"],
                "duration": 13000,
                "gaps": [],
                "sourceHash": sha(data / "source.json"),
            },
        )
        save(
            self.d / "takes.json",
            {
                "media": "demo",
                "model": "base",
                "items": [dict(events[-1], takes=[{"text": "not"}])],
            },
        )
        prepare(
            Args(
                source=data / "source.json",
                takes=[self.d / "takes.json"],
                old=None,
                profile=self.ex / "studio-profile.json",
                cuts=None,
                tracks="zh",
                samples="1-2",
                start=1,
                count=8,
                out=self.d / "work",
            )
        )
        row = load(self.d / "work/sample.json")["rows"][1]
        self.assertEqual(row["evidence"][0]["takes"][0]["text"], "not")

    def test_demo_approval_lock_and_archive(self):
        demo(Args(out=self.d / "r"))
        root = self.d / "r"
        with ZipFile(root / "交接.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn("交接/旧句到新句.txt", archive.namelist())
        self.assertEqual(len(read(root / "交接/建议稿_zh.srt")), 4)
        doc = load(root / "全片.json")
        self.assertEqual(
            [r["id"] for r in doc["rows"] if r.get("sampleApproved")], [1, 3]
        )
        with self.assertRaises(ValueError):
            fill(
                Args(
                    input=root / "全片.json",
                    items=[self.ex / "sample-items.json"],
                    out=root / "bad",
                )
            )
        sample = load(root / "试排.json")
        sample["projectKey"] = "another"
        save(root / "bad.json", sample)
        with self.assertRaises(ValueError):
            approved(
                Args(
                    project=root / "练习工程",
                    sample=root / "bad.json",
                    confirm_sample=True,
                    out=root / "denied",
                )
            )

    def test_gap_decision_requires_human_and_evidence(self):
        gap = {"start": 100, "end": 400, "text": "check"}
        self.doc["gaps"] = [gap]
        save(self.d / "input", self.doc)
        a = Args(
            input=self.d / "input", decisions=self.d / "decision", out=self.d / "out"
        )
        decision = dict(gap, type="gap", action="已补入", ids=[1], why="checked")
        save(a.decisions, [decision])
        with self.assertRaises(ValueError):
            resolve(a)
        a.decisions = self.d / "checked"
        save(a.decisions, [dict(decision, heard=True)])
        resolve(a)
        self.assertEqual(load(a.out)["gaps"], [])
        self.assertEqual(load(a.out)["decisions"][0]["original"], gap)

    def test_overflow_even_if_checked(self):
        for r in self.doc["rows"]:
            r["done"] = True
        with self.assertRaises(ValueError):
            deliver(self.doc, self.d / "over", True)
        self.doc["profile"].update(maxLines=1, maxZh=30)
        self.doc["rows"][0]["zh"] = "多\n行"
        with self.assertRaises(ValueError):
            deliver(self.doc, self.d / "lines", True)

    def test_template_and_compare_lock(self):
        row = self.doc["rows"][0]
        row["why"] = "练习示例</script><script>alert(2)</script>"
        review(self.doc, self.d / "view.html")
        page = (self.d / "view.html").read_text()
        self.assertNotIn(row["why"], page)
        self.assertIn("练习示例\\u003c/script>", page)
        save(self.d / "lock", {"media": "wrong", "files": {}})
        with self.assertRaisesRegex(ValueError, "未打开旧稿"):
            compare(
                self.d / "not-readable",
                self.ex / "source.srt",
                self.d / "missing",
                self.d / "out",
                self.d / "lock",
            )
