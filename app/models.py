"""Model catalog.

The runtime advertises every saved profile, but a profile whose provider key
cannot reach its model still answers ``500`` on the first chat - so a picker
built from ``/v1/models`` is full of models that never work. Each profile is
pre-flighted first (a 1-token ping, no agent run, no conversation), and only
models that answer are offered.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

import httpx

from .config import (
    DATA_DIR,
    DEFAULT_MODEL,
    MODEL_CACHE_TTL,
    MODEL_PREFLIGHT,
    PREFLIGHT_TIMEOUT,
    llm_credentials,
)

log = logging.getLogger("nara.models")

CATALOG_PATH = DATA_DIR / "models.json"
PREFLIGHT_CONCURRENCY = 6
RUNTIME_PREFIX = "openhands_"

_cache: dict[str, Any] = {"items": [], "ts": 0.0}
_lock = asyncio.Lock()


def model_label(model_id: str, provider_model: str | None = None) -> str:
    """Readable label: the provider model name when known, else the raw id."""
    source = provider_model or model_id
    label = re.sub(r"^(?:openhands_)+", "", source).replace("openhands/", "")
    return label or source


def label_for(model_id: str) -> str:
    """Label for a model id, preferring the catalog's provider model name."""
    for item in _cache["items"]:
        if item["id"] == model_id:
            return str(item["label"])
    return model_label(model_id)


def _headers(key: str) -> dict[str, str]:
    return {"X-Session-API-Key": key, "Authorization": f"Bearer {key}"}


def runtime_root(base_url: str) -> str | None:
    """Agent-server root for an OpenAI-compatible ``/v1`` base URL."""
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return base[: -len("/v1")]
    return None


async def _model_ids(client: httpx.AsyncClient, base: str, key: str) -> list[str]:
    resp = await client.get(f"{base}/models", headers=_headers(key))
    resp.raise_for_status()
    return [m["id"] for m in resp.json().get("data", []) if m.get("id")]


async def _profiles(
    client: httpx.AsyncClient, root: str, key: str
) -> dict[str, dict[str, Any]] | None:
    """Profile name → config, or ``None`` when the endpoint is not an agent server."""
    try:
        resp = await client.get(f"{root}/api/profiles", headers=_headers(key))
        if resp.status_code != 200:
            return None
        names = [p["name"] for p in resp.json().get("profiles", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return None

    configs: dict[str, dict[str, Any]] = {}

    async def load(name: str) -> None:
        try:
            resp = await client.get(
                f"{root}/api/profiles/{name}",
                headers={**_headers(key), "X-Expose-Secrets": "encrypted"},
            )
            if resp.status_code == 200:
                configs[name] = resp.json().get("config") or {}
        except (httpx.HTTPError, ValueError):
            return

    await asyncio.gather(*(load(name) for name in names))
    return configs


async def _preflight(
    client: httpx.AsyncClient, root: str, key: str, name: str, config: dict[str, Any]
) -> bool | None:
    """``True``/``False`` when the profile is reachable, ``None`` when unknown.

    The key travels encrypted and is decrypted server-side, so NARA never holds
    a provider secret.
    """
    try:
        resp = await client.post(
            f"{root}/api/profiles/{name}/validate",
            headers=_headers(key),
            json={"llm": config},
        )
    except httpx.HTTPError as exc:
        log.info("preflight %s gagal: %s", name, exc)
        return None
    if resp.status_code in (404, 405, 501):
        return None
    if resp.status_code >= 400:
        log.info("preflight %s -> HTTP %s", name, resp.status_code)
        return None
    try:
        return bool(resp.json().get("valid"))
    except ValueError:
        return None


async def _catalog() -> list[dict[str, Any]]:
    base, key = llm_credentials()
    timeout = httpx.Timeout(PREFLIGHT_TIMEOUT, connect=10)
    async with httpx.AsyncClient(timeout=timeout) as client:
        ids = await _model_ids(client, base, key)
        root = runtime_root(base) if MODEL_PREFLIGHT else None
        configs = await _profiles(client, root, key) if root else None
        if not configs:
            return [{"id": mid, "label": model_label(mid)} for mid in ids]

        by_id = {
            mid: configs.get(mid[len(RUNTIME_PREFIX) :])
            for mid in ids
            if mid.startswith(RUNTIME_PREFIX)
        }
        gate = asyncio.Semaphore(PREFLIGHT_CONCURRENCY)

        async def check(mid: str, config: dict[str, Any] | None) -> bool:
            if config is None:
                return True
            async with gate:
                name = mid[len(RUNTIME_PREFIX) :]
                verdict = await _preflight(client, root, key, name, config)
            return verdict is not False

        verdicts = await asyncio.gather(*(check(mid, by_id.get(mid)) for mid in ids))
        items = [
            {"id": mid, "label": model_label(mid, (by_id.get(mid) or {}).get("model"))}
            for mid, ok in zip(ids, verdicts)
            if ok
        ]
        if items:
            return items
        log.warning("tidak ada profil yang lolos preflight; memakai %s", DEFAULT_MODEL)
        return [{"id": DEFAULT_MODEL, "label": model_label(DEFAULT_MODEL)}]


def _read_cache() -> list[dict[str, Any]] | None:
    try:
        payload = json.loads(CATALOG_PATH.read_text())
        items, ts = payload["items"], float(payload["ts"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not items or time.time() - ts > MODEL_CACHE_TTL:
        return None
    _cache.update(items=items, ts=ts)
    return items


def _write_cache() -> None:
    try:
        CATALOG_PATH.write_text(json.dumps({"items": _cache["items"], "ts": _cache["ts"]}))
    except OSError as exc:
        log.warning("gagal menyimpan cache model: %s", exc)


async def fetch_models(force: bool = False) -> list[dict[str, Any]]:
    """Models that actually answer, newest catalog first."""
    async with _lock:
        if not force:
            if _cache["items"] and time.time() - _cache["ts"] < MODEL_CACHE_TTL:
                return _cache["items"]
            cached = _read_cache()
            if cached:
                return cached
        try:
            items = await _catalog()
        except Exception as exc:  # noqa: BLE001
            log.warning("katalog model gagal: %s", exc)
            items = _cache["items"] or [{"id": DEFAULT_MODEL, "label": model_label(DEFAULT_MODEL)}]
        _cache.update(items=items, ts=time.time())
        _write_cache()
        return items


def mark_unavailable(model_id: str) -> None:
    """Drop a model that just failed with a provider access error."""
    remaining = [item for item in _cache["items"] if item["id"] != model_id]
    if not remaining or len(remaining) == len(_cache["items"]):
        return
    _cache.update(items=remaining, ts=time.time())
    _write_cache()
    log.info("model %s disembunyikan dari katalog", model_id)
