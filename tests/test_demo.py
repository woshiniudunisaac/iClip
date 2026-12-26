"""Ensure the standalone demo cannot drift from the packaged interface.
IO: regenerate from isolated fixtures and compare release bytes. Docs: docs/guide.md.
"""

import unittest
from unittest.mock import patch

from scripts.build_demo import OUTPUT, render


class DemoTests(unittest.TestCase):
    def test_checked_in_artifact_matches_the_shared_ui(self):
        with patch("socket.getaddrinfo", side_effect=AssertionError("No network")), \
             patch("favbrain.config.AppConfig.from_env", side_effect=AssertionError("No user library")):
            self.assertEqual(OUTPUT.read_text("utf-8"), render(), "Regenerate with python scripts/build_demo.py")

    def test_offline_sources_and_bilingual_examples(self):
        html = OUTPUT.read_text("utf-8")
        self.assertNotIn('src="/static/', html)
        self.assertIn("connect-src 'none'", html)
        self.assertNotRegex(html, r'<(?:script|img|link)\b[^>]+(?:src|href)="https?:')
        for marker in ("Context Hygiene Playbook", "小红书干货", "personal-note", "host-copy", "memoryLibrary("):
            self.assertIn(marker, html)
        for key in ("skill_export_path", "transcript_path", "claim_token", "source_meta_json"):
            self.assertNotIn(key, html)

    def test_search_composition_defers_until_commit(self):
        import shutil
        import subprocess
        from scripts.build_demo import WEB_DIR

        if not shutil.which("node"):
            self.skipTest("Node required for event harness")
        program = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
const source = fs.readFileSync(process.argv[1], "utf8");
const search = source.slice(source.indexOf("function setupSearch("),source.indexOf("async function boot("));
const input = new EventTarget();
let timer, requests = 0;
vm.runInNewContext(search + "\nsetupSearch(input)", {
  document: new EventTarget(), input, state: {page:2}, error: () => {},
  setTimeout(fn) { timer = fn; return 1; }, clearTimeout() { timer = null; },
  async loadItems() { requests++; },
});
input.oninput({isComposing:false});
assert(timer);
input.dispatchEvent(new Event("compositionstart"));
input.oninput({isComposing:false});
assert(!timer);
input.dispatchEvent(new Event("compositionend"));
timer();
assert.equal(requests,1);
"""
        subprocess.run(["node", "-e", program, str(WEB_DIR / "app.js")], check=True, timeout=10)
