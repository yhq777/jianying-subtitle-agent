import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
import app
import fetch


class StartupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.d = Path(folder.name) / "新 用户"
        self.d.mkdir()
        self.path = self.d / "model.bin"
        self.payload = b"123456789"
        self.meta = {
            "size": len(self.payload),
            "sha256": hashlib.sha256(self.payload).hexdigest(),
            "name": "model.bin",
            "repo": "fictional/whisper",
            "revision": "abc",
        }

    def test_no_network_when_cached_or_offline(self):
        with patch("fetch.transfer", side_effect=AssertionError("联网")):
            with self.assertRaises(ValueError):
                fetch.obtain(self.path, self.meta, offline=True)
            source = self.d / "provided"
            source.write_bytes(b"incorrect")
            with self.assertRaises(ValueError):
                fetch.obtain(self.path, self.meta, source, True)
            source.write_bytes(self.payload)
            fetch.obtain(self.path, self.meta, source, True)
            self.assertEqual(fetch.obtain(self.path, self.meta), "缓存")

    def test_transfer_resumes_and_preserves_progress(self):
        seen = []

        def transfer(url, part, size, notify):
            seen.append(url)
            if len(seen) == 1:
                part.write_bytes(self.payload[:4])
                return 6
            self.assertEqual(part.read_bytes(), self.payload[:4])
            with part.open("ab") as f:
                f.write(self.payload[4:])
            return 0

        with patch("fetch.transfer", side_effect=transfer):
            self.assertEqual(fetch.obtain(self.path, self.meta), "hf-mirror.com")
        self.assertTrue(seen[0].startswith("https://modelscope.cn/"))
        self.assertEqual(self.path.read_bytes(), self.payload)

    def test_corrupt_file_never_promoted(self):
        self.path.write_bytes(b"previous")

        def corrupt(url, part, size, notify):
            part.write_bytes(b"x" * size)
            return 0

        with (
            patch("fetch.transfer", side_effect=corrupt),
            self.assertRaises(RuntimeError),
        ):
            fetch.obtain(self.path, self.meta)
        self.assertEqual(self.path.read_bytes(), b"previous")

    def test_completed_part_after_interruption(self):
        self.path.with_name("model.bin.part").write_bytes(self.payload)
        with patch("fetch.transfer", side_effect=AssertionError):
            fetch.obtain(self.path, self.meta, offline=True)
        self.assertEqual(self.path.read_bytes(), self.payload)

    def test_cli_model_paths_and_safe_subcommands(self):
        command = app.route(
            self.d, ["studio", "listen", "中文 & demo.mov", "--out", "work"]
        )
        self.assertIn("中文 & demo.mov", command)
        self.assertIn(str(self.d / "models/small"), command)
        self.assertIn(str(self.d / "models/large-v3-turbo"), command)
        self.assertNotIn(
            "--check-model",
            app.route(self.d, ["studio", "listen", "test.wav", "--single"]),
        )
        self.assertIn(
            str(self.d / "models/large-v3-turbo"),
            app.route(self.d, ["studio", "retry", "a", "b"]),
        )
        with self.assertRaises(ValueError):
            app.route(self.d, ["../private", "x"])

    def test_multiple_media_no_automatic_choice(self):
        inbox = self.d / "待转写"
        inbox.mkdir()
        (inbox / "one.wav").touch()
        (inbox / "two.MP4").touch()
        with patch.object(app, "ROOT", self.d), patch.object(app, "command") as command:
            app.welcome(self.d, "mac-arm64", False)
            command.assert_not_called()
        self.assertIn(
            "多份媒体", (self.d / "启动完成.html").read_text(encoding="utf-8")
        )

    def test_ready_page_points_to_actual_recognition(self):
        inbox = self.d / "待转写"
        inbox.mkdir()
        (inbox / "模拟.wav").write_bytes(self.payload)
        with patch.object(app, "ROOT", self.d), patch.object(app, "command") as command:
            app.welcome(self.d, "win-x64", False)
            command.assert_called_once()
        ready = (self.d / "启动完成.html").read_text(encoding="utf-8")
        self.assertIn("双击启动-Windows.cmd", ready)
        self.assertIn(
            "本机转写/" + self.meta["sha256"][:16] + "/dual/先核对.txt", ready
        )
        self.assertNotIn("{{", ready)
        self.assertNotIn("尚未自动转写", ready)

    def test_manifests_and_platform_coverage(self):
        for key, runtime in fetch.load("runtime").items():
            self.assertIn(
                runtime["sha256"],
                (
                    ROOT
                    / (
                        "双击启动-Windows.cmd"
                        if key == "win-x64"
                        else "双击启动-Mac.command"
                    )
                ).read_text(encoding="utf-8"),
            )
            wheels = fetch.load(key)
            for name, info in wheels.items():
                self.assertEqual(Path(info["path"]).name, name)
                self.assertTrue(name.endswith(".whl"))
                self.assertRegex(info["sha256"], r"^[0-9a-f]{64}$")
                self.assertGreater(info["size"], 0)
            for lib in (
                "av",
                "ctranslate2",
                "faster_whisper",
                "onnxruntime",
                "imageio_ffmpeg",
                "numpy",
                "tokenizers",
            ):
                self.assertEqual(sum(n.startswith(lib + "-") for n in wheels), 1)
            if key == "win-x64":
                self.assertTrue(any(n.startswith("msvc_runtime-") for n in wheels))
        for path, info in fetch.model_items():
            self.assertRegex(info["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(all(u.startswith("https://") for u in fetch.urls(info)))

    def test_offline_export_only_copies_allowlisted_files(self):
        rel = Path("models") / "model.bin"
        (self.d / "models").mkdir()
        (self.d / rel).write_bytes(self.payload)
        (self.d / "私人项目.wav").write_bytes(b"x")
        dest = self.d / "offline"
        with (
            patch("app.model_items", return_value=[(rel, self.meta)]),
            patch("app.wheel_items", return_value=[]),
            patch("app.fetch_wheels"),
        ):
            app.offline_copy(self.d, "mac-arm64", dest)
        self.assertTrue((dest / "只用离线.txt").exists())
        self.assertFalse((dest / "私人项目.wav").exists())
        self.assertEqual((dest / rel).read_bytes(), self.payload)
