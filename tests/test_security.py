"""Unit tests for SSRF validation and redirect safety.
IO: URL literals and simulated DNS. See README.md.
Docs: README.md.
"""

from __future__ import annotations

import unittest
import urllib.request

from favbrain.security import SSRFError, _SafeRedirectHandler, validate_public_url


class TestSSRFValidator(unittest.TestCase):
    def test_blocks_loopback_private_link_local_and_schemes(self) -> None:
        blocked = [
            "http://127.0.0.1/admin",
            "http://127.0.0.1:8765/api/overview",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal",
            "http://192.168.1.1/",
            "http://[::1]/",
            "http://localhost/secret",
            "file:///etc/passwd",
            "ftp://example.com/file",
            "http://user:pass@[2606:4700:4700::1111]/",
        ]
        for url in blocked:
            with self.subTest(url=url):
                with self.assertRaises(SSRFError):
                    validate_public_url(url)

    def test_blocks_dns_resolving_to_private_ip(self) -> None:
        def fake_resolver(host: str, port: int) -> list[str]:
            return ["10.1.2.3"]

        with self.assertRaises(SSRFError):
            validate_public_url("https://rebind.example.com/article", resolver=fake_resolver)

    def test_allows_public_ip_resolution(self) -> None:
        def public_resolver(host: str, port: int) -> list[str]:
            return ["93.184.216.34"]

        parsed = validate_public_url("https://example.org/guide", resolver=public_resolver)
        self.assertEqual(parsed.hostname, "example.org")

    def test_blocks_redirect_to_private_ip(self) -> None:
        def mixed_resolver(host: str, port: int) -> list[str]:
            if host == "public.example.org":
                return ["93.184.216.34"]
            return ["127.0.0.1"]

        handler = _SafeRedirectHandler(resolver=mixed_resolver)
        req = urllib.request.Request("https://public.example.org/start")
        with self.assertRaises(SSRFError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/")
        with self.assertRaises(SSRFError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://internal.example.org/admin")

    def test_allows_fake_ip_for_public_domains_only(self) -> None:
        def fake_ip_resolver(host: str, port: int) -> list[str]:
            return ["198.18.0.15"]

        parsed = validate_public_url("https://www.bilibili.com/video/BV1xx411c7mD", resolver=fake_ip_resolver)
        self.assertEqual(parsed.hostname, "www.bilibili.com")

        # Bare Fake-IP literals and local hostnames MUST remain blocked.
        for blocked in (
            "http://198.18.0.1/",
            "http://198.18.10.2/admin",
            "https://internal.local/test",
            "http://localhost./test",
            "http://intranet/test",
        ):
            with self.subTest(blocked=blocked):
                with self.assertRaises(SSRFError):
                    validate_public_url(blocked, resolver=fake_ip_resolver)

        # Public domains resolving to real private/loopback/link-local ranges stay blocked.
        for bad_ip in ("127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.10", "169.254.169.254", "::1", "fc00::1", "fe80::1"):
            with self.subTest(bad_ip=bad_ip):
                with self.assertRaises(SSRFError):
                    validate_public_url("https://example.com/page", resolver=lambda _h, _p, _ip=bad_ip: [_ip])


if __name__ == "__main__":
    unittest.main()
