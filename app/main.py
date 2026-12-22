"""NARA - multi-function AI agent web app."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, skills, store
from .config import DB_PATH, DEFAULT_MODEL, SANDBOX_DIR, STATIC_DIR, llm_credentials
from .modes import get_mode, modes_payload

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nara")

app = FastAPI(title="NARA - Multi-Function AI Agent", docs_url=None, redoc_url=None)

# UI statis (mis. GitHub Pages) boleh memanggil backend ini dari origin lain.
DEFAULT_ORIGINS = [
    "https://antonocik.github.io",
    "http://localhost:12000",
    "http://127.0.0.1:12000",
]
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS or DEFAULT_ORIGINS,
    allow_origin_regex=os.getenv("ALLOWED_ORIGIN_REGEX", r"https://.*\.prod-runtime\.all-hands\.dev"),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MODEL_CACHE: dict[str, Any] = {"items": [], "ts": 0.0}
MODEL_PROBE: dict[str, bool] = {}
PROBE_TIMEOUT = float(os.getenv("MODEL_PROBE_TIMEOUT", "25"))


@app.on_event("startup")
async def _startup() -> None:
    store.init_db()
    log.info("database ready at %s", DB_PATH)
    asyncio.create_task(_probe_models_foreground())


# ------------------------------------------------------------------ utilities
def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def extract_text(filename: str, raw: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        return "\n\n".join(f"[Halaman {i}]\n{t}" for i, t in enumerate(pages, 1) if t)
    if suffix in {".docx", ".doc"}:
        import docx

        document = docx.Document(io.BytesIO(raw))
        blocks = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    blocks.append(" | ".join(cells))
        return "\n".join(blocks)
    if suffix in {".xlsx", ".xls"}:
        import pandas as pd

        sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None)
        out = []
        for name, frame in sheets.items():
            out.append(f"[Sheet {name}] ({frame.shape[0]} baris x {frame.shape[1]} kolom)")
            out.append(frame.head(200).to_csv(index=False))
        return "\n".join(out)
    if suffix in {".csv", ".tsv"}:
        return raw.decode("utf-8", errors="replace")
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".zip", ".exe", ".bin"}:
        raise HTTPException(415, "Format file ini belum didukung. Gunakan PDF, DOCX, XLSX, CSV, atau teks.")
    return raw.decode("utf-8", errors="replace")


def auto_title(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    return (cleaned[:60] + "…") if len(cleaned) > 60 else cleaned or "Percakapan baru"


def friendly_error(raw: str) -> str:
    if "504" in raw or "timed out" in raw.lower():
        return (
            "Model kehabisan waktu (batas ~120 detik per langkah). Untuk permintaan video/animasi "
            "minta durasi lebih pendek (≤10 detik) atau resolusi lebih kecil, kurangi lampiran, "
            "lalu ulangi. Berkas yang sudah jadi tetap tersimpan di sandbox percakapan ini."
        )
    if "Agent run ended with status: error" in raw:
        return "Model ini belum aktif di runtime. Pilih model Default di panel kiri."
    if "Koneksi ke model gagal" in raw:
        return "Koneksi ke model terputus. Periksa jaringan lalu coba lagi."
    if "Kunci LLM" in raw:
        return raw
    return f"Terjadi kesalahan internal: {raw[:300]}"


async def fetch_models() -> list[dict[str, str]]:
    now = time.time()
    if MODEL_CACHE["items"] and now - MODEL_CACHE["ts"] < 120:
        return MODEL_CACHE["items"]
    base, key = llm_credentials()
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{base}/models",
                headers={"X-Session-API-Key": key, "Authorization": f"Bearer {key}"},
            )
            resp.raise_for_status()
            items = []
            for m in resp.json().get("data", []):
                label = re.sub(r"^(openhands_)+", "", m["id"]).replace("openhands/", "")
                items.append({"id": m["id"], "label": label or m["id"]})
    except Exception as exc:  # noqa: BLE001
        log.warning("model list failed: %s", exc)
        items = [{"id": DEFAULT_MODEL, "label": "Default"}]
    MODEL_CACHE.update(items=items, ts=now)
    return items


async def _probe_model(client: httpx.AsyncClient, model_id: str) -> bool:
    """Ask the runtime for one token so we know the model can actually answer."""
    base, key = llm_credentials()
    try:
        resp = await client.post(
            f"{base}/chat/completions",
            headers={
                "Content-Type": "application/json",
                "X-Session-API-Key": key,
                "Authorization": f"Bearer {key}",
            },
            json={"model": model_id, "messages": [{"role": "user", "content": "ping"}]},
        )
        return resp.status_code == 200 and bool(resp.json().get("choices"))
    except Exception:  # noqa: BLE001 - unreachable model is simply unavailable
        return False


async def _probe_models_foreground() -> None:
    """Mark which models the runtime can serve, so the picker never offers a dead one."""
    try:
        items = await fetch_models()
    except Exception as exc:  # noqa: BLE001
        log.warning("model probe skipped: %s", exc)
        return
    semaphore = asyncio.Semaphore(3)
    async with httpx.AsyncClient(timeout=PROBE_TIMEOUT) as client:

        async def run(model_id: str) -> None:
            async with semaphore:
                MODEL_PROBE[model_id] = await _probe_model(client, model_id)

        await asyncio.gather(*(run(item["id"]) for item in items))
    available = [mid for mid, ok in MODEL_PROBE.items() if ok]
    log.info("model probe done: %s aktif dari %s", len(available), len(MODEL_PROBE))


def models_payload(items: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {**item, "available": MODEL_PROBE.get(item["id"])}
        for item in items
    ]


def usable_model(requested: str | None) -> tuple[str, str | None]:
    """Fall back to the default model when the requested one is known to be dead."""
    model = requested or DEFAULT_MODEL
    if model == DEFAULT_MODEL:
        return model, None
    if MODEL_PROBE.get(model) is False:
        return DEFAULT_MODEL, model
    return model, None


# --------------------------------------------------------------------- routes
@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    try:
        _, key = llm_credentials()
        return {"status": "ok", "llm": "ready", "key_present": bool(key)}
    except Exception as exc:  # noqa: BLE001
        return {"status": "degraded", "llm": str(exc)}


@app.get("/api/models")
async def models() -> dict[str, Any]:
    items = await fetch_models()
    return {"models": models_payload(items), "default_model": DEFAULT_MODEL}


@app.get("/api/bootstrap")
async def bootstrap() -> dict[str, Any]:
    items = await fetch_models()
    models = models_payload(items)
    return {
        "app": {"name": "NARA", "tagline": "Satu agen, banyak kemampuan"},
        "modes": modes_payload(),
        "models": models,
        "default_model": DEFAULT_MODEL if any(m["id"] == DEFAULT_MODEL for m in models) else models[0]["id"],
        "conversations": store.list_conversations(),
        "skills": skills.list_skills(),
    }


class SkillIn(BaseModel):
    url: str


class SkillToggleIn(BaseModel):
    enabled: bool


@app.get("/api/skills")
async def skills_list() -> dict[str, Any]:
    return {"skills": skills.list_skills()}


@app.post("/api/skills")
async def skills_install(payload: SkillIn) -> dict[str, Any]:
    try:
        result = await asyncio.to_thread(skills.install_skill, payload.url)
    except skills.SkillError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@app.get("/api/skills/{slug}")
async def skills_detail(slug: str) -> dict[str, Any]:
    try:
        data = await asyncio.to_thread(skills.read_skill, slug)
    except skills.SkillError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return data


@app.patch("/api/skills/{slug}")
async def skills_toggle(slug: str, payload: SkillToggleIn) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(skills.set_enabled, slug, payload.enabled)
    except skills.SkillError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.delete("/api/skills/{slug}")
async def skills_delete(slug: str) -> dict[str, Any]:
    try:
        await asyncio.to_thread(skills.remove_skill, slug)
    except skills.SkillError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


class ConversationIn(BaseModel):
    mode: str = "general"
    title: str | None = None


@app.get("/api/conversations")
async def conversations() -> dict[str, Any]:
    return {"conversations": store.list_conversations()}


@app.post("/api/conversations")
async def create_conversation(payload: ConversationIn) -> dict[str, Any]:
    mode = get_mode(payload.mode)
    return store.create_conversation(payload.title or "Percakapan baru", mode.id)


@app.get("/api/conversations/{conv_id}")
async def conversation_detail(conv_id: str) -> dict[str, Any]:
    conv = store.get_conversation(conv_id)
    if not conv:
        raise HTTPException(404, "Percakapan tidak ditemukan")
    return {
        "conversation": conv,
        "messages": store.list_messages(conv_id),
        "documents": store.get_documents(conv_id),
    }


class ConversationPatch(BaseModel):
    title: str | None = None
    mode: str | None = None


@app.patch("/api/conversations/{conv_id}")
async def patch_conversation(conv_id: str, payload: ConversationPatch) -> dict[str, Any]:
    if not store.get_conversation(conv_id):
        raise HTTPException(404, "Percakapan tidak ditemukan")
    fields: dict[str, Any] = {}
    if payload.title:
        fields["title"] = payload.title[:120]
    if payload.mode:
        fields["mode"] = get_mode(payload.mode).id
    store.update_conversation(conv_id, **fields)
    return store.get_conversation(conv_id) or {}


@app.delete("/api/conversations/{conv_id}")
async def remove_conversation(conv_id: str) -> dict[str, Any]:
    store.delete_conversation(conv_id)
    return {"deleted": conv_id}


@app.post("/api/upload")
async def upload(request: Request, file: UploadFile = File(...)) -> dict[str, Any]:
    conv_id = request.query_params.get("conversation_id", "")
    if not store.get_conversation(conv_id):
        raise HTTPException(400, "conversation_id tidak valid")
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Ukuran file melebihi 25 MB")
    try:
        text = extract_text(file.filename or "dokumen", raw)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"Gagal membaca file: {exc}") from exc
    if not text.strip():
        raise HTTPException(422, "Tidak ada teks yang bisa dibaca dari file ini")
    safe_name = re.sub(r"[^\w.\- ]+", "_", Path(file.filename or "dokumen").name)[:80]
    sandbox = SANDBOX_DIR / conv_id
    sandbox.mkdir(parents=True, exist_ok=True)
    (sandbox / safe_name).write_bytes(raw)
    doc = store.add_document(conv_id, file.filename or "dokumen", text)
    doc["path"] = safe_name
    return {"id": doc["id"], "filename": doc["filename"], "chars": doc["chars"], "path": safe_name}


@app.get("/api/files/{conv_id}/{name:path}")
async def sandbox_file(conv_id: str, name: str) -> FileResponse:
    """Serve files the agent produced in its sandbox (charts, GIF/MP4 animations, CSV)."""
    root = (SANDBOX_DIR / conv_id).resolve()
    target = (root / name).resolve()
    if not str(target).startswith(str(root)) or not target.is_file():
        raise HTTPException(404, "Berkas tidak ditemukan")
    return FileResponse(target, filename=target.name)


@app.delete("/api/documents/{doc_id}")
async def remove_document(doc_id: str) -> dict[str, Any]:
    store.delete_document(doc_id)
    return {"deleted": doc_id}


class ChatIn(BaseModel):
    conversation_id: str
    message: str
    mode: str | None = None
    model: str | None = None
    doc_ids: list[str] = []


@app.post("/api/chat")
async def chat(payload: ChatIn) -> StreamingResponse:
    conv = store.get_conversation(payload.conversation_id)
    if not conv:
        raise HTTPException(404, "Percakapan tidak ditemukan")
    if not payload.message.strip():
        raise HTTPException(400, "Pesan kosong")

    mode = get_mode(payload.mode or conv["mode"])
    model, replaced = usable_model(payload.model)
    conv_id = conv["id"]

    store.add_message(conv_id, "user", payload.message, {"docs": payload.doc_ids})
    if conv["title"] in ("Percakapan baru", ""):
        store.update_conversation(conv_id, title=auto_title(payload.message), mode=mode.id)
    else:
        store.update_conversation(conv_id, mode=mode.id)

    async def event_stream():
        collected: list[str] = []
        steps: list[dict[str, Any]] = []
        error: str | None = None
        started = time.time()
        yield sse("start", {"conversation_id": conv_id, "mode": mode.id, "model": model})
        if replaced:
            yield sse(
                "status",
                {"message": f"Model {replaced} belum aktif di runtime — memakai {model}."},
            )
        try:
            async for event in agent.run_agent(
                conv_id, mode, model, payload.message, payload.doc_ids
            ):
                if event["type"] == "token":
                    collected.append(event["delta"])
                if event["type"] == "final":
                    steps = event.get("steps", [])
                    collected = [event["content"]] if event["content"] else collected
                yield sse(event["type"], event)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            raw_error = f"{type(exc).__name__}: {exc}"
            log.exception("chat failed")
            error = friendly_error(raw_error)
            yield sse("error", {"message": error})

        answer = "".join(collected).strip()
        if answer or error:
            store.add_message(
                conv_id,
                "assistant",
                answer or f"⚠️ {error}",
                {
                    "steps": steps,
                    "model": model,
                    "mode": mode.id,
                    "ms": int((time.time() - started) * 1000),
                    "error": error,
                },
            )
        yield sse("done", {"ms": int((time.time() - started) * 1000)})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
