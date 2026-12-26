"""Release checks for both built-in manuals and public-only source coverage.
Domain: offline reader. IO: repository fixtures and disposable folders. Docs: docs/开发文档.md.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from favbrain import __version__, ai_cli, patterns, product_doc
from scripts import build_demo, build_desktop, build_doc_index


class OfflineDocsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = build_doc_index.check_index()

    def test_every_feature_prompt_and_reference_in_bundled_doc(self):
        payload = product_doc.load_product_doc(bundled_only=True)
        self.assertEqual(payload["version"], __version__)
        self.assertEqual(payload["developer"]["source_kind"], "bundled")
        for doc in (payload, payload["developer"]):
            self.assertRegex(doc["updated_at"], r"^20\d\d-\d\d-\d\d$")
            self.assertGreater(len(doc["sections"]), 4)
            self.assertNotIn(str(build_doc_index.ROOT), json.dumps(doc, ensure_ascii=False))
            for sec in doc["sections"]:
                self.assertIn(sec["title"], doc["markdown"].splitlines()[sec["line"] - 1])
        md = payload["markdown"]
        self.assertIn("第一次使用", md)
        for feature, refs in self.index["flows"].items():
            section = md.split("### " + feature + " ", 1)[1].split("</details>", 1)[0]
            self.assertIn("它是怎么工作的", section)
            for source in refs:
                self.assertIn(source, section)
        for i, prompt in enumerate(self.index["prompts"], 1):
            self.assertIn(f"### P-{i:02} {prompt['key']}", md)
            self.assertIn(f"~~~~text\n{prompt['text']}\n~~~~", md)
            self.assertTrue(set(prompt["features"]) <= self.index["flows"].keys())
        self.assertEqual(len(re.findall(r"^\| `G-\d+`", md, re.M)), 21)
        self.assertEqual(len(re.findall(r"^\| `T-\d+`", md, re.M)), 22)

    def test_real_prompt_text_routes_and_source_line(self):
        catalog = {p["key"]: p for p in self.index["prompts"]}
        demo = {p["key"]: p for p in build_demo.examples()["promptDefaults"]}
        for key, spec in ai_cli._PROMPT_META.items():
            self.assertEqual(spec["default_content"], catalog["cli." + key]["text"])
            self.assertEqual(demo[key]["content"], spec["default_content"])
            self.assertEqual(demo[key]["source_status"], "builtin_default")
        for key, pattern in patterns.BUILTIN_PATTERNS.items():
            self.assertEqual(pattern.system_prompt, catalog["pattern." + key]["text"])
        self.assertIn("<user_question>", catalog["chat.context"]["text"])
        self.assertIn("{{question}}", catalog["chat.context"]["text"])
        self.assertIn("{{content}}", catalog["cli.skill_distill"]["text"])
        self.assertIn("Markdown", catalog["host.fact_check"]["text"])
        self.assertIn("外文翻译指令", catalog["cli.translation"]["text"])
        self.assertNotIn("action.unused", catalog)
        source, symbol = catalog["cli.structure"]["ref"].split(" · ")
        path, line = source.split(":")
        self.assertTrue(build_doc_index.source(path).splitlines()[int(line) - 1].startswith(symbol + " ="))
        self.assertEqual(len([s for s in self.index["scripts"] if s.endswith("/connector.py")]), 6)
        self.assertIn("F-15", self.index["scripts"]["favbrain/transcribe.py"])

    def test_index_refuses_missing_file_symbol_templates_and_unlisted_calls(self):
        with self.assertRaises(ValueError):
            build_doc_index.ref("favbrain/no_such_business_file.py", "foo")
        with self.assertRaises(ValueError):
            build_doc_index.ref("favbrain/storage.py", "Storage.no_such_method")
        with self.assertRaises(ValueError):
            build_doc_index.ref("favbrain/web/app.js", "unknownDocHandler")
        with patch.dict(ai_cli._PROMPT_META["structure"], default_content="different"):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build_doc_index.prompt_catalog()
        with patch.dict(ai_cli._PROMPT_META["classify"], placeholders=["unexpected"]):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                build_doc_index.prompt_catalog()
        with self.assertRaisesRegex(ValueError, "AI call sites"):
            build_doc_index._check_calls(set(self.index["scripts"]) - {"favbrain/push_actions.py"})

    def test_desktop_resources_and_missing_or_stale_package_rejected(self):
        args = build_desktop.build_args()
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for name in product_doc.DOC_FILES:
                original = build_doc_index.ROOT / "docs" / name
                self.assertIn(f"{original}{os.pathsep}docs", args)
                (folder / name).write_bytes(original.read_bytes())
            build_doc_index.verify_resources(folder)
            with self.assertRaisesRegex(ValueError, "reader asset"):
                build_doc_index.verify_resources(folder, web_dir=folder / "web")
            for name in product_doc.DOC_FILES:
                target = folder / name
                original = target.read_bytes()
                target.unlink()
                with self.assertRaises(ValueError):
                    build_doc_index.verify_resources(folder)
                target.write_bytes(original + b" ")
                with self.assertRaises(ValueError):
                    build_doc_index.verify_resources(folder)
                target.write_bytes(original)

    def test_no_frozen_fallback_to_checkout_or_environment_content_in_demo(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            custom = root / "custom.md"
            custom.write_text("# SYNTHETIC_OVERRIDE_SENTINEL\n\n## Custom section", "utf-8")
            with patch.dict(os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(custom)}):
                doc = product_doc.load_product_doc()
                self.assertEqual(doc["source_kind"], "custom")
                self.assertNotIn("SYNTHETIC_OVERRIDE_SENTINEL", doc["developer"]["markdown"])
                self.assertNotIn("SYNTHETIC_OVERRIDE_SENTINEL", build_demo.render())
            frozen = root / "Contents" / "Frameworks"
            frozen.mkdir(parents=True)
            docs = frozen.parent / "Resources" / "docs"
            docs.mkdir(parents=True)
            with patch.object(product_doc.sys, "_MEIPASS", str(frozen), create=True):
                missing = product_doc.load_product_doc(bundled_only=True)
                self.assertEqual(missing["source_kind"], "fallback")
                self.assertEqual(missing["developer"]["source_kind"], "fallback")
                for name in product_doc.DOC_FILES:
                    (docs / name).write_bytes((build_doc_index.ROOT / "docs" / name).read_bytes())
                (docs / product_doc.INDEX_FILENAME).write_text('{"version":"wrong"}', "utf-8")
                bad = product_doc.load_product_doc(bundled_only=True)
                self.assertIn("缺少匹配", bad["markdown"])
                self.assertNotIn("P-01 cli", bad["markdown"])
            with self.assertRaises(ValueError):
                product_doc._bundled("../private.md")
            self.assertIsNone(product_doc._read_candidate(build_doc_index.ROOT / "docs" / product_doc.INDEX_FILENAME))

    def test_entry_validation_blocks_disguised_buttons_and_duplicates(self):
        html = build_doc_index.source("favbrain/web/index.html")
        for key in ("docs-btn", "open-product-doc-btn"):
            token = f'id="{key}"'
            self.assertEqual(html.count(token), 1)
            fake = html.replace(token, "data-" + token)
            decoy = f'<button {token}>Fake</button>'
            for reason, value in {
                "data-id": fake,
                "comment": fake + f"<!--{decoy}-->",
                "script": fake + f"<script>const demo = '{decoy}'</script>",
                "attribute": fake + f"<div title='{decoy}'></div>",
                "wrong_tag": fake + f'<span {token}></span>',
                "wrong_button": fake.replace('id="queue-btn"', token),
                "wrong_place": fake + decoy,
                "duplicate": html + decoy,
                "duplicate_attribute": html.replace(token, token + ' id="extra"'),
                "disabled": html.replace(token, token + " disabled"),
                "inert_template": fake.replace("<footer>", f"<footer><template>{decoy}</template>"),
            }.items():
                with self.subTest(key=key, reason=reason), self.assertRaisesRegex(ValueError, key):
                    build_doc_index.validate_doc_entries(value)
        build_doc_index.validate_doc_entries(html.replace('id="docs-btn"', "ID = 'docs-btn'"))
        for key in ("pdoc-software", "pdoc-developer", "product-doc-dialog", "pdoc-content"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                build_doc_index.validate_doc_entries(html.replace(f'id="{key}"', f'data-id="{key}"'))

    def test_entry_gate_precedes_index_write_and_desktop_build(self):
        real = build_doc_index.source
        for key in ("docs-btn", "open-product-doc-btn"):
            def broken(path):
                text = real(path)
                return text.replace(f'id="{key}"', f'data-id="{key}"') if path.endswith("/index.html") else text
            with patch.object(build_doc_index, "source", side_effect=broken), patch.object(Path, "write_text") as write:
                for check in (build_doc_index.check_index, lambda: build_doc_index.check_index(write=True),
                              build_desktop.build_args):
                    with self.subTest(key=key, check=check), self.assertRaisesRegex(ValueError, key):
                        check()
                write.assert_not_called()

    def test_handwritten_reference_validation(self):
        valid = next(p["ref"] for p in self.index["prompts"] if p["key"] == "cli.structure")
        moved = re.sub(r":\d+", ":1", valid)
        for label in ("favbrain/missing.py:100 · noSuchSymbol", "docs/missing.json", "P-99", "F-99",
                      "favbrain/ai_engine.py:999999", "favbrain/../docs/开发文档.md",
                      moved, valid.replace("DEFAULT_STRUCTURE_PROMPT", "noSuchSymbol"),
                      "favbrain/web/app.js:23 · noSuchHandler"):
            with self.subTest(ref=label), self.assertRaises(ValueError):
                build_doc_index.validate_references(f"`{label}`", self.index)
        build_doc_index.validate_references(f"`{valid}` `P-02` `F-16` `docs/文档索引.json`\n"
                                            "~~~~text\n`P-99`\n~~~~", self.index)

    def test_demo_uses_only_checked_root_documents(self):
        # Package-local shadows are valid in a wheel but must never feed the public source demo.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            package = root / "favbrain"
            shadow = package / "docs"
            shadow.mkdir(parents=True)
            marker = "UNLISTED_SYNTHETIC_PACKAGE_DOC"
            for name in product_doc.DOC_FILES:
                text = build_doc_index.source("docs/" + name)
                if name == product_doc.INDEX_FILENAME:
                    data = json.loads(text)
                    data["prompts"][0]["text"] = marker
                    text = json.dumps(data)
                else:
                    text += "\n" + marker
                (shadow / name).write_text(text, encoding="utf-8")
            with patch.object(product_doc, "__file__", str(package / "product_doc.py")), patch.dict(
                    os.environ, {"ICLIP_PRODUCT_DOC_PATH": str(shadow / product_doc.DOC_FILENAME)}):
                self.assertIn(marker, product_doc.load_product_doc(bundled_only=True)["markdown"])
                rendered = build_demo.render()
                self.assertFalse(marker in rendered, "Demo must ignore package-local copies")
                self.assertIn("第一次使用", rendered)
            real = build_doc_index.source
            def stale(path):
                if path == "docs/" + product_doc.INDEX_FILENAME:
                    return (shadow / product_doc.INDEX_FILENAME).read_text(encoding="utf-8")
                return real(path)
            with patch.object(build_doc_index, "source", side_effect=stale), self.assertRaisesRegex(ValueError, "Stale"):
                build_demo.render()
            for name in product_doc.DOC_FILES:
                def missing(path):
                    if path == "docs/" + name:
                        raise ValueError("Missing test file")
                    return real(path)
                with self.subTest(name=name), patch.object(build_doc_index, "source", side_effect=missing), self.assertRaises(ValueError):
                    build_demo.render()

    def test_prompt_copy_matches_index_in_real_reader(self):
        from scripts.verify_iclip_e2e_headless import HeadlessCDP, find_headless_chromium, verify_prompt_copies
        binary = find_headless_chromium()
        if not binary:
            if os.getenv("ICLIP_REQUIRE_DOC_BROWSER") == "1" or os.getenv("ICLIP_E2E_CHROMIUM"):
                self.fail("Headless Chromium missing for mandatory document checks")
            self.skipTest("Provide ICLIP_E2E_CHROMIUM for the offline reader test")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            page = root / "offline.html"
            # Exercise the actual current JS even if the checked-in demo has not been regenerated.
            page.write_text(build_demo.render(), encoding="utf-8")
            browser = HeadlessCDP(binary, root)
            try:
                browser.start()
                browser.navigate(page.as_uri() + "?lang=zh")
                browser.eval_js("document.querySelector('#docs-btn').click()")
                for width, height in [(1280, 860), (390, 844)]:
                    with self.subTest(width=width):
                        browser.set_viewport(width, height)
                        result = verify_prompt_copies(browser, self.index)
                        self.assertFalse(result["errors"], result["errors"])
                        self.assertEqual(result["checked"], len(self.index["prompts"]))
                        self.assertIn("P-02 cli.structure", result["verified"])
                        self.assertIn("P-07 cli.skill_distill", result["verified"])
                browser.set_viewport(1280, 860)
                self.assertTrue(browser.eval_js("""
                    (async () => {
                      const q = selector => document.querySelector(selector);
                      q('#product-doc-close').click();
                      q('#settings-btn').click();
                      q('#tab-ai').click();
                      await new Promise(resolve => setTimeout(resolve, 100));
                      q('[data-ai-tab=prompts]').click();
                      q('#ai-prompt-list summary').click();
                      q('[data-prompt-key=default]').click();
                      const editor = q('#ai-prompt-editor');
                      editor.value = 'DEMO_EDIT_ONLY';
                      editor.dispatchEvent(new Event('input', {bubbles:true}));
                      q('#ai-prompt-save-btn').click();
                      await new Promise(resolve => setTimeout(resolve, 100));
                      const before = q('#ai-prompt-desc').innerText.includes('预览固定使用内置模板') &&
                        q('#toast').textContent.includes('预览固定使用内置模板') &&
                        q('#ai-prompt-badge').innerText.includes('已自定义');
                      q('#settings-dialog').close();
                      q('.open-card').click();
                      await new Promise(resolve => setTimeout(resolve, 100));
                      q('#modal-pattern-select').value = 'default';
                      q('#host-copy').click();
                      await new Promise(resolve => setTimeout(resolve, 100));
                      return before && q('#text-dialog').open && q('#text-heading').innerText === '预览内置提示词' &&
                        !!q('#copy-text').value && !q('#copy-text').value.includes('DEMO_EDIT_ONLY');
                    })()
                """))
                self.assertFalse(browser.external_requests or browser.collect_csp() or browser.exceptions)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
