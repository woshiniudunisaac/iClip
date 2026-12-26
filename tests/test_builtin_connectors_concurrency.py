"""Multi-thread concurrency regression tests for BUG-208 (pure handle_request, zero stdio hijack).

Domain: Open-Core Built-in Connectors Thread-Safety & Frozen In-Process Dispatch
IO: In-memory stubs and mock network/CLI hooks only (zero real network, zero real credentials).
Docs: docs/iclip-mac.md.
"""

from __future__ import annotations

import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from favbrain.builtin_connectors.bilibili import connector as bili_conn
from favbrain.builtin_connectors.douyin import connector as dy_conn
from favbrain.builtin_connectors.github import connector as gh_conn
from favbrain.builtin_connectors.x import connector as x_conn
from favbrain.builtin_connectors.xiaohongshu import connector as xhs_conn
from favbrain.builtin_connectors.youtube import connector as yt_conn
from favbrain.connectors import ConnectorExecutionError, ConnectorSpec, _run_builtin_in_process


class _FakeXhsClient:
    def __init__(self, port: int, **kwargs) -> None:
        self.port = port

    def connect(self) -> None:
        time.sleep(0.001)

    def supports_favorites(self) -> bool:
        return True


class TestBuiltinConnectorsConcurrency(unittest.TestCase):
    def test_all_five_connectors_concurrent_handle_request_no_stdio_hijack(self) -> None:
        """Concurrent handle_request calls across all 5 connectors must never mutate sys.stdin/sys.stdout or cross-talk."""
        iterations = 30
        errors: list[str] = []
        stdio_mutations: list[str] = []
        results_by_platform: dict[str, list[dict]] = {
            "bilibili": [],
            "github": [],
            "douyin": [],
            "x": [],
            "xiaohongshu": [],
            "youtube": [],
        }

        def fake_bili_get(url: str, **_kwargs) -> str:
            time.sleep(0.001)
            bvid = url.split("bvid=")[-1].split("&")[0]
            return json.dumps(
                {
                    "code": 0,
                    "data": {
                        "bvid": bvid,
                        "title": f"Bili Title {bvid}",
                        "owner": {"name": "BiliAuthor"},
                        "desc": "Bili desc",
                        "stat": {"like": 42, "view": 100},
                    },
                }
            )

        def fake_gh_json(args: list[str], **_kwargs):
            time.sleep(0.001)
            if args == ["api", "user"]:
                return {"id": 9001, "login": "octo-test", "name": "Octo"}
            return []

        def fake_dy_cli(args: list[str], **_kwargs) -> dict:
            time.sleep(0.001)
            return {"ok": True, "data": {"logged_in": True, "open_id": "dy-open-123"}}

        def fake_x_whoami(_auth_cfg, **_kwargs) -> dict:
            time.sleep(0.001)
            return {
                "account_id": "x-acct-77",
                "rest_id": "77",
                "screen_name": "xtester",
                "name": "X Tester",
                "engine": "graphql",
            }

        sentinel_stdout = io.StringIO()
        sentinel_stdin = io.StringIO("")
        saved_in, saved_out = sys.stdin, sys.stdout
        sys.stdin, sys.stdout = sentinel_stdin, sentinel_stdout
        expected_in_id = id(sys.stdin)
        expected_out_id = id(sys.stdout)
        stop_watch = threading.Event()

        def watch_stdio() -> None:
            while not stop_watch.is_set():
                if id(sys.stdin) != expected_in_id:
                    stdio_mutations.append("sys.stdin mutated during concurrent execution")
                if id(sys.stdout) != expected_out_id:
                    stdio_mutations.append("sys.stdout mutated during concurrent execution")
                time.sleep(0.0005)

        try:
            with (
                mock.patch.object(bili_conn, "_https_get_text", side_effect=fake_bili_get),
                mock.patch.object(gh_conn, "_find_cli_binary", return_value="/usr/bin/gh"),
                mock.patch.object(gh_conn, "_run_gh_json", side_effect=fake_gh_json),
                mock.patch.object(dy_conn, "_find_cli", return_value="/usr/bin/douyin-open-cli"),
                mock.patch.object(dy_conn, "_run_cli", side_effect=fake_dy_cli),
                mock.patch.object(x_conn, "_find_bird", return_value=None),
                mock.patch.object(x_conn, "_read_auth_config", return_value={"auth_token": "tok1234", "ct0": "ct01234"}),
                mock.patch.object(x_conn, "_resolve_whoami", side_effect=fake_x_whoami),
                mock.patch.object(xhs_conn, "LoopbackXhsMCP", _FakeXhsClient),
                mock.patch.object(yt_conn, "_find_cli_binary", return_value="/usr/bin/yt-dlp"),
            ):
                watcher = threading.Thread(target=watch_stdio, daemon=True)
                watcher.start()

                def worker_bili() -> None:
                    for i in range(iterations):
                        bvid = f"BV1AbCdEfG{i:02d}"[:12]
                        resp = bili_conn.handle_request({"action": "fetch_detail", "params": {"work_key": bvid}})
                        if resp.get("ok") is not True or resp.get("data", {}).get("title") != f"Bili Title {bvid}":
                            errors.append(f"bilibili mismatch iter={i}: {resp!r}")
                        results_by_platform["bilibili"].append(resp)

                def worker_gh() -> None:
                    for i in range(iterations):
                        resp = gh_conn.handle_request({"action": "health", "params": {}})
                        if resp.get("ok") is not True or resp.get("data", {}).get("account_id") != "9001:octo-test":
                            errors.append(f"github mismatch iter={i}: {resp!r}")
                        results_by_platform["github"].append(resp)

                def worker_dy() -> None:
                    for i in range(iterations):
                        resp = dy_conn.handle_request({"action": "health", "params": {}})
                        if resp.get("ok") is not True or resp.get("data", {}).get("logged_in") is not True:
                            errors.append(f"douyin mismatch iter={i}: {resp!r}")
                        results_by_platform["douyin"].append(resp)

                def worker_x() -> None:
                    for i in range(iterations):
                        resp = x_conn.handle_request({"action": "health", "params": {}})
                        if resp.get("ok") is not True or resp.get("data", {}).get("account_id") != "x-acct-77":
                            errors.append(f"x mismatch iter={i}: {resp!r}")
                        results_by_platform["x"].append(resp)

                def worker_xhs() -> None:
                    for i in range(iterations):
                        resp = xhs_conn.handle_request(
                            {"action": "health", "params": {"probe_session": False}, "settings": {"endpoint_port": 18060}}
                        )
                        if resp.get("ok") is not True or resp.get("data", {}).get("available") is not True:
                            errors.append(f"xiaohongshu mismatch iter={i}: {resp!r}")
                        results_by_platform["xiaohongshu"].append(resp)

                def worker_yt() -> None:
                    for i in range(iterations):
                        pid = f"PLTestPlaylist{i:04d}"
                        resp = yt_conn.handle_request(
                            {"action": "health", "params": {}, "settings": {"playlist_urls": pid}}
                        )
                        if resp.get("ok") is not True or resp.get("data", {}).get("playlist_count") != 1:
                            errors.append(f"youtube mismatch iter={i}: {resp!r}")
                        results_by_platform["youtube"].append(resp)

                threads = [
                    threading.Thread(target=fn)
                    for fn in (worker_bili, worker_gh, worker_dy, worker_x, worker_xhs, worker_yt)
                ]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=15)
                stop_watch.set()
                watcher.join(timeout=2)

            self.assertEqual(id(sys.stdin), expected_in_id)
            self.assertEqual(id(sys.stdout), expected_out_id)
            leaked = sentinel_stdout.getvalue()
        finally:
            stop_watch.set()
            sys.stdin, sys.stdout = saved_in, saved_out

        self.assertEqual(errors, [])
        self.assertEqual(stdio_mutations, [])
        self.assertEqual(leaked, "", f"Unexpected JSON leaked to real stdout: {leaked!r}")
        for plat, res_list in results_by_platform.items():
            self.assertEqual(len(res_list), iterations, f"{plat} expected {iterations} responses")

    def test_in_process_connector_runner_concurrent_and_timeout_preserve_stdio(self) -> None:
        """_run_builtin_in_process runs concurrently and handles timeouts without touching sys.stdin/sys.stdout."""
        bili_spec = ConnectorSpec(
            id="bilibili-public-cc",
            name="B站",
            platform="bilibili",
            version="1.1.0",
            description="test",
            directory=Path("."),
            entrypoint=Path("connector.py"),
            interpreter="python3",
            args=(),
            capabilities=("health", "fetch_detail"),
            auth_mode="none",
            requires_consent_ack=False,
            consent_label="",
            rate_limit={},
            settings_schema=(),
            builtin=True,
            builtin_module="favbrain.builtin_connectors.bilibili.connector",
        )
        gh_spec = ConnectorSpec(
            id="github-stars",
            name="GitHub",
            platform="github",
            version="1.0.0",
            description="test",
            directory=Path("."),
            entrypoint=Path("connector.py"),
            interpreter="python3",
            args=(),
            capabilities=("health", "auth", "list_favorites", "fetch_detail"),
            auth_mode="cli",
            requires_consent_ack=False,
            consent_label="",
            rate_limit={},
            settings_schema=(),
            builtin=True,
            builtin_module="favbrain.builtin_connectors.github.connector",
        )

        sentinel_stdout = io.StringIO()
        saved_in, saved_out = sys.stdin, sys.stdout
        sys.stdout = sentinel_stdout
        in_id, out_id = id(sys.stdin), id(sys.stdout)
        failures: list[str] = []

        try:
            with mock.patch.object(gh_conn, "_find_cli_binary", return_value="/usr/bin/gh"):
                def run_many(spec: ConnectorSpec, expect_key: str) -> None:
                    for _ in range(25):
                        data = _run_builtin_in_process(
                            spec,
                            "health",
                            {"protocol_version": 1, "action": "health", "params": {"probe_session": False}, "settings": {}},
                            timeout=5.0,
                            cancel_event=None,
                        )
                        if data.get("available") is not True or expect_key not in str(data.get("message", "")):
                            failures.append(f"{spec.id} bad payload: {data!r}")

                t1 = threading.Thread(target=run_many, args=(bili_spec, "公开元数据"))
                t2 = threading.Thread(target=run_many, args=(gh_spec, "gh CLI"))
                t1.start()
                t2.start()
                t1.join(timeout=10)
                t2.join(timeout=10)

            # Timeout path also leaves global stdio untouched
            unblock = threading.Event()

            def slow_bili(_url: str, **_kwargs) -> str:
                unblock.wait(timeout=2.0)
                return json.dumps({"code": 0, "data": {"bvid": "BV1Slow987654", "title": "late"}})

            with mock.patch.object(bili_conn, "_https_get_text", side_effect=slow_bili):
                with self.assertRaises(ConnectorExecutionError) as ctx:
                    _run_builtin_in_process(
                        bili_spec,
                        "fetch_detail",
                        {"protocol_version": 1, "action": "fetch_detail", "params": {"work_key": "BV1Slow987654"}, "settings": {}},
                        timeout=0.15,
                        cancel_event=None,
                    )
                self.assertEqual(ctx.exception.code, "timeout")
                unblock.set()
                time.sleep(0.05)

            self.assertEqual(id(sys.stdin), in_id)
            self.assertEqual(id(sys.stdout), out_id)
            leaked = sentinel_stdout.getvalue()
        finally:
            sys.stdin, sys.stdout = saved_in, saved_out

        self.assertEqual(failures, [])
        self.assertEqual(leaked, "")

    def test_cli_main_thin_shell_stdin_stdout_contract(self) -> None:
        """Each connector's main() CLI entrypoint still reads one stdin JSON line and writes one stdout JSON line."""
        connectors = (bili_conn, dy_conn, gh_conn, x_conn, xhs_conn, yt_conn)
        for mod in connectors:
            buf_out = io.StringIO()
            with (
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"action": "unknown_xyz"}) + "\n")),
                mock.patch.object(sys, "stdout", buf_out),
            ):
                if mod is x_conn:
                    with mock.patch.object(sys, "argv", ["connector.py"]):
                        rc = mod.main()
                else:
                    rc = mod.main()
            self.assertEqual(rc, 1)
            payload = json.loads(buf_out.getvalue().strip())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["error"]["code"], "UNKNOWN_ACTION")

            # Empty stdin returns exit code 1 with INVALID_REQUEST
            buf_empty = io.StringIO()
            with (
                mock.patch.object(sys, "stdin", io.StringIO("")),
                mock.patch.object(sys, "stdout", buf_empty),
            ):
                if mod is x_conn:
                    with mock.patch.object(sys, "argv", ["connector.py"]):
                        rc_empty = mod.main()
                else:
                    rc_empty = mod.main()
            self.assertEqual(rc_empty, 1)
            empty_payload = json.loads(buf_empty.getvalue().strip())
            self.assertFalse(empty_payload["ok"])
            self.assertEqual(empty_payload["error"]["code"], "INVALID_REQUEST")


if __name__ == "__main__":
    unittest.main()
