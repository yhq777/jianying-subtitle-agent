import io
import json
import os
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace as Args
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from deliver import deliver, split
from speech import parse_cloud, parts, speech_regions, transcribe
from subtitles import load, read, save, write_srt
from workflow import approved, audit, new, revise, translate


class SubtitleTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.j = load(ROOT / "examples/demo.json")
        self.src = read(ROOT / "examples/source.srt")

    def test_language_windows_preserve_long_pause(self):
        chunks = [
            {"start": 0, "end": 10000},
            {"start": 34500, "end": 38100},
            {"start": 38700, "end": 52000},
        ]
        self.assertEqual(
            list(speech_regions(chunks, 1000)), [(0, 10000), (34500, 52000)]
        )
        self.assertEqual(list(speech_regions([], 1000)), [])
        chunks.append({"start": 52500, "end": 66000})
        self.assertEqual(list(speech_regions(chunks, 1000))[-1], (52500, 66000))

    def test_mixed_srt(self):
        p = self.tmp / "中英.srt"
        self.src[1]["text"] = "你好\nHello, Echo Air!"
        write_srt(p, self.src)
        self.assertEqual(read(p), self.src)
        self.assertTrue(p.read_bytes().startswith(b"\xef\xbb\xbf1\r\n"))
        with self.assertRaises(FileExistsError):
            write_srt(p, self.src)

    def test_overlap(self):
        self.src[1]["start"] = 1
        with self.assertRaises(ValueError):
            write_srt(self.tmp / "bad.srt", self.src)

    def test_recut_old_to_many(self):
        old = [dict(self.src[0], end=5600), dict(self.src[2], start=13000, end=14000)]
        rows, gaps, removed = revise(self.src, old)
        self.assertEqual([r["oldIds"] for r in rows], [[1], [1], [], []])
        self.assertEqual(removed, old[1:])
        self.assertEqual(gaps, [])
        self.assertIn("旧字幕无对应", rows[2]["risk"])
        locked, gaps, _ = revise(self.src, old, True)
        self.assertEqual(len(locked), 2)
        self.assertEqual(len(gaps), 2)
        self.j["oldAxis"] = old
        deliver(self.j, self.tmp / "out", False)
        table = (self.tmp / "out/旧句到新句.txt").read_text()
        self.assertTrue(all(q in table for q in ("旧 #1", "新 #1", "新 #2", "未匹配")))

    def test_alternatives_and_draft(self):
        deliver(self.j, self.tmp / "d", False)
        self.assertEqual(len(read(self.tmp / "d/建议稿_zh.srt")), 4)
        notes = (self.tmp / "d/回听清单.txt").read_text()
        self.assertIn("方案 A", notes)
        self.assertIn("方案 B", notes)
        with self.assertRaises(ValueError):
            deliver(self.j, self.tmp / "f", True)

    def test_bilingual(self):
        self.j["tracks"] = ["zh", "en", "bi"]
        self.j["profile"]["maxZh"] = 26
        for r in self.j["rows"]:
            r["en"] = "A test line."
            r["done"] = True
        deliver(self.j, self.tmp / "test", True)
        self.assertEqual(
            read(self.tmp / "test/定稿_bi.srt")[0]["text"],
            "先看一下新款耳机\nA test line.",
        )

    def test_protect_id(self):
        with self.assertRaises(ValueError):
            audit(self.j, [{"id": 9}], self.j["rows"])

    def test_words_and_split(self):
        plan = [
            {
                "id": 3,
                "parts": [
                    {"end": 6800, "zh": "实验室测试中"},
                    {"zh": "续航最多延长20%"},
                ],
            }
        ]
        with self.assertRaises(ValueError):
            split(self.j, plan, self.src)
        self.src[2]["words"] = [[5600, 6800, "In our lab"]]
        out = split(self.j, plan, self.src)
        self.assertEqual(out["rows"][3]["start"], 6800)
        self.assertEqual(len(out["rows"]), 5)
        self.assertEqual(out["rows"][3]["parent"], 3)
        self.assertEqual(out["rows"][4]["start"], 9400)

    def test_cloud_wav_chunks(self):
        raw = bytes(16000 * 2 * 65)
        restored = b""
        for start, wav in parts(raw):
            self.assertEqual(start, len(restored) // 32)
            with wave.open(io.BytesIO(wav)) as f:
                self.assertEqual(f.getframerate(), 16000)
                restored += f.readframes(f.getnframes())
        self.assertEqual(restored, raw)

    def test_cloud_response(self):
        sent = {
            "text": "Echo Air。",
            "begin_time": 10,
            "end_time": 700,
            "words": [
                {"text": "Echo", "begin_time": 10, "end_time": 300},
                {
                    "text": " Air",
                    "punctuation": "。",
                    "begin_time": 300,
                    "end_time": 700,
                },
            ],
        }
        row = next(iter(parse_cloud({"sentence": sent}, 50000)))
        self.assertEqual(row[:3], (50010, 50700, "Echo Air。"))

    def test_no_upload(self):
        with patch("urllib.request.urlopen") as api:
            with self.assertRaises(ValueError):
                transcribe(
                    Args(
                        engine="cloud",
                        file=ROOT / "examples/source.srt",
                        allow_audio_upload=False,
                        out=self.tmp / "a",
                    )
                )
            with self.assertRaises(ValueError):
                translate(Args(allow_text_upload=False))
            api.assert_not_called()

    def test_sample_approval_and_mocked_api(self):
        work = self.tmp / "new"
        new(
            Args(
                out=work,
                source=ROOT / "examples/source.srt",
                old=ROOT / "examples/old.srt",
                lock_timing=False,
                profile=ROOT / "examples/profile.json",
                tracks="zh",
                start=1,
                count=2,
            )
        )
        demo = self.j["rows"]
        sample = load(work / "sample.json")
        for r, s in zip(sample["rows"], demo):
            r["zh"] = s["zh"]
        save(work / "preview.json", sample)
        args = Args(
            project=work,
            sample=work / "preview.json",
            confirm_sample=False,
            out=work / "full.json",
        )
        with self.assertRaises(ValueError):
            approved(args)
        args.confirm_sample = True
        approved(args)

        def mock(req, timeout):
            payload = json.loads(req.data)
            ctx = json.loads(payload["messages"][1]["content"])
            self.assertEqual([x["id"] for x in ctx["待处理"]], [3, 4])
            data = json.dumps({"items": demo[2:]})
            return io.BytesIO(
                json.dumps(
                    {
                        "choices": [
                            {"finish_reason": "stop", "message": {"content": data}}
                        ]
                    }
                ).encode()
            )

        with (
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-only"}),
            patch("urllib.request.urlopen", side_effect=mock),
        ):
            translate(
                Args(
                    input=args.out,
                    out=work / "review.json",
                    allow_text_upload=True,
                    model="deepseek-flash",
                )
            )
        result = load(work / "review.json")
        self.assertEqual([x["zh"] for x in result["rows"]], [x["zh"] for x in demo])
        self.assertEqual(len(result["rows"][3]["plans"]), 2)


if __name__ == "__main__":
    unittest.main()
