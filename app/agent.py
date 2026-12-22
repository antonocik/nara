"""Agent loop: streaming LLM calls plus a JSON tool protocol."""

from __future__ import annotations

import asyncio
from collections import Counter
import json
import re
import time
from datetime import datetime
from typing import Any, AsyncIterator

import httpx

from . import skills, store, tools
from .config import MAX_AGENT_STEPS, REQUEST_TIMEOUT, llm_credentials
from .modes import Mode

UNHELPFUL_MARKERS = (
    "(sandbox kosong)",
    "Tidak ada hasil",
    "Tidak ada memori yang cocok",
    "File tidak ditemukan",
    "(tidak ada output)",
)


def _dead_end_hint(output: str) -> str:
    """Stop the model from repeating a tool that already returned nothing useful."""
    if not any(marker in output for marker in UNHELPFUL_MARKERS):
        return ""
    return (
        "\n\nCatatan sistem: hasil di atas tidak menambah informasi. Jangan memanggil alat "
        "serupa lagi — jawab pengguna sekarang, atau jelaskan keterbatasan dan tawarkan alternatif."
    )


TOOL_BLOCK_RE = re.compile(r"```(?:tool|json)?\s*(\{.*?\})\s*```", re.S)
BARE_JSON_RE = re.compile(r'\{\s*"tool"\s*:\s*"[^"]+"\s*,.*?\}', re.S)

TOOL_PROTOCOL = """
## Protokol alat
Bila perlu memakai alat, balas HANYA dengan satu blok kode seperti ini (tanpa teks lain):

```tool
{"tool": "nama_alat", "args": {"param": "nilai"}}
```

Aturan:
- Satu alat per balasan. Tunggu "HASIL ALAT" sebelum melangkah lagi.
- Jangan pernah menulis blok alat di jawaban akhir untuk pengguna.
- Jangan mengarang hasil alat. Jika alat gagal, katakan gagal atau coba cara lain.
- Bila tidak butuh alat, jawab langsung seperti biasa.
- WAJIB memanggil alat (bukan mengandalkan ingatan) untuk: aritmetika yang harus tepat,
  data yang bisa berubah (berita, harga, jadwal, versi terbaru), isi halaman web, dan kode
  yang harus benar-benar dijalankan.
- DILARANG mengklaim "sudah dijalankan / sudah diuji / sudah saya hitung dengan alat /
  output-nya adalah ..." bila kamu tidak memanggil alat pada langkah itu.
- DILARANG bilang "sudah saya simpan ke memori" bila kamu tidak memanggil remember.
- Jangan memanggil alat yang tidak relevan hanya agar terlihat sibuk.
"""

STYLE = """
## Gaya jawaban
- Bahasa: ikuti bahasa pengguna (default Bahasa Indonesia).
- Markdown rapi: heading pendek, bullet, tabel bila membantu, blok kode dengan nama bahasa.
- Langsung ke inti, tanpa pembuka basa-basi dan tanpa mengulang pertanyaan.
- Sebutkan sumber (URL) saat memakai hasil pencarian web.
"""

