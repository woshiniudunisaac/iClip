"""Offline migration tests. IO: synthetic in-memory exports and temporary SQLite. Docs: docs/guide.md."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from favbrain import exports, ingest
from favbrain.cli import main
from favbrain.config import AppConfig
from favbrain.storage import Storage


def make_zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Storage(AppConfig(self.root))

    def run_cli(self, kind, data):
        path = self.root / "sample"
        path.write_bytes(data)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch("socket.getaddrinfo", side_effect=AssertionError("Offline only")):
            self.assertEqual(main(["--home", str(self.root), "import-" + kind, str(path)]), 0)
        return json.loads(out.getvalue())

    def test_pocket_bom_time_tags_and_dedup(self):
        data = ('title,url,time_added,cursor,tags,status\r\n'
                '"A, B",https://example.org/ok,1700000000,,coding|a b,archive\r\n'
                'Duplicate,https://example.org/ok?utm_source=xyz,,,,\r\n'
                'Unsafe,javascript:foo,,,,\r\n').encode("utf-8-sig")
        self.assertEqual(self.run_cli("pocket", data)["added"], 1)
        item = self.store.get_item(1)
        self.assertEqual((item["title"], item["tags"], item["is_read"]), ("A, B", ["coding", "a b"], 1))
        self.assertTrue(item["created_at"].startswith("2023-11-14"))
        self.store.update_item_user_fields(1, personal_note="mine", tags=["keep"])
        self.assertEqual(self.run_cli("pocket", data)["duplicates"], 2)
        self.assertEqual(self.store.get_item(1)["tags"], ["keep"])

    def test_html_variants(self):
        for kind, attr in [("pocket", "time_added"), ("bookmarks", "ADD_DATE")]:
            html = (f'<DT><A HREF="https://example.org/{kind}" {attr}="1700000000" TAGS="a,b">'
                    'Hello &amp; 世界</A><A href="file:///x">Unsafe</A>')
            self.assertEqual(self.run_cli(kind, html.encode())["added"], 1)
        for item in self.store.list_items():
            self.assertEqual(item["title"], "Hello & 世界")
            self.assertEqual(item["tags"], ["a", "b"])
            self.assertTrue(item["created_at"].startswith("2023-11-14"))

    def test_omnivore_json_and_zip_companion(self):
        article = {"id": "abc", "title": "Guide", "author": "Writer", "url": "https://example.org/a",
                   "savedAt": "2024-02-03T12:00:00Z", "labels": [{"name": "learn"}], "note": "Check later",
                   "highlights": [{"quote": "quoted", "annotation": "My idea"}]}
        zip_data = make_zip({"export/metadata_1.json": json.dumps([article]), "export/abc.html": "<p>正文</p>"})
        self.assertEqual(self.run_cli("omnivore", zip_data)["added"], 1)
        article.update(url="https://example.org/b", content="正文")
        self.assertEqual(self.run_cli("omnivore", json.dumps({"items": [article]}).encode())["added"], 1)
        for idx in (1, 2):
            row = self.store.get_item(idx)
            self.assertEqual(row["raw_text"], "正文")
            self.assertEqual(row["tags"], ["learn"])
            self.assertEqual(row["personal_note"], "Check later\n\n> quoted\n\nMy idea")
            self.assertEqual((self.root / f"archive/notes/personal/{idx}.md").read_text("utf-8"), row["personal_note"])
            self.assertEqual(json.loads(row["source_meta_json"])["highlights"], article["highlights"])

    def test_unsafe_archives_roll_back(self):
        data = '[{"url":"https://example.org/1", "note":"one"}]'
        for bad in ("../skip", "data/../../skip", r"..\bad", "C:/bad", "/unsafe", "malformed.json"):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                ingest.import_export(self.store, "omnivore", make_zip({"metadata_0.json": data, bad: "!"}))
        self.assertEqual(self.store.count_items(), 0)
        self.assertFalse((self.root / "archive/notes/personal/1.md").exists())

    def test_zip_member_and_total_caps(self):
        for files in ({"ignored": b"0" * (exports.MAX_FILE + 1)},
                      {str(i): b"x" * exports.MAX_FILE for i in range(9)}):
            with self.assertRaisesRegex(ValueError, "ZIP exceeds"):
                ingest.import_export(self.store, "omnivore", make_zip(files))
