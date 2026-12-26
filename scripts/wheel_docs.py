"""Wheel packaging of fixed offline reader files only.
Domain: distribution. IO: releases verified repository docs into build_lib. Docs: docs/开发文档.md.
"""
from pathlib import Path
import sys

from setuptools.command.build_py import build_py


class BuildPy(build_py):
    def run(self):
        super().run()
        root = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(root))
        from scripts.build_doc_index import DOC_FILES, check_index, verify_resources

        check_index()
        dest = Path(self.build_lib) / "favbrain" / "docs"
        dest.mkdir(parents=True, exist_ok=True)
        for name in DOC_FILES:
            self.copy_file(str(root / "docs" / name), str(dest / name))
        verify_resources(dest, web_dir=dest.parent / "web")
