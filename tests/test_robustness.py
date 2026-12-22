"""Robustness: concurrency, disconnects, bad input."""

from __future__ import annotations

import asyncio
import json
import os
import time

import httpx
import pytest

BASE = os.getenv("NARA_URL", "http://127.0.0.1:12000")


@pytest.fixture(scope="module")
def api() -> httpx.Client:
    with httpx.Client(base_url=BASE, timeout=60) as client:
        client.get("/api/health").raise_for_status()
        yield client


def new_conv(api: httpx.Client, mode: str = "general") -> str:
    return api.post("/api/conversations", json={"mode": mode}).json()["id"]


def read_events(resp: httpx.Response) -> list[dict]:
    events, name = [], ""
    for line in resp.iter_lines():
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            events.append({"event": name, "data": json.loads(line[5:])})
    return events


def test_concurrent_chats(api: httpx.Client) -> None:
    convs = [new_conv(api) for _ in range(3)]

    async def run(conv_id: str, question: str) -> list[str]:
        async with httpx.AsyncClient(base_url=BASE, timeout=180) as client:
            kinds = []
            async with client.stream(
                "POST", "/api/chat",
                json={"conversation_id": conv_id, "message": question},
            ) as resp:
                async for line in resp.aiter_lines():
                    if line.startswith("event:"):
                        kinds.append(line[6:].strip())
            return kinds

    async def main() -> list[list[str]]:
        return await asyncio.gather(
            run(convs[0], "Hitung 2+2 dengan kalkulator"),
            run(convs[1], "Hitung 3*3 dengan kalkulator"),
            run(convs[2], "Balas satu kata: siap"),
        )

    results = asyncio.run(main())
    for kinds, conv_id in zip(results, convs):
        assert "final" in kinds and "error" not in kinds, (conv_id, kinds)
        assert kinds[-1] == "done"
        api.delete(f"/api/conversations/{conv_id}")


def test_disconnect_mid_stream_keeps_server_healthy(api: httpx.Client) -> None:
    conv_id = new_conv(api)
    with httpx.Client(base_url=BASE, timeout=60) as client:
        with client.stream(
            "POST", "/api/chat",
            json={"conversation_id": conv_id, "message": "Tulis paragraf panjang tentang kopi"},
        ) as resp:
            for index, _ in enumerate(resp.iter_lines()):
                if index > 4:
                    break
    assert api.get("/api/health").json()["status"] == "ok"
    events = []
    with api.stream(
        "POST", "/api/chat",
        json={"conversation_id": conv_id, "message": "Balas satu kata: lanjut"},
        timeout=180,
    ) as resp:
        events = read_events(resp)
    assert any(e["event"] == "final" for e in events)
    api.delete(f"/api/conversations/{conv_id}")


def test_malformed_requests(api: httpx.Client) -> None:
    assert api.post("/api/chat", content=b"{bukan json").status_code == 422
    assert api.post("/api/chat", json={"message": "tanpa id"}).status_code == 422
    assert api.post(
        "/api/conversations", content=b"x", headers={"Content-Type": "application/json"}
    ).status_code == 422
    assert api.patch("/api/conversations/conv_x", content=b"{", headers={"Content-Type": "application/json"}).status_code == 422


def test_long_message_is_accepted(api: httpx.Client) -> None:
    conv_id = new_conv(api)
    filler = "lorem ipsum dolor sit amet " * 800  # ~21 KB
    with api.stream(
        "POST", "/api/chat",
        json={"conversation_id": conv_id, "message": filler + "\n\nBalas satu kata: oke"},
        timeout=240,
    ) as resp:
        assert resp.status_code == 200
        events = read_events(resp)
    assert events[0]["event"] == "start" and events[-1]["event"] == "done"
    api.delete(f"/api/conversations/{conv_id}")


def test_deleted_conversation_cannot_chat(api: httpx.Client) -> None:
    conv_id = new_conv(api)
    api.delete(f"/api/conversations/{conv_id}")
    assert api.post("/api/chat", json={"conversation_id": conv_id, "message": "hai"}).status_code == 404


def test_stopped_answer_is_saved(api: httpx.Client) -> None:
    """Pressing Stop keeps the text produced so far and stops generation."""
    conv_id = new_conv(api)
    with httpx.Client(base_url=BASE, timeout=60) as client:
        with client.stream(
            "POST", "/api/chat",
            json={"conversation_id": conv_id, "message": "Tulis esai 600 kata tentang teh"},
        ) as resp:
            for line in resp.iter_lines():
                if line.startswith("event:") and line[6:].strip() == "token":
                    break

    def assistant_text() -> str:
        messages = api.get(f"/api/conversations/{conv_id}").json()["messages"]
        answers = [m["content"] for m in messages if m["role"] == "assistant"]
        return answers[-1] if answers else ""

    first = ""
    for _ in range(40):
        first = assistant_text()
        if first:
            break
        time.sleep(0.25)
    assert first.strip(), "jawaban sebagian tidak tersimpan"

    time.sleep(3)
    assert assistant_text() == first, "generasi masih berjalan setelah klien berhenti"
    api.delete(f"/api/conversations/{conv_id}")
