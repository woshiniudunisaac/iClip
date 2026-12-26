"""Search, Windows I/O and Whisper regressions for the local core.

IO: Isolated SQLite and archives, simulated models and file locks.
Docs: README.md.
"""

import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from favbrain import storage, transcribe
from favbrain.cli import main
from favbrain.config import AppConfig
from favbrain.demo import seed_demo_data
from favbrain.providers import LocalCLIProvider


class PortabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = storage.Storage(AppConfig(self.root))
        self.item_id = self.db.upsert_item(url="local-note://sample", title="Note")[0]["id"]

    def test_chinese_demo_infix_and_literal_search(self):
        seed_demo_data(self.db, lang="zh")
        for query in ("小红书", "干货", "工作流", "语音转写", "离线", "收藏夹"):
            with self.subTest(query=query):
                matches = self.db.list_items(query=query)
                self.assertGreaterEqual(len(matches), 1)
                self.assertEqual(len(matches), self.db.count_items(query=query))
        self.assertEqual(self.db.count_items(query="干货", platform="douyin"), 1)
        self.assertEqual(self.db.count_items(query="干货", platform="xiaohongshu"), 1)
        self.assertEqual(self.db.count_items(query="干货", platform="github"), 0)
        self.assertEqual(self.db.count_items(query="%"), 0)
        self.assertEqual(self.db.count_items(query="NoSuchToken' OR 1=1 --"), 0)
        self.assertEqual(self.db.count_items(query="SQLit", platform="github"), 1)
        self.db.upsert_item(url="local-note://test", title="Test", author="abc雪人xyz", raw_text="other")
        self.assertEqual(self.db.count_items(query="雪人 other"), 1)

    def test_windows_atomic_replace_retries_are_bounded(self):
        with (mock.patch.object(storage.os, "name", "nt"),
              mock.patch.object(storage.os, "replace", side_effect=[PermissionError(), PermissionError(), None]) as replace,
              mock.patch.object(storage.time, "sleep") as sleep):
            storage._atomic_replace("a", "b")
            self.assertEqual(replace.call_count, 3)
            self.assertGreater(sleep.call_args_list[1].args[0], sleep.call_args_list[0].args[0])
            replace.side_effect = PermissionError()
            with self.assertRaises(PermissionError):
                storage._atomic_replace("a", "b")
            self.assertLess(replace.call_count, 12)

    def test_failed_commit_restores_old_files_and_removes_new_files(self):
        class FailedCommit(sqlite3.Connection):
            def commit(self):
                raise sqlite3.OperationalError("simulated commit failure")

        connect = sqlite3.connect
        def broken(*args, **kwargs):
            return connect(*args, **kwargs, factory=FailedCommit)

        for update in (False, True):
            with self.subTest(update=update):
                if update:
                    self.db.save_transcript(self.item_id, "old transcript")
                    self.db.save_analysis_markdown(self.item_id, "note", "old analysis")
                    self.db.save_skill(item_id=self.item_id, slug="note", name="note", description="d", markdown="old")
                before = {p: p.read_bytes() for p in (self.root / "archive").rglob("*") if p.is_file()}
                with mock.patch.object(sqlite3, "connect", side_effect=broken):
                    with self.assertRaisesRegex(sqlite3.OperationalError, "commit failure"):
                        self.db.save_transcript(self.item_id, "new")
                    with self.assertRaisesRegex(sqlite3.OperationalError, "commit failure"):
                        self.db.save_analysis_markdown(self.item_id, "note", "new")
                    with self.assertRaisesRegex(sqlite3.OperationalError, "commit failure"):
                        self.db.save_skill(item_id=self.item_id, slug="note", name="note", description="d", markdown="new")
                skill_path = self.db.config.skills_dir / "note" / "SKILL.md"
                self.assertEqual(skill_path.read_bytes() if skill_path.exists() else None, b"old" if update else None)
                after = {p: p.read_bytes() for p in (self.root / "archive").rglob("*") if p.is_file()}
                self.assertEqual(before, after)
                self.assertEqual(bool(self.db.get_item(self.item_id)["transcript_path"]), update)

    def test_cli_shim_resolution(self):
        shim = r"C:\Program Files\Tools\assistant.cmd"
        with (mock.patch.object(os, "name", "nt"),
              mock.patch("favbrain.providers.shutil.which", return_value=shim) as which,
              mock.patch("favbrain.providers.subprocess.run", return_value=SimpleNamespace(returncode=0, stdout="ok")) as run):
            LocalCLIProvider("assistant run").generate("a", "b")
            which.assert_called_once_with("assistant")
            self.assertEqual(run.call_args.args[0], [shim, "run"])
            self.assertFalse(run.call_args.kwargs.get("shell"))

    def test_windows_stdin_fenced_frontmatter_and_relative_path(self):
        text = "\ufeff```markdown\r\n---\r\nname: useful\rdescription: Try it\r\n---\r\n# Steps\r\n```"
        with (mock.patch.object(sys, "stdin", io.StringIO(text)), contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(main(["--data-dir", str(self.root), "save-result", str(self.item_id), "--stdin"]), 0)
        skill = self.db.get_skill_by_slug("useful")
        self.assertIsNotNone(skill)
        blob = Path(skill["export_path"]).read_bytes()
        self.assertEqual(blob, b"---\nname: useful\ndescription: Try it\n---\n# Steps\n")
        meta = json.loads(self.db.get_item(self.item_id)["source_meta_json"])
        self.assertEqual(meta["archive_note_path"], f"archive/notes/{self.item_id}-note.md")

    def test_whisper_one_model_per_media_and_whitelist(self):
        model = mock.Mock()
        model.transcribe.return_value = ([SimpleNamespace(start=0, text="line")], None)
        factory = mock.Mock(return_value=model)
        audio = self.root / "audio.wav"
        audio.touch()
        with (mock.patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=factory)}),
              mock.patch.object(transcribe, "detect_local_asr_backend", return_value="faster_whisper"),
              mock.patch.object(transcribe, "_probe_duration_sec", return_value=3600),
              mock.patch.object(transcribe, "_split_to_wav_chunks", return_value=[audio] * 12),
              mock.patch.dict(os.environ, {"FAVBRAIN_WHISPER_MODEL": "base"})):
            result = transcribe.transcribe_media_to_archive(self.db, self.item_id, local_media_path=audio)
            self.assertIn("[55:00]", self.db.read_transcript(result["transcript_path"]))
            factory.assert_called_once_with("base", device="auto", compute_type="int8")
            self.assertEqual(model.transcribe.call_count, 12)
            del os.environ["FAVBRAIN_WHISPER_MODEL"]
            transcribe.transcribe_media_to_archive(self.db, self.item_id, local_media_path=audio)
            self.assertEqual(factory.call_args.args[0], "small")
            os.environ["FAVBRAIN_WHISPER_MODEL"] = "../untrusted"
            with self.assertRaisesRegex(ValueError, "FAVBRAIN_WHISPER_MODEL"):
                transcribe.transcribe_media_to_archive(self.db, self.item_id, local_media_path=audio)
            self.assertEqual(factory.call_count, 2)


    def test_expired_prepare_lease_is_reclaimed_without_losing_tags(self):
        from favbrain.ai_engine import prepare_item_for_host
        from favbrain.security import FetchResult

        url = "https://example.org/article"
        item = self.db.upsert_item(url=url, source_meta={"tags": ["Review"]})[0]
        self.db.claim_item_for_processing(item["id"], allow_any_status=True)
        page = FetchResult(url, url, 200, "text/html", b"<article>Content for review</article>")
        with (mock.patch("favbrain.ingest.validate_public_url"),
              mock.patch("favbrain.ingest.safe_fetch_bytes", return_value=page)):
            payload = prepare_item_for_host(self.db, item["id"], stale_after_sec=0)
        self.assertEqual(payload["hydration"]["status"], "hydrated")
        self.assertFalse(payload["processing_active"])
        updated = self.db.get_item(item["id"])
        self.assertEqual(updated["status"], "queued")
        self.assertEqual(json.loads(updated["source_meta_json"])["tags"], ["Review"])
