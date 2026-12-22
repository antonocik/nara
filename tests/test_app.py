"""End-to-end checks for NARA. Start the app, then: python -m pytest tests -q"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import httpx
import pytest

BASE = os.getenv("NARA_URL", "http://127.0.0.1:12000")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LLM = pytest.mark.skipif(os.getenv("NARA_LLM", "1") == "0", reason="LLM tests disabled")
LOCAL = BASE.startswith(("http://127.0.0.1:12000", "http://localhost:12000"))
local_only = pytest.mark.skipif(not LOCAL, reason="butuh instance lokal (akses data dir)")


@pytest.fixture(scope="session")
def api() -> httpx.Client:
    with httpx.Client(base_url=BASE, timeout=60) as client:
        client.get("/api/health").raise_for_status()
        yield client


def new_conv(api: httpx.Client, mode: str = "general") -> str:
    resp = api.post("/api/conversations", json={"mode": mode})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def chat(api: httpx.Client, conv_id: str, message: str, **extra) -> list[dict]:
    events: list[dict] = []
    payload = {"conversation_id": conv_id, "message": message, **extra}
    with api.stream("POST", "/api/chat", json=payload, timeout=180) as resp:
        assert resp.status_code == 200, resp.read()
        name = ""
        for line in resp.iter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                events.append({"event": name, "data": json.loads(line[5:])})
    return events


# ------------------------------------------------------------------ static/API
def test_index_and_assets(api: httpx.Client) -> None:
    page = api.get("/")
    assert page.status_code == 200 and "NARA" in page.text
    for asset in ("app.js", "styles.css"):
        assert api.get(f"/static/{asset}").status_code == 200


def test_health(api: httpx.Client) -> None:
    body = api.get("/api/health").json()
    assert body["status"] == "ok" and body["key_present"] is True


def test_bootstrap_contract(api: httpx.Client) -> None:
    body = api.get("/api/bootstrap").json()
    assert body["app"]["name"] == "NARA"
    assert len(body["modes"]) == 8
    assert body["models"] and body["default_model"] in [m["id"] for m in body["models"]]
    for model in body["models"]:
        assert model["id"] and model["label"]


def test_model_catalog_is_cached(api: httpx.Client) -> None:
    started = time.perf_counter()
    api.get("/api/bootstrap")
    assert time.perf_counter() - started < 2.0


def test_api_allows_cross_origin_ui(api: httpx.Client) -> None:
    """The GitHub Pages build calls this API from another origin."""
    headers = {"Origin": "https://antonocik.github.io"}
    pre = api.options("/api/bootstrap", headers={
        **headers, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert pre.headers["access-control-allow-origin"] in ("*", headers["Origin"])
    assert api.get("/api/health", headers=headers).headers["access-control-allow-origin"] in (
        "*", headers["Origin"],
    )


def test_frontend_uses_the_configured_api_base() -> None:
    """A hardcoded /api path breaks the UI once it is hosted on GitHub Pages."""
    src = (Path(__file__).resolve().parent.parent / "app" / "static" / "app.js").read_text()
    assert 'fetch("/api' not in src and "fetch('/api" not in src and "fetch(`/api" not in src
    assert 'fetch(apiUrl("/api/chat")' in src


def test_pages_build_is_current() -> None:
    """docs/ is generated from app/static; a stale copy breaks the live site."""
    root = Path(__file__).resolve().parent.parent
    docs = root / "docs"
    assert (docs / "index.html").exists() and (docs / "config.js").exists()
    for name in ("app.js", "styles.css"):
        assert (docs / name).read_bytes() == (root / "app" / "static" / name).read_bytes()
    assert "config.js" in (docs / "index.html").read_text()


def test_api_responses_are_not_cached(api: httpx.Client) -> None:
    """A cached catalog leaves the picker empty after the models change."""
    for path in ("/api/bootstrap", "/api/health"):
        assert api.get(path).headers["cache-control"] == "no-store"


def test_model_refresh(api: httpx.Client) -> None:
    body = api.post("/api/models/refresh").json()
    assert body["models"] and all(m["id"] for m in body["models"])


def test_unknown_route_returns_404(api: httpx.Client) -> None:
    assert api.get("/api/tidak-ada").status_code == 404


def test_static_traversal_blocked(api: httpx.Client) -> None:
    for path in ("/static/../app/main.py", "/static/%2e%2e/app/main.py", "/static/../.env"):
        assert api.get(path).status_code == 404


# ----------------------------------------------------------------- conversations
def test_conversation_lifecycle(api: httpx.Client) -> None:
    conv_id = new_conv(api, "coding")
    detail = api.get(f"/api/conversations/{conv_id}").json()
    assert detail["conversation"]["mode"] == "coding"
    assert detail["messages"] == [] and detail["documents"] == []

    patched = api.patch(f"/api/conversations/{conv_id}", json={"title": "Uji", "mode": "data"}).json()
    assert patched["title"] == "Uji" and patched["mode"] == "data"

    assert conv_id in [c["id"] for c in api.get("/api/conversations").json()["conversations"]]
    assert api.delete(f"/api/conversations/{conv_id}").status_code == 200
    assert api.get(f"/api/conversations/{conv_id}").status_code == 404


def test_unknown_mode_falls_back(api: httpx.Client) -> None:
    body = api.post("/api/conversations", json={"mode": "mode-yang-tidak-ada"}).json()
    assert body["mode"] == "general"
    api.delete(f"/api/conversations/{body['id']}")


def test_missing_conversation_is_404(api: httpx.Client) -> None:
    assert api.get("/api/conversations/conv_tidak_ada").status_code == 404
    assert api.patch("/api/conversations/conv_tidak_ada", json={"title": "x"}).status_code == 404


# ----------------------------------------------------------------------- upload
def test_upload_text_file(api: httpx.Client) -> None:
    conv_id = new_conv(api, "docs")
    files = {"file": ("catatan.txt", b"Baris satu.\nBaris dua.", "text/plain")}
    body = api.post(f"/api/upload?conversation_id={conv_id}", files=files).json()
    assert body["chars"] > 0 and body["filename"] == "catatan.txt"
    docs = api.get(f"/api/conversations/{conv_id}").json()["documents"]
    assert [d["id"] for d in docs] == [body["id"]]
    assert api.delete(f"/api/documents/{body['id']}").status_code == 200
    assert api.get(f"/api/conversations/{conv_id}").json()["documents"] == []
    api.delete(f"/api/conversations/{conv_id}")


def test_upload_rejects_empty_and_bad_target(api: httpx.Client) -> None:
    conv_id = new_conv(api, "docs")
    empty = {"file": ("kosong.txt", b"   \n  ", "text/plain")}
    assert api.post(f"/api/upload?conversation_id={conv_id}", files=empty).status_code == 422
    ok = {"file": ("a.txt", b"isi", "text/plain")}
    assert api.post("/api/upload?conversation_id=conv_palsu", files=ok).status_code == 400
    api.delete(f"/api/conversations/{conv_id}")


@local_only
def test_upload_sanitizes_filename(api: httpx.Client) -> None:
    conv_id = new_conv(api, "docs")
    files = {"file": ("../../etc/passwd.txt", b"isi aman", "text/plain")}
    body = api.post(f"/api/upload?conversation_id={conv_id}", files=files).json()
    assert "/" not in body["path"] and ".." not in body["path"]
    assert (ROOT / "data" / "sandbox" / conv_id / body["path"]).is_file()
    api.delete(f"/api/conversations/{conv_id}")


def test_upload_oversize_rejected(api: httpx.Client) -> None:
    conv_id = new_conv(api, "docs")
    big = {"file": ("besar.txt", b"x" * (26 * 1024 * 1024), "text/plain")}
    resp = api.post(f"/api/upload?conversation_id={conv_id}", files=big, timeout=120)
    assert resp.status_code == 413
    api.delete(f"/api/conversations/{conv_id}")


# -------------------------------------------------------------------- chat edge
def test_chat_validation(api: httpx.Client) -> None:
    assert api.post("/api/chat", json={"conversation_id": "conv_palsu", "message": "hai"}).status_code == 404
    conv_id = new_conv(api)
    assert api.post("/api/chat", json={"conversation_id": conv_id, "message": "   "}).status_code == 400
    api.delete(f"/api/conversations/{conv_id}")


def test_chat_streams_and_persists(api: httpx.Client) -> None:
    conv_id = new_conv(api)
    events = chat(api, conv_id, "Hitung 12*12 dengan kalkulator", mode="general")
    kinds = [e["event"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert "final" in kinds and "error" not in kinds
    final = next(e["data"]["content"] for e in events if e["event"] == "final")
    assert "144" in final
    for tool in (e["data"] for e in events if e["event"] == "tool_result"):
        assert tool["tool"] and isinstance(tool["output"], str)

    detail = api.get(f"/api/conversations/{conv_id}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][1]["meta"]["steps"]
    api.delete(f"/api/conversations/{conv_id}")


@LLM
def test_translator_mode_has_no_tools(api: httpx.Client) -> None:
    conv_id = new_conv(api, "translator")
    events = chat(api, conv_id, "Terjemahkan ke Inggris: selamat pagi", mode="translator")
    assert not [e for e in events if e["event"] in ("tool_call", "tool_result")]
    assert any(e["event"] == "final" for e in events)
    api.delete(f"/api/conversations/{conv_id}")


@LLM
def test_unknown_model_falls_back(api: httpx.Client) -> None:
    conv_id = new_conv(api)
    events = chat(api, conv_id, "Balas satu kata: halo", model="openhands_model_palsu")
    statuses = [e["data"].get("message", "") for e in events if e["event"] == "status"]
    assert statuses and "tidak tersedia" in statuses[0]
    assert any(e["event"] == "final" for e in events)
    assert not [e for e in events if e["event"] == "error"]
    api.delete(f"/api/conversations/{conv_id}")


# ----------------------------------------------------------------- app & memory
def test_app_metadata(api: httpx.Client) -> None:
    body = api.get("/api/app").json()
    assert body["name"] == "NARA" and body["modes"] == 8 and body["tools"] >= 10


@local_only
def test_memory_endpoints(api: httpx.Client) -> None:
    from app import tools as tools_mod

    tools_mod.remember("uji_memori", "nilai uji")
    keys = [m["key"] for m in api.get("/api/memories").json()["memories"]]
    assert "uji_memori" in keys
    assert api.delete("/api/memories/uji_memori").status_code == 200
    keys = [m["key"] for m in api.get("/api/memories").json()["memories"]]
    assert "uji_memori" not in keys


@local_only
def test_memory_tool_visible_through_api(api: httpx.Client) -> None:
    from app import tools as tools_mod

    tools_mod.remember("kota_asal", "Bandung")
    rows = api.get("/api/memories").json()["memories"]
    assert any(r["key"] == "kota_asal" and r["value"] == "Bandung" for r in rows)
    api.delete("/api/memories/kota_asal")


@LLM
def test_every_listed_model_answers(api: httpx.Client) -> None:
    """The picker must never offer a model that fails on the first message."""
    listed = api.get("/api/bootstrap").json()["models"]
    assert listed, "katalog model kosong"
    for model in listed:
        conv = api.post("/api/conversations", json={"mode": "general"}).json()
        try:
            with httpx.Client(base_url=BASE, timeout=180) as client:
                with client.stream(
                    "POST", "/api/chat",
                    json={"conversation_id": conv["id"], "message": "Balas satu kata: siap",
                          "mode": "general", "model": model["id"]},
                ) as resp:
                    events = [line for line in resp.iter_lines() if line.startswith("event:")]
            assert "event: error" not in events, f"{model['id']} gagal: {events[-3:]}"
            assert "event: final" in events, f"{model['id']} tidak menyelesaikan jawaban"
        finally:
            api.delete(f"/api/conversations/{conv['id']}")
