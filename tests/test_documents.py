"""Upload handling for each supported document format."""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import httpx
import pytest

BASE = os.getenv("NARA_URL", "http://127.0.0.1:12000")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="module")
def api() -> httpx.Client:
    with httpx.Client(base_url=BASE, timeout=60) as client:
        client.get("/api/health").raise_for_status()
        yield client


@pytest.fixture()
def conv(api: httpx.Client) -> str:
    conv_id = api.post("/api/conversations", json={"mode": "docs"}).json()["id"]
    yield conv_id
    api.delete(f"/api/conversations/{conv_id}")


def upload(api: httpx.Client, conv_id: str, name: str, raw: bytes, mime: str) -> httpx.Response:
    return api.post(f"/api/upload?conversation_id={conv_id}", files={"file": (name, raw, mime)})


def make_pdf(text: str) -> bytes:
    """Smallest PDF that still carries extractable text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def test_pdf_upload(api: httpx.Client, conv: str) -> None:
    body = upload(api, conv, "laporan.pdf", make_pdf("Laporan penjualan Q3"), "application/pdf").json()
    assert body["chars"] >= len("Laporan penjualan Q3")
    assert api.get(f"/api/conversations/{conv}").json()["documents"][0]["filename"] == "laporan.pdf"


def test_docx_upload(api: httpx.Client, conv: str) -> None:
    import docx

    document = docx.Document()
    document.add_paragraph("Ringkasan kontrak kerja")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Nilai"
    table.rows[0].cells[1].text = "100 juta"
    raw = io.BytesIO()
    document.save(raw)
    body = upload(
        api, conv, "kontrak.docx", raw.getvalue(),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ).json()
    assert body["chars"] > 0


def test_xlsx_upload(api: httpx.Client, conv: str) -> None:
    import pandas as pd

    raw = io.BytesIO()
    with pd.ExcelWriter(raw, engine="openpyxl") as writer:
        pd.DataFrame({"produk": ["A", "B"], "harga": [10, 20]}).to_excel(
            writer, sheet_name="Harga", index=False
        )
    body = upload(
        api, conv, "harga.xlsx", raw.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ).json()
    assert body["chars"] > 0 and body["filename"] == "harga.xlsx"


def test_csv_upload(api: httpx.Client, conv: str) -> None:
    body = upload(api, conv, "data.csv", "nama,nilai\nAni,90\nBudi,80\n".encode(), "text/csv").json()
    assert body["chars"] > 0


@pytest.mark.parametrize("name,mime", [("foto.png", "image/png"), ("arsip.zip", "application/zip")])
def test_unsupported_formats_rejected(api: httpx.Client, conv: str, name: str, mime: str) -> None:
    assert upload(api, conv, name, b"\x89PNG\r\n\x1a\n", mime).status_code == 415


def test_broken_pdf_is_reported(api: httpx.Client, conv: str) -> None:
    resp = upload(api, conv, "rusak.pdf", b"%PDF-1.4 bukan pdf sungguhan", "application/pdf")
    assert resp.status_code == 422 and "Gagal membaca" in resp.json()["error"]


def test_document_text_reaches_prompt(api: httpx.Client, conv: str) -> None:
    body = upload(api, conv, "fakta.txt", "Kode produk NARA-7731 berwarna biru.".encode(), "text/plain").json()
    with api.stream(
        "POST",
        "/api/chat",
        json={
            "conversation_id": conv,
            "message": "Sebutkan kode produk dan warnanya dari dokumen.",
            "mode": "docs",
            "doc_ids": [body["id"]],
        },
        timeout=180,
    ) as resp:
        answer = "".join(
            line[5:] for line in resp.iter_lines() if line.startswith("data:") and '"final"' in line
        )
    assert "NARA-7731" in answer and "biru" in answer.lower()


# ------------------------------------------------------- extraction (no server)
def test_extract_text_pdf() -> None:
    from app.main import extract_text

    assert "Laporan penjualan Q3" in extract_text("a.pdf", make_pdf("Laporan penjualan Q3"))


def test_extract_text_docx() -> None:
    import docx

    from app.main import extract_text

    document = docx.Document()
    document.add_paragraph("Ringkasan kontrak kerja")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Nilai"
    table.rows[0].cells[1].text = "100 juta"
    raw = io.BytesIO()
    document.save(raw)
    text = extract_text("kontrak.docx", raw.getvalue())
    assert "Ringkasan kontrak kerja" in text and "Nilai | 100 juta" in text


def test_extract_text_xlsx() -> None:
    import pandas as pd

    from app.main import extract_text

    raw = io.BytesIO()
    with pd.ExcelWriter(raw, engine="openpyxl") as writer:
        pd.DataFrame({"produk": ["A"], "harga": [10]}).to_excel(writer, sheet_name="Harga", index=False)
    text = extract_text("harga.xlsx", raw.getvalue())
    assert "[Sheet Harga]" in text and "produk,harga" in text


def test_extract_text_csv_and_plain() -> None:
    from app.main import extract_text

    assert extract_text("a.csv", b"nama,nilai\nAni,90") == "nama,nilai\nAni,90"
    assert extract_text("a.md", b"# judul") == "# judul"
