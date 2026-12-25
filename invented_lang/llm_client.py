"""Minimal OpenAI-compatible HTTP client with remote-spend guard and disk response cache."""

import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv


class LLMClientError(RuntimeError):
    """Raised when configuration, remote-spend guard, HTTP transport, or API payload fails."""


@dataclass(frozen=True)
class LLMConfig:
    """OpenAI-compatible endpoint, budget, and disk cache settings."""

    base_url: str = "http://localhost:11434/v1"
    model: str = "agent-qwen"
    api_key: str = "ollama"
    max_tokens: int = 1024
    timeout_sec: float = 180.0
    cache_dir: Path = Path(".cache/llm_responses")
    allow_remote: bool = False


@dataclass(frozen=True)
class LLMResponse:
    """Single parsed chat completion response plus token/cache metadata."""

    content: str
    finish_reason: str | None
    usage: dict[str, Any]
    elapsed_sec: float
    cache_hit: bool


def load_llm_config(
    *,
    env_file: Path | str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    max_tokens: int | None = None,
    timeout_sec: float | None = None,
    cache_dir: Path | str | None = None,
    allow_remote: bool | None = None,
) -> LLMConfig:
    """Load config from .env / environment variables with explicit CLI/call overrides."""
    load_dotenv(dotenv_path=env_file, override=False)
    resolved_url = (base_url or os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")).strip().rstrip("/")
    resolved_model = (model or os.getenv("LLM_MODEL", "agent-qwen")).strip()
    resolved_key = api_key if api_key is not None else os.getenv("LLM_API_KEY", "ollama")
    resolved_max = max_tokens if max_tokens is not None else int(os.getenv("MAX_OUTPUT_TOKENS", "1024"))
    resolved_timeout = timeout_sec if timeout_sec is not None else float(os.getenv("REQUEST_TIMEOUT", "180"))
    resolved_cache = Path(cache_dir) if cache_dir is not None else Path(os.getenv("RESPONSE_CACHE_DIR", ".cache/llm_responses"))
    resolved_remote = allow_remote if allow_remote is not None else (os.getenv("ALLOW_REMOTE", "") == "1")
    if resolved_max <= 0:
        raise LLMClientError(f"max_tokens must be > 0, got {resolved_max}")
    if resolved_timeout <= 0:
        raise LLMClientError(f"timeout_sec must be > 0, got {resolved_timeout}")
    return LLMConfig(
        base_url=resolved_url,
        model=resolved_model,
        api_key=resolved_key,
        max_tokens=resolved_max,
        timeout_sec=resolved_timeout,
        cache_dir=resolved_cache,
        allow_remote=resolved_remote,
    )


def _is_local_url(base_url: str) -> bool:
    host = (urlparse(base_url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def block_if_remote(base_url: str, *, allow_remote: bool = False) -> None:
    """Refuse non-local endpoints unless ALLOW_REMOTE=1 or explicit opt-in is set."""
    if not _is_local_url(base_url) and not allow_remote:
        raise LLMClientError(
            f"STOP: {base_url} is remote and may spend money. "
            "Set ALLOW_REMOTE=1 (or pass allow_remote=True) only if intentional."
        )


def _cache_key(
    cfg: LLMConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float,
    trial: int,
    llm_seed: int | None,
) -> str:
    canonical = {
        "base_url": cfg.base_url,
        "model": cfg.model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": cfg.max_tokens,
        "trial": trial,
        "llm_seed": llm_seed,
    }
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def chat_completion(
    cfg: LLMConfig,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.6,
    trial: int = 0,
    llm_seed: int | None = None,
    use_cache: bool = True,
    client: httpx.Client | None = None,
) -> LLMResponse:
    """Call /chat/completions with hard max_tokens/timeout limits and disk caching."""
    block_if_remote(cfg.base_url, allow_remote=cfg.allow_remote)

    key = _cache_key(cfg, messages, temperature=temperature, trial=trial, llm_seed=llm_seed)
    cache_path = cfg.cache_dir / f"{key}.json"
    if use_cache and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            return LLMResponse(
                content=str(cached["content"]),
                finish_reason=cached.get("finish_reason"),
                usage=dict(cached.get("usage") or {}),
                elapsed_sec=0.0,
                cache_hit=True,
            )
        except (OSError, ValueError, KeyError):
            pass

    payload: dict[str, Any] = {
        "model": cfg.model,
        "messages": messages,
        "max_tokens": cfg.max_tokens,
        "temperature": temperature,
    }
    if llm_seed is not None:
        payload["seed"] = llm_seed

    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
    }

    t0 = time.monotonic()
    owns_client = client is None
    http = client if client is not None else httpx.Client(timeout=cfg.timeout_sec, trust_env=not _is_local_url(cfg.base_url))
    try:
        resp = http.post(f"{cfg.base_url}/chat/completions", headers=headers, json=payload)
        resp.raise_for_status()
        body = resp.json()
    except httpx.ConnectError as exc:
        raise LLMClientError(f"Connection failed for {cfg.base_url}: {exc}") from exc
    except httpx.TimeoutException as exc:
        raise LLMClientError(f"Request timed out after {cfg.timeout_sec}s: {exc}") from exc
    except httpx.HTTPStatusError as exc:
        snippet = exc.response.text[:500]
        raise LLMClientError(f"HTTP {exc.response.status_code}: {snippet}") from exc
    except ValueError as exc:
        raise LLMClientError(f"Invalid JSON response from server: {exc}") from exc
    finally:
        if owns_client:
            http.close()

    elapsed = time.monotonic() - t0
    try:
        choice = body["choices"][0]
        content = choice["message"].get("content")
        if content is None:
            content = ""
        finish_reason = choice.get("finish_reason")
        usage = dict(body.get("usage") or {})
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMClientError(f"Malformed completion payload: {exc}") from exc

    if use_cache:
        cfg.cache_dir.mkdir(parents=True, exist_ok=True)
        cache_obj = {
            "model": cfg.model,
            "content": str(content),
            "finish_reason": finish_reason,
            "usage": usage,
            "llm_elapsed_sec": round(elapsed, 4),
        }
        tmp_path = cache_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(cache_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_path.replace(cache_path)

    return LLMResponse(
        content=str(content),
        finish_reason=finish_reason,
        usage=usage,
        elapsed_sec=elapsed,
        cache_hit=False,
    )
