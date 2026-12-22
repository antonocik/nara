#!/usr/bin/env python3
"""Bangun docs/ untuk GitHub Pages dari app/static.

UI NARA hanya HTML/CSS/JS, jadi bisa dilayani GitHub Pages. Otaknya (FastAPI)
tetap berjalan di server lain. Alamat backend ditanam di docs/config.js
sebagai window.NARA_API; kalau dikosongkan, halaman menampilkan kolom URL
backend saat backend tidak menjawab, jadi URL sandbox yang berganti-ganti tidak
mematikan situs.

Contoh:
    python scripts/build_pages.py --api https://contoh.prod-runtime.all-hands.dev
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "app" / "static"
DOCS_DIR = ROOT / "docs"

CONFIG_TEMPLATE = """/* Dibuat otomatis oleh scripts/build_pages.py - jangan diedit manual. */
window.NARA_API = "{api}";
window.NARA_PAGES = true;
"""


def main() -> None:
    parser = argparse.ArgumentParser(description="Build docs/ untuk GitHub Pages")
    parser.add_argument(
        "--api",
        default=os.getenv("NARA_PUBLIC_API", ""),
        help="URL backend NARA (tanpa slash di akhir). Kosong = pengguna mengisi sendiri di UI.",
    )
    args = parser.parse_args()
    api = args.api.rstrip("/")

    if DOCS_DIR.exists():
        shutil.rmtree(DOCS_DIR)
    shutil.copytree(STATIC_DIR, DOCS_DIR)
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")
    (DOCS_DIR / "config.js").write_text(CONFIG_TEMPLATE.format(api=api), encoding="utf-8")

    index = DOCS_DIR / "index.html"
    html = index.read_text(encoding="utf-8")
    if "config.js" not in html:
        html = html.replace(
            '<script src="/static/app.js',
            '<script src="config.js"></script>\n  <script src="/static/app.js',
        )
    # GitHub Pages menyajikan repo di sub-path /nara/, jadi aset harus relatif.
    html = html.replace("/static/", "./")
    index.write_text(html, encoding="utf-8")

    print(f"docs/ siap: {len(list(DOCS_DIR.iterdir()))} berkas, backend = {api or '(diisi pengguna)'}")


if __name__ == "__main__":
    main()
