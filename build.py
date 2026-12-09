"""Build two user bundles from an allowlist, never package a working directory."""

import io
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parent
COMMON = [
    "LICENSE",
    "README.md",
    "requirements.txt",
    "review.html",
    "compare.html",
    "requirements-mlx.txt",
    "传媒版操作.md",
    "examples/studio-profile.json",
    "examples/sample-items.json",
    "examples/rest-items.json",
    "tools/listen.py",
    "tools/evidence.py",
    "tools/studio.py",
    "tools/pages.py",
    "examples/source.srt",
    "examples/old.srt",
    "examples/profile.json",
    "examples/demo.json",
    "tools/speech.py",
    "tools/subtitles.py",
    "tools/workflow.py",
    "tools/deliver.py",
]


def build():
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for name, extra in [
        ("subtitle-studio", ["先读我.html"]),
        ("subtitle-pro", ["package.json", "package-lock.json"]),
    ]:
        inner = io.BytesIO()
        definition = "skills/" + name + "/SKILL.md"
        with ZipFile(inner, "w", ZIP_DEFLATED) as arc:
            arc.write(ROOT / definition, name + "/SKILL.md")
        with ZipFile(dist / (name + ".zip"), "w", ZIP_DEFLATED) as arc:
            for f in [*COMMON, definition, *extra]:
                path = ROOT / f
                if path.is_symlink() or ROOT not in path.resolve().parents:
                    raise ValueError(f)
                arc.write(path, name + "/" + f)
            arc.writestr(name + "/" + name + ".zip", inner.getvalue())
        print(name + ".zip")


if __name__ == "__main__":
    build()
