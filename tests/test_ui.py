"""Portable page contracts, including captions that look like HTML."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import pages
import render_ui
from deliver import deliver


class Markup(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = []
        self.external = []
        self.anchors = []
        self.data = {}
        self.slot = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if "src" in a or tag == "link":
            self.external.append(attrs)
        if tag == "a" and a.get("href", "").startswith("#"):
            self.anchors.append(a["href"][1:])
        if tag == "script" and a.get("type") == "application/json":
            self.slot = a["id"]

    def handle_data(self, data):
        if self.slot:
            self.data[self.slot] = json.loads(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.slot = None


class InterfaceTests(unittest.TestCase):
    def test_offline_resources_and_controls(self):
        render_ui.build(check=True)
        for view, (path, _) in render_ui.PAGES.items():
            with self.subTest(view=view):
                source = (ROOT / path).read_text(encoding="utf-8")
                page = Markup(source)
                self.assertIn("connect-src 'none'", source)
                self.assertEqual(page.external, [])
                self.assertEqual(len(page.ids), len(set(page.ids)))
                self.assertFalse(set(page.anchors).difference(page.ids))
                self.assertNotRegex(source, r"\[\[(?:brand|icon:)")
                controls = set(re.findall(r"\$\('([\w-]+)'\)", source))
                self.assertFalse(controls.difference(page.ids))

    def test_review_seed_and_real_project(self):
        demo = json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))
        self.assertEqual(
            Markup(render_ui.render("review")).data, {"seed": demo, "audioData": {}}
        )
        demo["rows"][0]["source"] = "</script>练习示例 & <字幕>"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "review.html"
            pages.review(demo, path)
            html = path.read_text(encoding="utf-8")
            self.assertIn("重开随附稿", html)
            self.assertEqual(Markup(html).data["seed"], demo)

    def test_handoff_names_only_actual_files_and_earliest_open_item(self):
        doc = json.loads((ROOT / "examples/demo.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "handoff"
            doc["gaps"] = [{"start": 1500, "end": 1800, "text": "test"}]
            deliver(doc, folder, False)
            note = (folder / "如何操作.txt").read_text(encoding="utf-8")
            self.assertIn("先听 00:00:01,500（未匹配原声）", note)
            self.assertIn("建议稿_zh.srt", note)
            self.assertNotIn("建议稿_en.srt", note)
            self.assertIn("旧句到新句.txt", note)
            self.assertIn("选择音视频", note)

    def test_compare_keeps_captions_as_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            old, new, media, lock, out = (
                p / name
                for name in ("旧.srt", "新.srt", "demo.wav", "lock", "page.html")
            )
            text = "</script><script>alert('x')</script>"
            old.write_text(
                "1\n00:00:00,000 --> 00:00:01,000\n" + text + "\n", encoding="utf-8"
            )
            new.write_text("9\n00:00:00,500 --> 00:00:01,200\n译文\n", encoding="utf-8")
            media.write_bytes(b"test")
            lock.write_text(
                json.dumps(
                    {"media": pages.sha(media), "files": {new.name: pages.sha(new)}}
                ),
                encoding="utf-8",
            )
            with patch.object(pages, "soundtrack", return_value={"data": "AQ=="}):
                pages.compare(old, new, media, out, lock)
            html = out.read_text(encoding="utf-8")
            self.assertNotIn(text, html)
            data = Markup(html).data["versions"]
            self.assertEqual(data["rows"][0][0]["text"], text)
            self.assertEqual(data["rows"][1][0]["start"], 500)

    @unittest.skipUnless(
        shutil.which("node"), "Node is optional for native UI logic tests"
    )
    def test_split_merge_and_gaps(self):
        js = render_ui.source("compare.js")
        result = subprocess.run(
            ["node", "-"],
            input="""
const document={getElementById:()=>({textContent:'null'})};
"""
            + js
            + """
const cue=(id,start,end)=>({id,start,end});
const tracks=[[cue(4,0,4),cue(9,7,10)],[cue(1,1,3),cue(2,3,5),cue(3,7,10)]];
const parts=align(tracks).map(({start,end,pair})=>[start,end,...pair.map(x=>x?.id??null)]);
console.log(JSON.stringify(parts));
""",
            encoding="utf-8",
            check=True,
            capture_output=True,
        )
        self.assertEqual(
            json.loads(result.stdout),
            [
                [0, 1, 4, None],
                [1, 3, 4, 1],
                [3, 4, 4, 2],
                [4, 5, None, 2],
                [7, 10, 9, 3],
            ],
        )

    @unittest.skipUnless(
        shutil.which("node"), "Node is optional for native UI logic tests"
    )
    def test_srt_import_and_progress(self):
        # Exercise the file handler without filesystem privileges or a live browser.
        script = render_ui.source("review.js").removesuffix("seed();")
        stub = """
const assert=require('node:assert/strict');
const elements=new Map();
const document={
 getElementById(id){
   if(!elements.has(id))elements.set(id,{textContent:'{}'});
   return elements.get(id)
 },
 addEventListener(){}
};
const window={};
"""
        checks = r"""
let received;
loadDoc=(d,title)=>{received=check(d)};
msg=(message)=>{throw new Error(message)};
async function choose(name,data,answer){
  $('language').showModal=()=>{ $('language').returnValue=answer; $('language').onclose() };
  const file={name,arrayBuffer:async()=>new TextEncoder().encode(data)};
  await $('load').onchange({target:{files:[file]}});
}
(async()=>{
  const text='\ufeff15\r\n00:00:01,005 --> 00:00:02,800\r\nEcho Air\r\n20%\r\n';
  await choose('sample.srt',text,'cancel');
  assert.equal(received,undefined);
  for(const language of ['zh','en']){
    await choose('sample.srt',text,language);
    assert.deepEqual(received.tracks,[language]);
    const r=received.rows[0];
    assert.deepEqual([r.id,r.start,r.end,r[language]],[15,1005,2800,'Echo Air\n20%']);
    r.done=true;
    await choose('progress.json',JSON.stringify(received));
    assert.equal(received.rows[0].done,true);
    assert.equal(received.rows[0][language],r[language]);
  }
  assert.throws(()=>check(fromSrt('1\n00:00:03,000 --> 00:00:01,000\nbad','en')),/时间异常/);
})().catch(e=>{console.error(e);process.exitCode=1});
"""
        subprocess.run(
            ["node", "-"], input=stub + script + checks, encoding="utf-8", check=True
        )