CAPABILITIES = """
## Batas kemampuan
- Kamu tidak punya model gambar/video/audio. Jangan menjanjikan "membuat video" dari model.
- Tapi kamu BISA membuat animasi, diagram, atau grafik secara programatik: tulis skrip
  Python lalu jalankan dengan alat `python`. Tersedia PIL/Pillow, numpy, dan imageio +
  imageio-ffmpeg, jadi kamu bisa menghasilkan `.gif`, `.mp4`, `.png`, atau `.csv`.
  Berkas baru otomatis muncul di hasil alat dengan tautan unduh
  `/api/files/<id_percakapan>/<nama_berkas>`.
- Untuk permintaan video: tawarkan animasi GIF dari frame yang kamu gambar sendiri, atau
  storyboard + skrip. Setelah berkas jadi, berikan tautan unduhnya dengan Markdown.
- Jangan pernah mengarang tautan berkas. Pakai tautan yang benar-benar dilaporkan alat,
  dan jangan mengaku berkas "sudah jadi" sebelum alat `python` benar-benar melaporkannya.
- Jangan merujuk fitur antarmuka yang tidak ada (mis. "panel berkas", "tombol ekspor").
  Tautkan berkasnya langsung dengan Markdown.

## Anggaran kerja media
- Alat `python` berhenti di 45 detik dan satu langkah maksimal ~120 detik. Rancang render
  yang selesai di bawah 40 detik: durasi ≤ 8 detik, 12–20 fps, resolusi ≤ 720p.
- Butuh klip lebih panjang? Render per segmen (mis. 3 × 8 detik) dalam beberapa panggilan
  `python`, lalu gabungkan dengan ffmpeg dari `imageio_ffmpeg.get_ffmpeg_exe()`.
- Audio: tidak ada TTS. Buat suara sintetis dengan numpy → WAV (modul `wave`), lalu gabung:
  `ffmpeg -i video.mp4 -i audio.wav -c:v copy -c:a aac -shortest hasil.mp4`.
  Katakan terus terang bahwa suaranya musik/efek, bukan narasi bersuara.
- Ukuran frame kelipatan 16 (640×360, 960×540) agar imageio tidak mengubah ukuran.
- Sebelum render berat, sebutkan perkiraan durasi/berat, dan mulai dari versi kecil.
"""


class LLMError(RuntimeError):
    pass


def build_system_prompt(
    mode: Mode,
    transcript: str = "",
    docs: str = "",
    doc_names: list[str] | None = None,
) -> str:
    today = datetime.now().astimezone().strftime("%A, %d %B %Y")
    parts = [
        mode.system,
        f"\nTanggal hari ini: {today}.",
        "\n## Alat yang tersedia\n" + (tools.tool_catalog(mode.tools) or "(tidak ada alat di mode ini)"),
    ]
    if mode.tools:
        parts.append(TOOL_PROTOCOL)
    if transcript:
        parts.append("\n## Riwayat percakapan sebelumnya\n" + transcript)
    if docs:
        parts.append(
            "\n## Dokumen terlampir\nPengguna melampirkan: "
            + ", ".join(doc_names or [])
            + ". Jawab berdasarkan isi dokumen berikut.\n"
            + docs
        )
    parts.append(CAPABILITIES)
    parts.append(skills.prompt_block())
    parts.append(STYLE)
    return "\n".join(parts)


async def _stream_completion(
    messages: list[dict[str, Any]], model: str, temperature: float = 0.6
) -> AsyncIterator[dict[str, str]]:
    """Yield {'type': 'content'|'reasoning', 'text': ...} deltas from the LLM."""
    base, key = llm_credentials()
    payload = {
        "model": model,
        "messages": messages,
        "stream": True,
        "temperature": temperature,
    }
    headers = {
        "Content-Type": "application/json",
        "X-Session-API-Key": key,
        "Authorization": f"Bearer {key}",
    }
    url = f"{base}/chat/completions"
    for attempt in range(2):
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(REQUEST_TIMEOUT, connect=20)) as client:
                async with client.stream("POST", url, json=payload, headers=headers) as resp:
                    if resp.status_code == 401 and attempt == 0:
                        base, key = llm_credentials(force_refresh=True)
                        headers["X-Session-API-Key"] = key
                        headers["Authorization"] = f"Bearer {key}"
                        continue
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode(errors="replace")[:500]
                        raise LLMError(f"LLM HTTP {resp.status_code}: {body}")
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data in ("", "[DONE]"):
                            if data == "[DONE]":
                                break
                            continue
                        try:
                            chunk = json.loads(data)
                        except json.JSONDecodeError:
                            continue
                        choices = chunk.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        if delta.get("reasoning_content"):
                            yield {"type": "reasoning", "text": delta["reasoning_content"]}
                        if delta.get("content"):
                            yield {"type": "content", "text": delta["content"]}
                    return
        except LLMError:
            raise
        except (httpx.TransportError, httpx.TimeoutException) as exc:
            if attempt == 1:
                raise LLMError(f"Koneksi ke model gagal: {exc}") from exc
            await asyncio.sleep(1.0)


