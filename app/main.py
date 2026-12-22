"""NARA - multi-function AI agent web app."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, models, store, tools
from .config import (
    ALLOWED_ORIGINS,
    DB_PATH,
    DEFAULT_MODEL,
    SANDBOX_DIR,
    STATIC_DIR,
    llm_credentials,
)
from .modes import get_mode, modes_payload

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("nara")

@asynccontextmanager
async def lifespan(_: FastAPI):
    store.init_db()
    log.info("database ready at %s", DB_PATH)
    yield


app = FastAPI(
    title="NARA - Multi-Function AI Agent", docs_url=None, redoc_url=None, lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Type"],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.middleware("http")
async def revalidate_assets(request: Request, call_next):
    """Serve fresh JS/CSS after a restart instead of a stale browser copy."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    elif path.startswith("/api/"):
        # Model catalogs and conversation lists must never come from cache.
        response.headers["Cache-Control"] = "no-store"
    return response

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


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
            "Model kehabisan waktu (batas 120 detik per langkah). Coba pertanyaan yang lebih "
            "spesifik, kurangi lampiran, atau ulangi sekali lagi."
        )
    if "not available for this api key" in raw.lower() or "team_model_access_denied" in raw.lower():
        return "Model ini tidak termasuk paket akun kamu. Pilih model lain di panel kiri."
    if "Agent run ended with status: error" in raw:
        return "Model ini sedang tidak bisa dipakai. Pilih model lain di panel kiri."
    if "Koneksi ke model gagal" in raw:
        return "Koneksi ke model terputus. Periksa jaringan lalu coba lagi."
    if "Kunci LLM" in raw:
        return raw
    return f"Terjadi kesalahan internal: {raw[:300]}"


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


def app_meta() -> dict[str, Any]:
    return {
        "name": "NARA",
        "tagline": "Satu agen, banyak kemampuan",
        "modes": len(modes_payload()),
        "tools": len(tools.TOOLS),
    }


@app.get("/api/app")
async def app_info() -> dict[str, Any]:
    return app_meta()


@app.get("/api/bootstrap")
async def bootstrap() -> dict[str, Any]:
    catalog = await models.fetch_models()
    default = DEFAULT_MODEL if any(m["id"] == DEFAULT_MODEL for m in catalog) else catalog[0]["id"]
    return {
        "app": app_meta(),
        "modes": modes_payload(),
        "models": catalog,
        "default_model": default,
        "conversations": store.list_conversations(),
    }


@app.get("/api/memories")
async def memories() -> dict[str, Any]:
    return {"memories": store.list_memories()}


@app.delete("/api/memories/{key}")
async def remove_memory(key: str) -> dict[str, Any]:
    store.delete_memory(key)
    return {"deleted": key}


@app.post("/api/models/refresh")
async def refresh_models() -> dict[str, Any]:
    return {"models": await models.fetch_models(force=True)}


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
    model = payload.model or DEFAULT_MODEL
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
        stopped = False
        started = time.time()
        yield sse("start", {"conversation_id": conv_id, "mode": mode.id, "model": model})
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
            stopped = True
            raise
        except Exception as exc:  # noqa: BLE001
            raw_error = f"{type(exc).__name__}: {exc}"
            log.exception("chat failed")
            error = friendly_error(raw_error)
            yield sse("error", {"message": error})
        finally:
            # A client that stops mid-answer still gets the partial text saved.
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
                        "stopped": stopped,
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
