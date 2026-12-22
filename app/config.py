"""Runtime configuration and LLM credential resolution."""

from __future__ import annotations

import os
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
SANDBOX_DIR = DATA_DIR / "sandbox"
DB_PATH = DATA_DIR / "app.db"
STATIC_DIR = Path(__file__).resolve().parent / "static"

for _d in (DATA_DIR, UPLOAD_DIR, SANDBOX_DIR):
    _d.mkdir(parents=True, exist_ok=True)

HOST = os.getenv("APP_HOST", "0.0.0.0")
PORT = int(os.getenv("APP_PORT", "12000"))

DEFAULT_MODEL = os.getenv("LLM_MODEL", "openhands_Default")

# The UI can be hosted elsewhere (GitHub Pages), so the API answers cross-origin.
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("NARA_ALLOWED_ORIGINS", "*").split(",")
    if origin.strip()
]
REQUEST_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "300"))
MAX_AGENT_STEPS = int(os.getenv("AGENT_MAX_STEPS", "4"))

MODEL_CACHE_TTL = float(os.getenv("MODEL_CACHE_TTL", "21600"))
MODEL_PREFLIGHT = os.getenv("MODEL_PREFLIGHT", "1").lower() not in ("0", "false", "no")
PREFLIGHT_TIMEOUT = float(os.getenv("MODEL_PREFLIGHT_TIMEOUT", "30"))

SESSION_HEADER = "X-Session-API-Key"

_KEY_CACHE: dict[str, object] = {"key": None, "expires": 0.0}


def _read_agent_server_key() -> str | None:
    """Find the local OpenHands agent-server session key.

    The runtime starts `openhands-agent-server` with SESSION_API_KEY in its
    environment. That server exposes an OpenAI-compatible /v1 endpoint which
    already holds the provider credential, so this short-lived session key is
    all we need - provider secrets are never read or stored.
    """
    proc = Path("/proc")
    if not proc.is_dir():
        return None
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\0", b" ")
            if b"openhands-agent-server" not in cmdline:
                continue
            environ = (entry / "environ").read_bytes().split(b"\0")
        except (OSError, PermissionError):
            continue
        for item in environ:
            if item.startswith(b"SESSION_API_KEY="):
                value = item.split(b"=", 1)[1].decode().strip()
                if value:
                    return value
    return None


def _read_key_file() -> str | None:
    candidates = [
        Path.home() / ".openhands" / "agent-canvas" / "api-key.txt",
        DATA_DIR / "session-key.txt",
    ]
    for path in candidates:
        try:
            value = path.read_text().strip()
            if value:
                return value
        except OSError:
            continue
    return None


def llm_base_url() -> str:
    explicit = os.getenv("LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL")
    if explicit:
        return explicit.rstrip("/")
    return f"http://127.0.0.1:{os.getenv('AGENT_SERVER_PORT', '60000')}/v1"


def llm_credentials(force_refresh: bool = False) -> tuple[str, str]:
    """Return (base_url, api_key) for the OpenAI-compatible LLM endpoint."""
    base = llm_base_url()
    static_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if static_key:
        return base, static_key

    now = time.time()
    cached = _KEY_CACHE.get("key")
    if cached and not force_refresh and now < float(_KEY_CACHE.get("expires", 0)):
        return base, str(cached)

    key = os.getenv("SESSION_API_KEY") or _read_agent_server_key() or _read_key_file()
    if not key:
        raise RuntimeError(
            "Kunci LLM tidak ditemukan. Set LLM_API_KEY/SESSION_API_KEY, "
            "atau jalankan di dalam runtime OpenHands."
        )
    _KEY_CACHE["key"] = key
    _KEY_CACHE["expires"] = now + 300
    return base, key


def llm_headers() -> dict[str, str]:
    _, key = llm_credentials()
    return {
        "Content-Type": "application/json",
        SESSION_HEADER: key,
        "Authorization": f"Bearer {key}",
    }