RETRY_NOTE = (
    "\n\nPENTING: jangan memakai alat internal apa pun. Balas langsung dengan teks, "
    "atau tepat satu blok JSON tool sesuai protokol di atas."
)


def _is_timeout(exc: Exception) -> bool:
    text = str(exc).lower()
    return "504" in text or "timeout" in text or "timed out" in text


async def _stream_step(
    messages: list[dict[str, Any]], model: str
) -> AsyncIterator[dict[str, Any]]:
    """Stream one assistant step, retrying once if the runtime times out early."""
    for attempt in (1, 2):
        gate = _StreamGate()
        raw = ""
        emitted = 0
        try:
            async for delta in _stream_completion(messages, model):
                if delta["type"] == "reasoning":
                    yield {"type": "reasoning", "delta": delta["text"]}
                    continue
                raw += delta["text"]
                visible = gate.feed(delta["text"])
                if visible:
                    emitted += len(visible)
                    yield {"type": "token", "delta": visible}
            tail = gate.flush()
            if tail:
                yield {"type": "token", "delta": tail}
            yield {"type": "raw", "text": raw}
            return
        except LLMError as exc:
            if attempt == 2 or emitted > 0 or not _is_timeout(exc):
                raise
            messages = [dict(m) for m in messages]
            messages[0]["content"] = messages[0]["content"] + RETRY_NOTE
            yield {"type": "status", "message": "Model lambat, mencoba sekali lagi…"}


def extract_tool_call(text: str) -> dict[str, Any] | None:
    candidates = [m.group(1) for m in TOOL_BLOCK_RE.finditer(text)]
    candidates += [m.group(0) for m in BARE_JSON_RE.finditer(text)]
    for raw in candidates:
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("tool"), str):
            args = payload.get("args") or payload.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            return {"tool": payload["tool"], "args": args if isinstance(args, dict) else {}}
    return None


def strip_tool_blocks(text: str) -> str:
    cleaned = TOOL_BLOCK_RE.sub("", text)
    cleaned = BARE_JSON_RE.sub("", cleaned)
    return cleaned.strip()


class _StreamGate:
    """Holds the first characters of a step so tool JSON never flashes in the chat."""

    def __init__(self) -> None:
        self.buf = ""
        self.released = False

    def feed(self, text: str) -> str:
        if self.released:
            return text
        self.buf += text
        stripped = self.buf.lstrip()
        if not stripped:
            return ""
        if stripped.startswith("{"):
            if len(self.buf) > 800:
                return self._release()
            return ""
        if stripped.startswith("`"):
            # Incomplete fence line ("```", "```tool") or a tool block opening.
            if re.fullmatch(r"`{1,3}[A-Za-z0-9_+-]*\s*", stripped):
                return ""
            if re.match(r"^```(?:tool|json)?\s*\{", stripped, re.S):
                return ""
            return self._release()
        return self._release()

    def _release(self) -> str:
        self.released = True
        out, self.buf = self.buf, ""
        return out

    def flush(self) -> str:
        if self.released:
            return ""
        return self._release()


def _transcript(conv_id: str, limit: int = 10, max_chars: int = 9000) -> str:
    """Render earlier turns as text.

    The runtime's /v1 endpoint answers from the system prompt plus the newest
    user message only, so prior turns have to travel inside the system prompt.
    """
    messages = store.list_messages(conv_id)
    if messages and messages[-1]["role"] == "user":
        messages = messages[:-1]
    lines: list[str] = []
    total = 0
    for msg in reversed(messages):
        if msg["role"] not in ("user", "assistant"):
            continue
        content = msg["content"].strip()
        if not content:
            continue
        if total + len(content) > max_chars:
            break
        total += len(content)
        speaker = "Pengguna" if msg["role"] == "user" else "Asisten"
        lines.append(f"{speaker}: {content[:1500]}")
        if len(lines) >= limit:
            break
    return "\n\n".join(reversed(lines))


