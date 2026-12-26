"""Tests for Host-First (zero-API-key) prepare + save-result CLI, MCP, concurrency fencing, and offline Whisper paths.
IO: Local fixtures, simulated integrations and isolated storage. See README.md.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from favbrain.ai_engine import prepare_item_for_host, save_host_analysis
from favbrain.cli import build_parser, main as cli_main
from favbrain.config import AppConfig
from favbrain.mcp_server import MCPServer
from favbrain.providers import resolve_provider
from favbrain.security import FetchResult
from favbrain.storage import StaleClaimError, Storage


class TestHostFirstWorkflow(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_path = Path(self.tmp.name)
        self.fake_home = self.tmp_path / "home"
        self.fake_home.mkdir()
        self.data_dir = self.tmp_path / "favbrain_home"
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "HOME": str(self.fake_home),
                "FAVBRAIN_HOME": str(self.data_dir),
                "FAVBRAIN_PROVIDER": "",
                "FAVBRAIN_API_KEY": "",
                "OPENAI_API_KEY": "",
                "ANTHROPIC_API_KEY": "",
                "GEMINI_API_KEY": "",
                "FAVBRAIN_CLI_CMD": "",
            },
            clear=False,
        )
        self.env_patch.start()
        self.config = AppConfig(data_dir=self.data_dir)
        self.storage = Storage(self.config)

    def tearDown(self) -> None:
        self.env_patch.stop()
        self.tmp.cleanup()

    def test_prepare_makes_zero_llm_calls_and_supports_custom_patterns(self) -> None:
        (self.config.patterns_dir / "biz_digest.md").write_text(
            "---\ntitle: Business Digest\ndescription: Extract business model & unit economics\n---\n"
            "Output:\n## Business Model\n## Unit Economics\n## Moat\n",
            encoding="utf-8",
        )
        item, _ = self.storage.upsert_item(
            url="https://example.org/local-first-saas",
            platform="web",
            title="Local-First Tooling Playbook",
            author="Alice",
            raw_text=(
                "Step-by-step workflow checklist for building zero-key local tools. "
                "Always decouple speech-to-text from host reasoning so users need zero API keys."
            ),
        )

        # Patch resolve_provider to fail loudly if prepare ever touches an LLM provider
        with mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("LLM must not be called")):
            payload = prepare_item_for_host(
                self.storage,
                item["id"],
                pattern="biz_digest",
                hydrate=False,
                transcribe=False,
            )

        self.assertEqual(payload["mode"], "host_first")
        self.assertEqual(payload["llm_calls_made"], 0)
        self.assertEqual(payload["pattern"]["name"], "biz_digest")
        self.assertEqual(payload["pattern"]["source"], "custom")
        self.assertIn("## Unit Economics", payload["pattern"]["system_prompt"])
        self.assertIn("decouple speech-to-text", payload["source_text"])
        self.assertIn(f"clipbrain save-result {item['id']} --pattern biz_digest --stdin", payload["write_back"]["cli_stdin_cmd"])

        # CLI prepare (both human-readable and --json)
        out_json = io.StringIO()
        with mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("LLM must not be called")):
            with contextlib.redirect_stdout(out_json):
                rc = cli_main(["--data-dir", str(self.data_dir), "prepare", str(item["id"]), "--pattern", "extract_wisdom", "--no-fetch", "--no-transcribe", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(out_json.getvalue())
        self.assertEqual(parsed["pattern"]["name"], "extract_wisdom")
        self.assertIn("## Core Insights", parsed["pattern"]["system_prompt"])

        out_text = io.StringIO()
        with contextlib.redirect_stdout(out_text):
            rc2 = cli_main(["--data-dir", str(self.data_dir), "prepare", str(item["id"]), "--no-fetch", "--no-transcribe"])
        self.assertEqual(rc2, 0)
        text = out_text.getvalue()
        self.assertIn("Host-First Prepare", text)
        self.assertIn("clipbrain save-result", text)
        self.assertNotIn("ollama", text.lower())

    def test_prepare_local_whisper_offline_and_unavailable_paths(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/podcast-ep-1",
            platform="xiaoyuzhou",
            title="Decoupled Whisper Architecture",
            audio_url="https://cdn.example.org/audio/ep1.mp3",
            duration_sec=2400,
        )

        # Case 1: Whisper backend not installed -> graceful hint with zero Ollama mention
        with mock.patch("favbrain.ai_engine.detect_local_asr_backend", return_value=None):
            payload = prepare_item_for_host(
                self.storage,
                item["id"],
                pattern="default",
                hydrate=False,
                transcribe=True,
            )
        self.assertFalse(payload["transcription"]["ok"])
        self.assertEqual(payload["transcription"]["method"], "unavailable")
        self.assertIn("faster-whisper", payload["transcription"]["message"])
        self.assertNotIn("ollama", payload["transcription"]["message"].lower())
        self.assertEqual(payload["item"]["route"], "podcast_long")
        self.assertIn("## Timestamped Highlights", payload["pattern"]["system_prompt"])

        # Case 2: Local Whisper backend installed -> transcribes offline and emits archived transcript
        def _fake_transcribe(storage: Storage, item_id: int, **kwargs: object) -> dict[str, object]:
            rel = storage.save_transcript(
                item_id,
                "# Transcript\n\n- `[00:05]` Local Whisper runs 100% offline.\n",
                expected_claim_token=kwargs.get("expected_claim_token"),  # type: ignore[arg-type]
            )
            return {"ok": True, "method": "faster_whisper", "transcript_path": rel, "chars": 60, "message": "Transcribed locally."}

        with (
            mock.patch("favbrain.ai_engine.detect_local_asr_backend", return_value="faster_whisper"),
            mock.patch("favbrain.ai_engine.transcribe_media_to_archive", side_effect=_fake_transcribe),
            mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("LLM must not be called")),
        ):
            payload2 = prepare_item_for_host(
                self.storage,
                item["id"],
                pattern="extract_wisdom",
                hydrate=False,
                transcribe=True,
            )
        self.assertTrue(payload2["transcription"]["ok"])
        self.assertEqual(payload2["transcription"]["method"], "faster_whisper")
        self.assertTrue(payload2["item"]["has_transcript"])
        self.assertIn("Local Whisper runs 100% offline.", payload2["source_text"])

    def test_save_result_cli_stdin_and_file_atomic_persistence_and_exports(self) -> None:
        item, _ = self.storage.upsert_item(
            url="local-note://secret-guide.md",
            platform="web",
            title="Repeatable Workflow Guide",
            raw_text="Original notes about building repeatable agent checklists and step-by-step verification.",
            status="failed",
        )
        self.storage.mark_item_status(item["id"], status="failed", error_message="Previous timeout")
        # Lock a custom folder to ensure save-result strictly respects folder_locked=1
        custom_folder = self.storage.create_folder("Pinned Research", icon="📌")
        self.storage.update_item_user_fields(item["id"], folder_id=custom_folder["id"], lock_folder=True)

        host_md = (
            "## Executive Summary\n\n"
            "Use Host-First two-stage decoupling so WorkBuddy and Doubao users run zero-key workflows.\n\n"
            "## Key Takeaways\n\n"
            "- Stage 1 fetches and transcribes locally with Whisper.\n"
            "- Stage 2 uses the host AI directly and writes back atomically.\n\n"
            "## Trust Summary\n\n"
            "- Clean — Verified local workflow steps.\n\n"
            "## Opening Hook Mechanics\n\n"
            "- Contrast zero-key usability against heavy local LLM installs.\n"
        )

        # 1. Via CLI --stdin with --tags, --summary, --json (auto-exports SKILL.md)
        out = io.StringIO()
        with (
            mock.patch("sys.stdin", io.StringIO(host_md)),
            mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("LLM must not be called")),
            contextlib.redirect_stdout(out),
        ):
            rc = cli_main([
                "--data-dir", str(self.data_dir),
                "save-result", str(item["id"]),
                "--pattern", "default",
                "--stdin",
                "--summary", "Host-First zero-key workflow summary",
                "--tags", "host-first,whisper,host-first",
                "--json",
            ])
        self.assertEqual(rc, 0)
        res = json.loads(out.getvalue())
        self.assertEqual(res["provider"], "host_ai")
        self.assertEqual(res["item"]["status"], "ready")
        self.assertEqual(res["item"]["last_error"], "")
        self.assertEqual(res["item"]["folder_id"], custom_folder["id"])
        self.assertEqual(res["item"]["summary"], "Host-First zero-key workflow summary")
        self.assertEqual(res["tags"], ["host-first", "whisper"])
        self.assertIn("Clean — Verified", res["item"]["fact_check_md"])
        self.assertIn("Contrast zero-key", res["item"]["deconstruct_md"])
        self.assertEqual(res["item"]["deconstruct_status"], "done")

        # Verify Markdown archive written atomically with privacy-safe source
        archive_path = Path(res["archive_note_path"])
        self.assertTrue(archive_path.is_file())
        archive_text = archive_path.read_text(encoding="utf-8")
        self.assertIn('tags: ["host-first", "whisper"]', archive_text)
        self.assertIn("local-note://secret-guide.md", archive_text)
        self.assertNotIn(str(self.tmp_path), archive_text)

        # Verify SKILL.md exported
        self.assertIsNotNone(res["skill"])
        skill_path = Path(res["skill"]["export_path"])
        self.assertTrue(skill_path.is_file())
        self.assertTrue(skill_path.read_text(encoding="utf-8").startswith("---\nname: "))

        # 2. Via CLI --content-file with --no-export
        item2, _ = self.storage.upsert_item(
            url="https://example.org/no-export-item",
            platform="web",
            title="Short Note Without Skill Export",
            raw_text="A short workflow guide that should NOT export a skill when --no-export is passed.",
        )
        content_file = self.tmp_path / "analysis.md"
        content_file.write_text("## Core Insights\n\n- Insight one from host AI.\n", encoding="utf-8")
        out2 = io.StringIO()
        with contextlib.redirect_stdout(out2):
            rc2 = cli_main([
                "--data-dir", str(self.data_dir),
                "save-result", str(item2["id"]),
                "--pattern", "extract_wisdom",
                "--content-file", str(content_file),
                "--no-export",
                "--json",
            ])
        self.assertEqual(rc2, 0)
        res2 = json.loads(out2.getvalue())
        self.assertIsNone(res2["skill"])
        self.assertEqual(res2["item"]["status"], "ready")
        self.assertIsNone(self.storage.get_skill_by_item(item2["id"]))

    def test_concurrency_fencing_blocks_overwrite_unless_forced(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/concurrent-item",
            platform="web",
            title="Concurrent Processing Target",
            raw_text="Source content being processed by a background worker.",
        )
        claimed = self.storage.claim_item_for_processing(item["id"], allow_any_status=True)
        assert claimed is not None
        old_token = claimed["claim_token"]
        self.assertTrue(old_token)

        # 1. prepare detects active processing and does not clobber
        prep = prepare_item_for_host(self.storage, item["id"], hydrate=True, transcribe=True)
        self.assertTrue(prep["processing_active"])
        self.assertTrue(self.storage.verify_claim_token(item["id"], old_token))

        # 2. save_host_analysis without force refuses to clobber active worker
        with self.assertRaises(RuntimeError) as ctx:
            save_host_analysis(self.storage, item["id"], "## Core Insights\n\n- Blocked.", pattern="extract_wisdom", force=False)
        self.assertIn("currently processing", str(ctx.exception))
        self.assertTrue(self.storage.verify_claim_token(item["id"], old_token))

        # 3. save_host_analysis with force=True atomically supersedes old worker token
        saved = save_host_analysis(
            self.storage,
            item["id"],
            "## Core Insights\n\n- Explicitly forced host AI result.",
            pattern="extract_wisdom",
            export_skill=False,
            force=True,
        )
        self.assertEqual(saved["item"]["status"], "ready")
        self.assertIn("Explicitly forced", saved["item"]["structured_md"])

        # 4. Old background worker trying to commit with stale token is rejected by fencing!
        with self.assertRaises(StaleClaimError):
            self.storage.save_ai_results(
                item["id"],
                content_route="standard",
                summary="Stale",
                structured_md="Stale overwrite attempt",
                fact_check_md="",
                deconstruct_md="",
                deconstruct_status="skipped",
                status="ready",
                expected_claim_token=old_token,
            )

    def test_mcp_host_first_roundtrip_and_readonly_guard(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/mcp-host-first",
            platform="web",
            title="MCP Host-First Demo",
            raw_text="Build repeatable workflows with prepare_for_host and save_host_analysis.",
        )

        # 1. Read-only MCP allows prepare_for_host, blocks save_host_analysis
        ro_storage = Storage(self.config, read_only=True)
        ro_server = MCPServer(ro_storage)
        ro_prep_resp = ro_server.handle_request({
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "prepare_for_host", "arguments": {"item_id": item["id"], "pattern": "fact_check"}},
        })
        assert ro_prep_resp is not None
        self.assertFalse(ro_prep_resp["result"].get("isError", False))
        ro_prep_payload = json.loads(ro_prep_resp["result"]["content"][0]["text"])
        self.assertEqual(ro_prep_payload["pattern"]["name"], "fact_check")
        self.assertEqual(ro_prep_payload["llm_calls_made"], 0)

        ro_save_resp = ro_server.handle_request({
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {
                "name": "save_host_analysis",
                "arguments": {"item_id": item["id"], "pattern": "fact_check", "content": "## Trust Verdict\n- Clean"},
            },
        })
        assert ro_save_resp is not None
        self.assertTrue(ro_save_resp["result"].get("isError"))
        self.assertIn("--allow-write", ro_save_resp["result"]["content"][0]["text"])

        # 2. Writable MCP completes full prepare_for_host -> save_host_analysis loop
        rw_server = MCPServer(self.storage)
        rw_save_resp = rw_server.handle_request({
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "save_host_analysis",
                "arguments": {
                    "item_id": item["id"],
                    "pattern": "skill_distill",
                    "content": "## Skill Blueprint\n\nHost-First MCP distillation flow.\n\n## Core Steps\n\n1. Call prepare_for_host.\n2. Call save_host_analysis.",
                    "tags": ["mcp", "host-first"],
                    "export_skill": True,
                },
            },
        })
        assert rw_save_resp is not None
        self.assertFalse(rw_save_resp["result"].get("isError", False))
        rw_payload = json.loads(rw_save_resp["result"]["content"][0]["text"])
        self.assertEqual(rw_payload["item"]["status"], "ready")
        self.assertEqual(rw_payload["tags"], ["mcp", "host-first"])
        self.assertIsNotNone(rw_payload["skill"])
        self.assertTrue(Path(rw_payload["skill"]["export_path"]).is_file())

    def test_provider_errors_guide_host_first_and_never_promote_ollama(self) -> None:
        for prov in ("openai", "anthropic", "gemini", "cli", "bogus_provider"):
            with self.subTest(provider=prov):
                with self.assertRaises(ValueError) as ctx:
                    resolve_provider(prov)
                msg = str(ctx.exception)
                self.assertIn("clipbrain prepare", msg)
                self.assertIn("clipbrain save-result", msg)
                self.assertNotIn("ollama", msg.lower())

        # CLI help text must not promote ollama
        help_text = build_parser().format_help()
        self.assertNotIn("ollama", help_text.lower())
        self.assertIn("prepare", help_text)
        self.assertIn("save-result", help_text)

    def test_prepare_hydrates_queued_item_and_save_result_validates_before_claim(self) -> None:
        queued_item, _ = self.storage.upsert_item(
            url="https://example.org/deferred-article",
            platform="web",
            title="https://example.org/deferred-article",
            raw_text="",
            source_meta={"ingest_method": "queue", "needs_fetch": True},
            status="queued",
        )

        def _fake_ingest(storage: Storage, url: str, **kwargs: object) -> dict[str, object]:
            updated, _ = storage.upsert_item(
                url=url,
                canonical_url=queued_item["canonical_url"],
                platform="web",
                title="Hydrated Deferred Article",
                raw_text="Fetched locally via SSRF-checked HTTP with zero LLM API calls.",
                source_meta={"ingest_method": "url"},
                expected_claim_token=kwargs.get("expected_claim_token"),  # type: ignore[arg-type]
            )
            return {"item": updated, "created": False}

        with (
            mock.patch("favbrain.ai_engine.ingest_url", side_effect=_fake_ingest),
            mock.patch("favbrain.ai_engine.resolve_provider", side_effect=AssertionError("LLM must not be called")),
        ):
            prep = prepare_item_for_host(self.storage, queued_item["id"], pattern="default", hydrate=True, transcribe=False)

        self.assertEqual(prep["hydration"]["status"], "hydrated")
        self.assertEqual(prep["item"]["title"], "Hydrated Deferred Article")
        self.assertIn("zero LLM API calls", prep["source_text"])

        # Empty content or bad pattern must fail validation BEFORE claiming/mutating status
        with self.assertRaises(ValueError):
            save_host_analysis(self.storage, queued_item["id"], "   \n  ", pattern="default")
        with self.assertRaises(ValueError):
            save_host_analysis(self.storage, queued_item["id"], "## Summary\nValid", pattern="../bad")
        after_bad = self.storage.get_item(queued_item["id"])
        assert after_bad is not None
        self.assertEqual(after_bad["status"], "queued")

        # Explicit --skill-file override in CLI save-result
        content_file = self.tmp_path / "host_out.md"
        content_file.write_text("## Executive Summary\n\nClean host analysis.\n", encoding="utf-8")
        custom_skill = self.tmp_path / "custom_skill.md"
        custom_skill.write_text(
            "---\nname: custom-host-skill\ndescription: \"Custom skill from host AI\"\n---\n\n# Custom Host Skill\n\n1. Step one.\n",
            encoding="utf-8",
        )
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli_main([
                "--data-dir", str(self.data_dir),
                "save-result", str(queued_item["id"]),
                "--pattern", "default",
                "--content-file", str(content_file),
                "--skill-file", str(custom_skill),
                "--json",
            ])
        self.assertEqual(rc, 0)
        saved = json.loads(out.getvalue())
        self.assertEqual(saved["skill"]["slug"], "custom-host-skill")
        self.assertIn("# Custom Host Skill", Path(saved["skill"]["export_path"]).read_text(encoding="utf-8"))

    def test_mcp_strict_bool_parsing_rejects_string_booleans(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/mcp-bool-guard",
            platform="web",
            title="MCP Strict Bool Target",
            raw_text="Active worker item.",
        )
        claimed = self.storage.claim_item_for_processing(item["id"], allow_any_status=True)
        assert claimed is not None
        active_token = claimed["claim_token"]

        rw_server = MCPServer(self.storage)

        # Native bool False respects active processing guard
        resp_false = rw_server.handle_request({
            "jsonrpc": "2.0",
            "id": 19,
            "method": "tools/call",
            "params": {
                "name": "save_host_analysis",
                "arguments": {
                    "item_id": item["id"],
                    "content": "## Summary\nMust not clobber",
                    "force": False,
                },
            },
        })
        assert resp_false is not None
        self.assertTrue(resp_false["result"].get("isError"))
        self.assertIn("currently processing", resp_false["result"]["content"][0]["text"])
        self.assertTrue(self.storage.verify_claim_token(item["id"], active_token))

        # Non-bool values including string "true", "false", "0", "", ints 0/1 MUST be strictly rejected
        for bad_val in ("true", "false", "FALSE", "0", "", 0, 1, 2, [1], {"a": 1}):
            with self.subTest(bad_force=bad_val):
                resp = rw_server.handle_request({
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "tools/call",
                    "params": {
                        "name": "save_host_analysis",
                        "arguments": {
                            "item_id": item["id"],
                            "content": "## Summary\nInvalid bool",
                            "force": bad_val,
                        },
                    },
                })
                assert resp is not None
                self.assertTrue(resp["result"].get("isError"))
                self.assertIn("must be a boolean", resp["result"]["content"][0]["text"])
                self.assertTrue(self.storage.verify_claim_token(item["id"], active_token))

        # export_skill also rejects string "false"/"true" and accepts native bool False
        item2, _ = self.storage.upsert_item(
            url="https://example.org/mcp-no-export-bool",
            platform="web",
            title="Workflow Guide With Native Bool Export",
            raw_text=("Step-by-step workflow checklist for testing strict bool export. " * 6),
        )
        for bad_exp in ("false", "true"):
            resp_bad = rw_server.handle_request({
                "jsonrpc": "2.0",
                "id": 22,
                "method": "tools/call",
                "params": {
                    "name": "save_host_analysis",
                    "arguments": {
                        "item_id": item2["id"],
                        "pattern": "skill_distill",
                        "content": "## Skill Blueprint\nBad string bool.",
                        "export_skill": bad_exp,
                    },
                },
            })
            assert resp_bad is not None
            self.assertTrue(resp_bad["result"].get("isError"))
            self.assertIn("must be a boolean", resp_bad["result"]["content"][0]["text"])

        resp_ok = rw_server.handle_request({
            "jsonrpc": "2.0",
            "id": 23,
            "method": "tools/call",
            "params": {
                "name": "save_host_analysis",
                "arguments": {
                    "item_id": item2["id"],
                    "pattern": "skill_distill",
                    "content": "## Skill Blueprint\nShould not export.",
                    "export_skill": False,
                },
            },
        })
        assert resp_ok is not None
        self.assertFalse(resp_ok["result"].get("isError", False))
        payload_ok = json.loads(resp_ok["result"]["content"][0]["text"])
        self.assertIsNone(payload_ok["skill"])
        self.assertIsNone(self.storage.get_skill_by_item(item2["id"]))

    def test_prepare_lease_fencing_blocks_concurrent_transcript_overwrite(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/race-podcast",
            platform="xiaoyuzhou",
            title="Concurrent Transcript Race",
            audio_url="https://cdn.example.org/race.mp3",
            duration_sec=2100,
        )

        # Simulate another worker preempting the lease and saving a newer transcript mid-prepare
        def _racy_transcribe(storage: Storage, item_id: int, **kwargs: object) -> dict[str, object]:
            stale_token = kwargs.get("expected_claim_token")
            self.assertTrue(stale_token, "prepare must pass claim_token to transcribe_media_to_archive")
            # Another worker forcibly takes over and writes the authoritative transcript
            other = storage.claim_item_for_processing(item_id, allow_any_status=True, force=True)
            assert other is not None
            storage.save_transcript(
                item_id,
                "# Transcript\n\n- `[00:01]` Authoritative worker transcript.\n",
                expected_claim_token=other["claim_token"],
            )
            # Now prepare's stale token tries to write -> MUST raise StaleClaimError!
            storage.save_transcript(
                item_id,
                "# Transcript\n\n- `[00:01]` Stale prepare overwrite.\n",
                expected_claim_token=str(stale_token),
            )
            return {"ok": True, "method": "faster_whisper"}

        with (
            mock.patch("favbrain.ai_engine.detect_local_asr_backend", return_value="faster_whisper"),
            mock.patch("favbrain.ai_engine.transcribe_media_to_archive", side_effect=_racy_transcribe),
        ):
            prep = prepare_item_for_host(self.storage, item["id"], hydrate=False, transcribe=True)

        self.assertTrue(prep["processing_active"])
        self.assertEqual(prep["transcription"]["method"], "skipped_processing")
        self.assertIn("Authoritative worker transcript.", prep["source_text"])
        self.assertNotIn("Stale prepare overwrite.", prep["source_text"])

        # Direct un-fenced save_transcript must also refuse to overwrite an actively processing item
        with self.assertRaises(StaleClaimError):
            self.storage.save_transcript(item["id"], "# Transcript\n\nUnfenced overwrite attempt.\n")
        current = self.storage.get_item(item["id"], include_transcript=True)
        assert current is not None
        self.assertIn("Authoritative worker transcript.", current.get("transcript_md", ""))

    def test_prepare_no_transcribe_makes_zero_audio_downloads(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/podcast-page",
            platform="web",
            title="https://example.org/podcast-page",
            raw_text="",
            source_meta={"ingest_method": "queue", "needs_fetch": True},
            status="queued",
        )
        html_body = (
            "<html><head>"
            "<title>Podcast Episode Page</title>"
            '<meta property="og:audio" content="https://cdn.example.org/ep99.mp3" />'
            "</head><body><p>Episode show notes captured without downloading audio.</p></body></html>"
        ).encode("utf-8")
        fake_resp = FetchResult(
            url="https://example.org/podcast-page",
            final_url="https://example.org/podcast-page",
            status=200,
            content_type="text/html; charset=utf-8",
            body=html_body,
        )

        with (
            mock.patch("favbrain.ingest.validate_public_url", return_value=None),
            mock.patch("favbrain.ingest.safe_fetch_bytes", return_value=fake_resp),
            mock.patch("favbrain.ingest.transcribe_media_to_archive", side_effect=AssertionError("ingest must not transcribe when --no-transcribe")),
            mock.patch("favbrain.transcribe._stream_download_media", side_effect=AssertionError("must not download audio when --no-transcribe")),
            mock.patch("favbrain.ai_engine.transcribe_media_to_archive", side_effect=AssertionError("prepare must not transcribe when --no-transcribe")),
            mock.patch("favbrain.ai_engine.detect_local_asr_backend", return_value="faster_whisper"),
        ):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = cli_main([
                    "--data-dir", str(self.data_dir),
                    "prepare", str(item["id"]),
                    "--no-transcribe",
                    "--json",
                ])

        self.assertEqual(rc, 0)
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["hydration"]["status"], "hydrated")
        self.assertEqual(payload["transcription"]["method"], "skipped_by_flag")
        self.assertIn("Episode show notes captured", payload["source_text"])
        self.assertEqual(payload["item"]["status"], "queued")

    def test_export_failure_rolls_back_split_state_and_yaml_escapes_windows_path(self) -> None:
        # Part A: Windows path C:\project in title & tags produces strictly valid YAML 1.2
        win_title = r'Migrate C:\project\new_app "quoted" guide'
        item, _ = self.storage.upsert_item(
            url="https://example.org/win-yaml-test",
            platform="web",
            title=win_title,
            raw_text="Step-by-step workflow checklist for migrating C:\\project\\new_app cleanly.",
        )
        saved = save_host_analysis(
            self.storage,
            item["id"],
            "## Skill Blueprint\n\nMigrate `C:\\project\\new_app` with zero broken paths.\n",
            pattern="skill_distill",
            tags=[r"C:\project", "windows"],
            export_skill=True,
        )
        archive_text = Path(saved["archive_note_path"]).read_text(encoding="utf-8")
        skill_text = Path(saved["skill"]["export_path"]).read_text(encoding="utf-8")
        self.assertIn(r'C:\\project\\new_app', archive_text)
        self.assertIn(r'C:\\project\\new_app', skill_text)

        ruby = shutil.which("ruby")
        if ruby:
            for label, md_text in (("archive_note", archive_text), ("skill_md", skill_text)):
                m = re.match(r"^---\n(.*?)\n---\n", md_text, flags=re.DOTALL)
                self.assertIsNotNone(m, f"Missing YAML frontmatter in {label}")
                proc = subprocess.run(
                    [ruby, "-ryaml", "-rjson", "-e", "puts JSON.generate(YAML.safe_load(STDIN.read))"],
                    input=m.group(1),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=True,
                )
                parsed = json.loads(proc.stdout)
                if label == "archive_note":
                    self.assertEqual(parsed["title"], win_title)
                    self.assertEqual(parsed["tags"], [r"C:\project", "windows"])
                else:
                    self.assertIn(win_title, parsed["description"])

        # Part B1: Failure during save_skill leaves ZERO orphan archive note on disk
        item_b1, _ = self.storage.upsert_item(
            url="https://example.org/split-state-skill-fail",
            platform="web",
            title="Skill Export Failure Test",
            raw_text="Workflow checklist for failure atomicity.",
        )
        expected_note_b1 = self.storage.resolve_analysis_note_path(item_b1["id"], item_b1["title"])
        with mock.patch.object(self.storage, "save_skill", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                save_host_analysis(
                    self.storage,
                    item_b1["id"],
                    "## Skill Blueprint\n\nFails during skill export.",
                    pattern="skill_distill",
                    export_skill=True,
                )
        self.assertFalse(expected_note_b1.exists(), "Orphan archive note must not exist after save_skill failure")
        reloaded_b1 = self.storage.get_item(item_b1["id"])
        assert reloaded_b1 is not None
        self.assertEqual(reloaded_b1["status"], "failed")
        self.assertIsNone(self.storage.get_skill_by_item(item_b1["id"]))

        # Part B2: Failure during save_ai_results rolls back BOTH archive note AND skill row/file
        item_b2, _ = self.storage.upsert_item(
            url="https://example.org/split-state-db-fail",
            platform="web",
            title="DB Commit Failure Rollback Test",
            raw_text="Workflow checklist for rollback verification.",
        )
        expected_note_b2 = self.storage.resolve_analysis_note_path(item_b2["id"], item_b2["title"])
        with mock.patch.object(self.storage, "save_ai_results", side_effect=RuntimeError("db write failed")):
            with self.assertRaises(RuntimeError):
                save_host_analysis(
                    self.storage,
                    item_b2["id"],
                    "## Skill Blueprint\n\nFails during final DB commit.",
                    pattern="skill_distill",
                    export_skill=True,
                )
        self.assertFalse(expected_note_b2.exists(), "Archive note must be rolled back when save_ai_results fails")
        self.assertIsNone(self.storage.get_skill_by_item(item_b2["id"]), "Skill DB row must be rolled back on failure")
        self.assertFalse(
            (self.config.skills_dir / "db-commit-failure-rollback-test" / "SKILL.md").exists(),
            "Exported SKILL.md must be rolled back on failure",
        )

    def test_default_archive_and_skills_root_symlink_escape_blocked(self) -> None:
        outside_dir = self.tmp_path / "outside_escape"
        outside_dir.mkdir()
        item, _ = self.storage.upsert_item(
            url="https://example.org/symlink-escape",
            platform="web",
            title="Symlink Escape Guard",
            raw_text="Testing default archive root symlink confinement.",
        )

        # 1. Replace default archive/notes with symlink escaping data_dir
        notes_dir = self.config.notes_dir
        if notes_dir.exists():
            shutil.rmtree(notes_dir)
        notes_dir.symlink_to(outside_dir)
        with self.assertRaises(ValueError) as ctx_note:
            save_host_analysis(self.storage, item["id"], "## Summary\nBlocked.", pattern="default", export_skill=False)
        self.assertIn("escapes workspace data_dir", str(ctx_note.exception))
        self.assertEqual(list(outside_dir.iterdir()), [])
        notes_dir.unlink()
        notes_dir.mkdir(parents=True, exist_ok=True)

        # 2. Replace default skills dir with symlink escaping data_dir
        skills_dir = self.config.skills_dir
        if skills_dir.exists():
            shutil.rmtree(skills_dir)
        skills_dir.symlink_to(outside_dir)
        with self.assertRaises(ValueError) as ctx_skill:
            self.storage.save_skill(
                item_id=item["id"],
                slug="escape-skill",
                name="escape-skill",
                description="Should be blocked",
                markdown="---\nname: escape-skill\ndescription: blocked\n---\n# Blocked\n",
            )
        self.assertIn("escapes workspace data_dir", str(ctx_skill.exception))
        self.assertEqual(list(outside_dir.iterdir()), [])
        skills_dir.unlink()
        skills_dir.mkdir(parents=True, exist_ok=True)

        # 3. Replace default archive/transcripts with symlink escaping data_dir
        tr_dir = self.config.transcripts_dir
        if tr_dir.exists():
            shutil.rmtree(tr_dir)
        tr_dir.symlink_to(outside_dir)
        with self.assertRaises(ValueError) as ctx_tr:
            self.storage.save_transcript(item["id"], "# Transcript\nShould be blocked.\n")
        self.assertIn("escapes workspace data_dir", str(ctx_tr.exception))
        self.assertEqual(list(outside_dir.iterdir()), [])

    def test_save_skill_sql_before_update_abort_preserves_disk_and_db(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/sql-abort-skill",
            platform="web",
            title="SQL Abort Skill Guard",
            raw_text="Workflow checklist for testing SQL ABORT disk consistency.",
        )
        orig_md = "---\nname: sql-abort-skill-guard\ndescription: \"Original v1\"\n---\n\n# Original v1\n"
        first = self.storage.save_skill(
            item_id=item["id"],
            slug="sql-abort-skill-guard",
            name="sql-abort-skill-guard",
            description="Original v1",
            markdown=orig_md,
        )
        skill_path = Path(first["export_path"])
        self.assertEqual(skill_path.read_text(encoding="utf-8"), orig_md)

        # Install a BEFORE UPDATE trigger on skills that raises ABORT
        with self.storage.connect() as conn:
            conn.execute(
                """
                CREATE TRIGGER abort_skills_update
                BEFORE UPDATE ON skills
                BEGIN
                    SELECT RAISE(ABORT, 'simulated skills update abort');
                END;
                """
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.storage.save_skill(
                item_id=item["id"],
                slug="sql-abort-skill-guard",
                name="sql-abort-skill-guard",
                description="Broken v2",
                markdown="---\nname: sql-abort-skill-guard\ndescription: \"Broken v2\"\n---\n\n# Broken v2\n",
            )

        # Disk SKILL.md and SQLite row MUST both remain intact at Original v1
        self.assertEqual(skill_path.read_text(encoding="utf-8"), orig_md)
        stored = self.storage.get_skill_by_item(item["id"])
        assert stored is not None
        self.assertEqual(stored["markdown"], orig_md)
        self.assertEqual(stored["description"], "Original v1")

    def test_stale_rollback_aborts_after_concurrent_force_takeover(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/force-takeover-rollback",
            platform="web",
            title="Concurrent Force Takeover Guard",
            raw_text="Step-by-step workflow checklist for concurrent force takeover.",
        )
        other_storage = Storage(self.config)
        real_save_note = self.storage.save_analysis_markdown

        def _preempted_save_note(item_id: int, slug: str, markdown_text: str, *, expected_claim_token: str | None = None) -> Path:
            # Another connection forcefully takes over and completes a newer save_host_analysis
            other_storage.save_host_analysis_result = save_host_analysis(  # type: ignore[attr-defined]
                other_storage,
                item_id,
                "## Skill Blueprint\n\nAuthoritative Winner B analysis.\n",
                pattern="skill_distill",
                summary="Winner B summary",
                export_skill=True,
                force=True,
            )
            # Now stale connection A hits a generic OSError -> rollback MUST verify claim_token & raise StaleClaimError!
            raise OSError("transient disk error on stale connection A")

        with mock.patch.object(self.storage, "save_analysis_markdown", side_effect=_preempted_save_note):
            with self.assertRaises(StaleClaimError):
                save_host_analysis(
                    self.storage,
                    item["id"],
                    "## Skill Blueprint\n\nStale Loser A analysis.\n",
                    pattern="skill_distill",
                    summary="Loser A summary",
                    export_skill=True,
                )

        # Winner B's DB state, archive note, AND SKILL.md MUST remain 100% untouched!
        winner_res = other_storage.save_host_analysis_result  # type: ignore[attr-defined]
        final_item = self.storage.get_item(item["id"])
        assert final_item is not None
        self.assertEqual(final_item["status"], "ready")
        self.assertEqual(final_item["summary"], "Winner B summary")
        self.assertIn("Authoritative Winner B", final_item["structured_md"])

        winner_note = Path(winner_res["archive_note_path"])
        self.assertTrue(winner_note.is_file())
        self.assertIn("Authoritative Winner B", winner_note.read_text(encoding="utf-8"))

        final_skill = self.storage.get_skill_by_item(item["id"])
        assert final_skill is not None
        self.assertIn("Authoritative Winner B", final_skill["markdown"])
        self.assertIn("Authoritative Winner B", Path(final_skill["export_path"]).read_text(encoding="utf-8"))
        # Suppress unused variable lint
        self.assertIsNotNone(real_save_note)

    def test_prepare_snapshots_baseline_inside_claim_transaction(self) -> None:
        item, _ = self.storage.upsert_item(
            url="https://example.org/concurrent-baseline",
            platform="xiaoyuzhou",
            title="Baseline Snapshot Race",
            audio_url="https://cdn.example.org/ep-race.mp3",
            duration_sec=2200,
            status="queued",
            pattern="default",
        )
        other_storage = Storage(self.config)
        real_claim = self.storage.claim_item_for_processing
        injected_once = {"done": False}

        def _claim_after_concurrent_ready(item_id: int, **kwargs: object) -> dict[str, object] | None:
            if not injected_once["done"]:
                injected_once["done"] = True
                # Between prepare's initial get_item (queued/default) and claim_item_for_processing,
                # another connection completes analysis as ready/fact_check!
                save_host_analysis(
                    other_storage,
                    item_id,
                    "## Trust Verdict\n\n- Clean verified concurrently.\n",
                    pattern="fact_check",
                    export_skill=False,
                )
            return real_claim(item_id, **kwargs)  # type: ignore[arg-type]

        def _fake_transcribe(storage: Storage, item_id: int, **kwargs: object) -> dict[str, object]:
            rel = storage.save_transcript(
                item_id,
                "# Transcript\n\n- `[00:02]` Fresh transcript.\n",
                expected_claim_token=kwargs.get("expected_claim_token"),  # type: ignore[arg-type]
            )
            return {"ok": True, "method": "faster_whisper", "transcript_path": rel, "chars": 40, "message": "ok"}

        with (
            mock.patch.object(self.storage, "claim_item_for_processing", side_effect=_claim_after_concurrent_ready),
            mock.patch("favbrain.ai_engine.detect_local_asr_backend", return_value="faster_whisper"),
            mock.patch("favbrain.ai_engine.transcribe_media_to_archive", side_effect=_fake_transcribe),
        ):
            prep = prepare_item_for_host(self.storage, item["id"], hydrate=False, transcribe=True)

        # Item MUST remain ready/fact_check (NEVER reverted to stale queued/default!)
        after = self.storage.get_item(item["id"], include_transcript=True)
        assert after is not None
        self.assertEqual(after["status"], "ready")
        self.assertEqual(after["pattern"], "fact_check")
        self.assertEqual(prep["item"]["status"], "ready")
        self.assertEqual(prep["item"]["pattern"], "fact_check")


if __name__ == "__main__":
    unittest.main()
