"""Multi-provider LLM adapter: local configured AI CLI, optional BYOK APIs, and offline mock.

Domain: AI Provider Abstraction
IO: Delegates `auto` mode to the configured local AI CLI or `CLIPBRAIN_CLI_CMD` (never silently
    calling paid cloud APIs from ambient environment keys); falls back cleanly to deterministic
    offline heuristics (`mock`). Explicit BYOK providers (`openai`, `anthropic`, `gemini`) send
    HTTPS requests only when expressly selected.
Docs: README.md.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from favbrain.config import setting


class LLMProvider(Protocol):
    name: str

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        ...


@dataclass
class OpenAICompatibleProvider:
    api_key: str
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4.1-mini"
    name: str = "openai"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        endpoint = self.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.model,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI-compatible provider returned empty choices")
        return str(choices[0].get("message", {}).get("content", "")).strip()


@dataclass
class AnthropicProvider:
    api_key: str
    model: str = "claude-sonnet-4-6"
    base_url: str = "https://api.anthropic.com/v1"
    name: str = "anthropic"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        endpoint = self.base_url.rstrip("/") + "/messages"
        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        headers = {
            "Content-Type": "application/json",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        blocks = data.get("content") or []
        texts = [str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        return "\n".join(texts).strip()


@dataclass
class GeminiProvider:
    api_key: str
    model: str = "gemini-3-flash"
    name: str = "gemini"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": temperature},
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError("Gemini API returned no candidates")
        parts = candidates[0].get("content", {}).get("parts") or []
        return "\n".join(str(p.get("text", "")) for p in parts if isinstance(p, dict)).strip()


@dataclass
class LocalCLIProvider:
    cli_cmd: str
    name: str = "cli"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        is_windows = os.name == "nt"
        args = shlex.split(self.cli_cmd, posix=not is_windows)
        if is_windows:
            args = [
                a[1:-1] if len(a) >= 2 and a[0] == a[-1] and a[0] in ("'", '"') else a
                for a in args
            ]
        if not args:
            raise ValueError("CLIPBRAIN_CLI_CMD cannot be empty")
        args[0] = shutil.which(args[0]) or args[0]
        combined_prompt = f"{system_prompt}\n\n---\n\n{user_prompt}"
        proc = subprocess.run(
            args,
            input=combined_prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Local CLI provider failed ({proc.returncode}): {proc.stderr.strip()[:300]}")
        return proc.stdout.strip()


@dataclass
class ConfiguredAICLIProvider:
    """Adapter routing provider-protocol calls through the persisted local ai_cli_config."""

    config: dict[str, Any]
    task_key: str = ""
    name: str = "ai_cli"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        del temperature
        from favbrain.ai_cli import run_ai_cli

        combined = f"{system_prompt}\n\n---\n\n{user_prompt}" if system_prompt.strip() else user_prompt
        res = run_ai_cli(combined, config=self.config, task_key=self.task_key)
        return res.output.strip()


@dataclass
class MockHeuristicProvider:
    """Deterministic zero-key provider used as offline fallback and for fast testing."""

    name: str = "mock"

    def generate(self, system_prompt: str, user_prompt: str, *, temperature: float = 0.2) -> str:
        # Mock generation is handled directly by deterministic heuristics in ai_engine.py
        return user_prompt[:500]


HOST_FIRST_HINT = (
    "Tip: In WorkBuddy / Doubao / Claude Code / Cursor you need ZERO API keys — "
    "run `clipbrain prepare <id> --pattern <name>`, analyze with your current host AI, "
    "then run `clipbrain save-result <id> --pattern <name> --stdin` "
    "(or use `CLIPBRAIN_PROVIDER=mock` for offline deterministic testing)."
)


def resolve_provider(
    provider_name: str | None = None,
    *,
    storage: Any | None = None,
    task_key: str = "",
) -> LLMProvider:
    """Resolve an LLM provider from explicit flag, local AI CLI config, or offline mock fallback.

    Safety: `auto` mode NEVER silently activates paid cloud APIs solely because ambient
    `OPENAI_API_KEY` / `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` exist in the process environment.
    Cloud BYOK providers run only when explicitly requested via `--provider` or `CLIPBRAIN_PROVIDER`.
    """
    choice = (provider_name or setting("PROVIDER") or "auto").strip().lower()

    if choice == "mock":
        return MockHeuristicProvider()

    if choice == "ollama":
        # Deprecated compatibility alias for legacy configurations.
        api_key = setting("API_KEY") or "local"
        base_url = setting("BASE_URL") or "http://localhost:11434/v1"
        model = setting("MODEL") or "local-model"
        return OpenAICompatibleProvider(api_key=api_key, base_url=base_url, model=model)

    if choice == "openai":
        api_key = setting("API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
        if not api_key:
            raise ValueError(
                f"OpenAI-compatible provider selected but CLIPBRAIN_API_KEY/OPENAI_API_KEY is not set. {HOST_FIRST_HINT}"
            )
        base_url = setting("BASE_URL") or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        model = setting("MODEL") or os.environ.get("OPENAI_MODEL") or "gpt-4.1-mini"
        return OpenAICompatibleProvider(api_key=api_key, base_url=base_url, model=model)

    if choice == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY") or ""
        if not api_key:
            raise ValueError(
                f"Anthropic provider selected but ANTHROPIC_API_KEY is not set. {HOST_FIRST_HINT}"
            )
        model = os.environ.get("ANTHROPIC_MODEL") or "claude-sonnet-4-6"
        return AnthropicProvider(api_key=api_key, model=model)

    if choice == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY") or ""
        if not api_key:
            raise ValueError(
                f"Gemini provider selected but GEMINI_API_KEY is not set. {HOST_FIRST_HINT}"
            )
        model = os.environ.get("GEMINI_MODEL") or "gemini-3-flash"
        return GeminiProvider(api_key=api_key, model=model)

    if choice == "cli":
        cli_cmd = setting("CLI_CMD") or ""
        if not cli_cmd:
            raise ValueError(
                f"CLI provider selected but CLIPBRAIN_CLI_CMD is not set. {HOST_FIRST_HINT}"
            )
        return LocalCLIProvider(cli_cmd=cli_cmd)

    if choice == "auto":
        if storage is not None:
            from favbrain.ai_cli import get_ai_config, is_ai_ready

            if is_ai_ready(storage):
                return ConfiguredAICLIProvider(config=get_ai_config(storage), task_key=task_key)
        if setting("CLI_CMD"):
            return resolve_provider("cli")
        return MockHeuristicProvider()

    raise ValueError(
        f"Unknown provider: {provider_name!r}. Choose from auto, openai, anthropic, gemini, cli, mock. {HOST_FIRST_HINT}"
    )