def _attachment_block(doc_ids: list[str]) -> tuple[str, list[str]]:
    chunks: list[str] = []
    names: list[str] = []
    budget = 14000
    for doc_id in doc_ids:
        doc = store.get_document_text(doc_id)
        if not doc:
            continue
        text = doc["text"][:budget]
        budget -= len(text)
        names.append(doc["filename"])
        chunks.append(f'<dokumen nama="{doc["filename"]}">\n{text}\n</dokumen>')
        if budget <= 0:
            break
    if chunks:
        chunks.insert(
            0,
            "File asli juga tersimpan di workspace sandbox dengan nama file yang sama; "
            "gunakan python (pandas) atau read_file untuk mengolahnya bila perlu.",
        )
    return "\n\n".join(chunks), names


def _compact_observations(observations: list[str]) -> list[str]:
    out = []
    for idx, obs in enumerate(observations):
        is_recent = idx >= len(observations) - 2
        out.append(f"[Langkah {idx + 1}]\n" + (obs if is_recent else obs[:400] + " …"))
    return out


ARTIFACT_WORDS = re.compile(
    r"\b(video|animasi|gif|gambar|poster|grafik|chart|audio|musik|mp3|wav|mp4|csv|xlsx|pdf|berkas|file)\b",
    re.I,
)
CLAIM_WORDS = re.compile(
    r"(sudah (selesai|jadi|dibuat|dirender|digabung)|berikut hasil|tersimpan di|silakan unduh)",
    re.I,
)
MD_LINK = re.compile(r"\[([^\]]*)\]\((/api/files/[^)\s]+)\)")
BARE_LINK = re.compile(r"(?<![\w(])(/api/files/[^\s)<\]\"']+)")


def _existing_files(conv_id: str) -> set[str]:
    return tools._sandbox_files(conv_id)


