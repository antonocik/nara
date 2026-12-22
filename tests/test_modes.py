"""Every mode must answer, and must only use the tools it is allowed to use."""

from __future__ import annotations

import json
import os

import httpx
import pytest

BASE = os.getenv("NARA_URL", "http://127.0.0.1:12000")

PROMPTS = {
    "general": "Hitung 6*7 dengan kalkulator",
    "research": "Cari satu berita singkat soal AI, sebutkan sumbernya",
    "coding": "Tulis fungsi Python yang membalik string, lalu jalankan untuk 'nara'",
    "data": "Hitung rata-rata dari 10, 20, 30 memakai python",
    "doc": "Ringkas dokumen ini dalam satu kalimat: 'Kontrak berakhir 31 Desember 2026.'",
    "writer": "Tulis satu kalimat pembuka untuk artikel tentang kopi",
    "translator": "Terjemahkan ke Inggris: 'selamat pagi'",
    "tutor": "Jelaskan apa itu fotosintesis dalam satu kalimat",
}


@pytest.fixture(scope="module")
def api() -> httpx.Client:
    with httpx.Client(base_url=BASE, timeout=240) as client:
        client.get("/api/health").raise_for_status()
        yield client


@pytest.fixture(scope="module")
def allowed(api: httpx.Client) -> dict[str, list[str]]:
    return {m["id"]: m["tools"] for m in api.get("/api/bootstrap").json()["modes"]}


@pytest.mark.parametrize("mode", list(PROMPTS))
def test_mode_answers_with_allowed_tools(api: httpx.Client, allowed: dict, mode: str) -> None:
    conv_id = api.post("/api/conversations", json={"mode": mode}).json()["id"]
    events, name = [], ""
    with api.stream(
        "POST", "/api/chat",
        json={"conversation_id": conv_id, "message": PROMPTS[mode], "mode": mode},
        timeout=240,
    ) as resp:
        for line in resp.iter_lines():
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                events.append({"event": name, "data": json.loads(line[5:])})

    kinds = [e["event"] for e in events]
    assert kinds[0] == "start" and kinds[-1] == "done", kinds
    assert "error" not in kinds, [e["data"] for e in events if e["event"] == "error"]
    final = [e["data"]["content"] for e in events if e["event"] == "final"]
    assert final and final[0].strip(), "jawaban kosong"

    used = {e["data"]["tool"] for e in events if e["event"] == "tool_call"}
    assert used <= set(allowed[mode]), f"{mode} memakai alat terlarang: {used - set(allowed[mode])}"
    api.delete(f"/api/conversations/{conv_id}")