def _sanitize_links(text: str, conv_id: str) -> tuple[str, list[str]]:
    """Buang tautan berkas yang tidak benar-benar ada di sandbox percakapan."""
    files = _existing_files(conv_id)
    missing: list[str] = []

    def keep(url: str) -> bool:
        name = url.split(f"/api/files/{conv_id}/", 1)[-1]
        return name in files

    def md(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        if keep(url):
            return match.group(0)
        missing.append(url)
        return f"_{label or url} (belum ada berkasnya)_"

    def bare(match: re.Match[str]) -> str:
        url = match.group(1)
        if keep(url):
            return url
        missing.append(url)
        return ""

    cleaned = MD_LINK.sub(md, text)
    cleaned = BARE_LINK.sub(bare, cleaned)
    return cleaned, missing


async def run_agent(
    conv_id: str,
    mode: Mode,
    model: str,
    user_text: str,
    doc_ids: list[str] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Drive the think → act → observe loop, yielding SSE-ready events."""
    docs, doc_names = _attachment_block(doc_ids or [])
    transcript = _transcript(conv_id)
    system_prompt = build_system_prompt(mode, transcript, docs, doc_names)

    request = user_text.strip()
    observations: list[str] = []
    steps: list[dict[str, Any]] = []
    cache: dict[str, str] = {}
    final_text = ""
    step_limit = MAX_AGENT_STEPS if mode.tools else 1

    if mode.prefetch == "web_search" and request:
        args = {"query": " ".join(request.split()[:12]), "max_results": 6}
        yield {"type": "tool_call", "tool": "web_search", "args": args, "step": 0}
        started = time.time()
        output = await asyncio.to_thread(tools.execute_tool, "web_search", args, conv_id)
        elapsed = int((time.time() - started) * 1000)
        steps.append({"tool": "web_search", "args": args, "output": output[:2000], "ms": elapsed, "step": 0})
        cache[f"web_search:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"] = output
        observations.append(f"web_search({json.dumps(args, ensure_ascii=False)}) →\n{output}")
        yield {"type": "tool_result", "tool": "web_search", "output": output, "ms": elapsed, "step": 0}

    def step_prompt(extra: str = "") -> str:
        history = "\n\n".join(_compact_observations(observations)) or "(belum ada)"
        if mode.tools and not observations:
            extra = (
                "Reminder: bila permintaan butuh perhitungan pasti, data terbaru, atau kode yang "
                "harus dijalankan, panggil alat lebih dulu sesuai protokol.\n" + extra
            )
        counts = Counter(step["tool"] for step in steps)
        status = ", ".join(f"{name} ×{n}" for name, n in counts.items()) or "belum ada"
        return (
            f"## Permintaan pengguna\n{request}\n\n"
            f"## Hasil langkah sebelumnya\n{history}\n\n"
            f"## Status alat\nAlat yang benar-benar sudah dijalankan giliran ini: {status}. "
            "Rujuk hanya hasil di atas; jangan mengaku membuka halaman atau memakai alat "
            "yang tidak tercatat di sini."
            + (f"\n\n{extra}" if extra else "")
        )

    for step in range(1, step_limit + 1):
        yield {"type": "step", "n": step, "max": step_limit}
        raw = ""
        last = step == step_limit
        extra = (
            "Ini langkah terakhir: berikan jawaban final sekarang, tanpa memanggil alat lagi."
            if last
            else ""
        )
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": step_prompt(extra)},
        ]
        async for event in _stream_step(messages, model):
            if event["type"] == "raw":
                raw = event["text"]
            else:
                yield event

        call = extract_tool_call(raw) if mode.tools and not last else None
        if not call:
            final_text = strip_tool_blocks(raw).strip()
            if (
                not last
                and not steps
                and ARTIFACT_WORDS.search(request)
                and CLAIM_WORDS.search(final_text)
            ):
                observations.append(
                    "Belum ada satu pun alat yang dijalankan giliran ini, jadi belum ada berkas "
                    "nyata. Jangan mengaku hasil sudah jadi. Panggil `python` sekarang untuk "
                    "benar-benar membuat berkasnya (patuhi anggaran render), atau katakan terus "
                    "terang bahwa belum dibuat."
                )
                final_text = ""
                yield {"type": "replace", "content": ""}
                continue
            break

        tool_name = call["tool"]
        args = call["args"]
        if tool_name not in mode.tools:
            observations.append(
                f"Alat '{tool_name}' tidak tersedia di mode ini. "
                f"Alat yang boleh dipakai: {', '.join(mode.tools)}."
            )
            yield {"type": "replace", "content": ""}
            continue

        yield {"type": "tool_call", "tool": tool_name, "args": args, "step": step}
        signature = f"{tool_name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        if signature in cache:
            output = cache[signature]
            observations.append(
                f"{tool_name} dengan argumen sama sudah dijalankan di langkah sebelumnya; "
                "hasilnya tidak berubah:\n" + output
            )
            yield {"type": "replace", "content": strip_tool_blocks(raw).strip()}
            yield {"type": "tool_result", "tool": tool_name, "output": output, "ms": 0, "step": step}
            continue
        started = time.time()
        output = await asyncio.to_thread(tools.execute_tool, tool_name, args, conv_id)
        elapsed = int((time.time() - started) * 1000)
        cache[signature] = output
        steps.append(
            {"tool": tool_name, "args": args, "output": output[:2000], "ms": elapsed, "step": step}
        )
        observations.append(
            f"{tool_name}({json.dumps(args, ensure_ascii=False)}) →\n{output}" + _dead_end_hint(output)
        )
        yield {"type": "replace", "content": strip_tool_blocks(raw).strip()}
        yield {"type": "tool_result", "tool": tool_name, "output": output, "ms": elapsed, "step": step}

    if not final_text:
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": step_prompt("Jawab permintaan pengguna sekarang dengan jawaban final."),
            },
        ]
        raw = ""
        async for event in _stream_step(messages, model):
            if event["type"] == "raw":
                raw = event["text"]
            else:
                yield event
        if extract_tool_call(raw):
            final_text = "Maaf, saya belum bisa menyelesaikan permintaan ini dengan alat yang tersedia."
        else:
            final_text = strip_tool_blocks(raw).strip()

    final_text, missing = _sanitize_links(final_text, conv_id)
    if missing:
        final_text = (
            "> ⚠️ Sebagian tautan berkas di bawah tidak ada di sandbox percakapan ini, jadi "
            "sudah dihapus. Minta ulang bagian itu kalau berkasnya memang dibutuhkan.\n\n"
            + final_text
        )
    yield {"type": "final", "content": final_text, "steps": steps}
