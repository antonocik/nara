# AGENTS.md

Catatan kerja untuk agen yang melanjutkan proyek ini.

## Menjalankan & memverifikasi

```bash
pip install -r requirements.txt
./run.sh                                     # port 12000
curl -s localhost:12000/api/health
```

Verifikasi alur chat (SSE) tanpa browser:

```bash
CID=$(curl -s -X POST localhost:12000/api/conversations -H 'Content-Type: application/json' \
  -d '{"mode":"general"}' | python -c 'import json,sys;print(json.load(sys.stdin)["id"])')
curl -N -X POST localhost:12000/api/chat -H 'Content-Type: application/json' \
  -d "{\"conversation_id\":\"$CID\",\"message\":\"Hitung 4839*291 dengan kalkulator\",\"mode\":\"general\"}"
```

Ada test suite di `tests/` (butuh app berjalan):

```bash
python -m pytest tests -q              # 65 uji, ~100 detik
NARA_LLM=0 python -m pytest tests -q   # lewati uji yang memanggil model
```

Uji yang membaca `data/` langsung (`test_upload_sanitizes_filename`, uji memori)
otomatis di-skip bila `NARA_URL` bukan instance lokal :12000.

Lingkungan runtime bisa di-reset: `~/.local/lib/python3.13/site-packages` hilang dan
proses uvicorn ikut mati. `./run.sh` sudah memasang ulang dependensi bila perlu;
setelah reset, jalankan ulang `./run.sh` dan cek `/api/health`.

## Endpoint LLM runtime (penting)

- `/v1/chat/completions` di `127.0.0.1:60000` adalah **agen OpenHands**, bukan LLM
  polos: prompt selalu diawali system prompt OpenHands (~17k token).
- Hanya **pesan pengguna terakhir + system prompt** yang benar-benar dipakai
  model. Riwayat di `messages` tidak diikuti. Karena itu transkrip percakapan
  disisipkan ke system prompt (`agent._transcript`).
- Satu langkah dibatasi **120 detik** oleh runtime (balasan `504 Agent run
  timed out`). `_stream_step` mencoba sekali lagi bila belum ada token terkirim.
- `/v1/models` mengiklankan **semua** profil yang tersimpan, tapi hanya profil
  yang kuncinya punya akses ke modelnya yang benar-benar menjawab. Profil lain
  membalas `500 Agent run ended with status: error`. `app/models.py` karena itu
  mem-preflight tiap profil lewat `POST /api/profiles/{name}/validate` (ping 1
  token, tanpa menjalankan agen dan tanpa membuat percakapan) dan hanya
  menampilkan yang lolos. Jangan kembali memakai `/v1/models` mentah.
- Preflight butuh konfigurasi profil; ambil lewat `GET /api/profiles/{name}`
  dengan header `X-Expose-Secrets: encrypted`, lalu kirim apa adanya ke
  `/validate` (server yang mendekripsi). Jangan pakai `plaintext`: NARA tidak
  boleh memegang kredensial provider.
- Hasil katalog disimpan di `data/models.json` (TTL `MODEL_CACHE_TTL`, default 6
  jam). `MODEL_PREFLIGHT=0` mematikan penyaringan (berguna saat menunjuk
  `LLM_BASE_URL` ke endpoint non-runtime).
- Bila model yang diminta ditolak provider (403/404, atau
  `team_model_access_denied`), `_stream_completion` pindah sekali ke
  `DEFAULT_MODEL` dan mengirim event `status`; model itu juga dibuang dari
  katalog lewat `models.mark_unavailable`.
- Kredensial: `config.llm_credentials()` membaca `SESSION_API_KEY` dari proses
  `openhands-agent-server` (atau env `LLM_API_KEY`). Header wajib
  `X-Session-API-Key`.

## Menambah / mengganti model

Katalog NARA = profil runtime yang lolos preflight. Akun ini hanya punya akses
ke `openhands/deepseek-v4.1-flash` (profil `Default`) dan
`openhands/deepseek-v4-flash` (profil `deepseek-v4-flash`); 52 model lain di
`/api/llm/models/verified` ditolak `team_model_access_denied`.

Membuat profil baru (butuh kunci terenkripsi dari profil yang sudah jalan,
server yang mendekripsi — NARA tidak pernah memegang kredensial plaintext):

```bash
# 1. ambil konfigurasi profil yang sudah valid
curl -s localhost:60000/api/profiles/Default -H "X-Session-API-Key: $KEY" \
     -H "X-Expose-Secrets: encrypted"
# 2. simpan sebagai profil baru dengan model lain
curl -s -X POST localhost:60000/api/profiles/<nama> -H "X-Session-API-Key: $KEY" \
     -H "X-Expose-Secrets: encrypted" -H 'Content-Type: application/json' \
     -d '{"llm": {... , "model": "openhands/<model>"}}'
# 3. uji profil, lalu segarkan katalog NARA
curl -s -X POST localhost:60000/api/profiles/<nama>/validate -H "X-Session-API-Key: $KEY" \
     -H "X-Expose-Secrets: encrypted" -H 'Content-Type: application/json' -d '{"llm": {...}}'
curl -s -X POST localhost:12000/api/models/refresh
```

Nama profil menjadi id model dengan awalan `openhands_`, jadi beri nama
`deepseek-v4-flash` (bukan `openhands_deepseek-v4-flash`) agar id-nya rapi.
Profil lama yang kuncinya kedaluwarsa dibiarkan ada; preflight yang
menyembunyikannya dari panel.

## GitHub Pages

Situs publik `https://antonocik.github.io/nara/` dilayani dari `docs/` di
branch `main` (Pages: branch `main`, folder `/docs`). Jangan edit `docs/`
manual — bangun ulang:

```bash
python scripts/build_pages.py --api https://<host-backend-sandbox>
```

`docs/config.js` menyimpan `window.NARA_API`; kalau backend mati, UI
menampilkan kolom URL backend (tersimpan di `localStorage.nara_api`) atau bisa
dipaksa lewat `?api=...`. CORS di `app/main.py` (`NARA_ALLOWED_ORIGINS`,
default `*`) wajib ada, tanpa itu browser memblokir semua panggilan dari
github.io dengan pesan "Failed to fetch". `tests/test_app.py` menjaga dua hal
ini: header CORS dan `docs/` yang sinkron dengan `app/static/`.

## Dua port

Sandbox mengekspos dua host: `work-1` → port 12000 dan `work-2` → port 12001.
Jalankan instance di keduanya supaya kedua URL hidup:

```bash
./run.sh                       # 12000
APP_PORT=12001 ./run.sh &      # 12001
```

SQLite memakai WAL dan `timeout=5` sehingga dua proses boleh berbagi
`data/nara.db`. Kalau hanya 12000 yang hidup, work-2 membalas 502 dan browser
menampilkan "Failed to fetch".

Di UI, tombol ↻ di samping pilihan Model memanggil `POST /api/models/refresh`;
kalau katalog kosong, halaman mencoba refresh sendiri sekali dan menampilkan
spanduk "Backend tidak menjawab" saat backend benar-benar mati.

## Pencarian web

DuckDuckGo HTML diakses lewat proxy pembaca `https://r.jina.ai/` karena
Mojeek/DDG langsung sering diblokir. Bila hasil kosong, `web_search` mengulang
dengan kueri yang disederhanakan (`_simplify`). Snippet diambil dari tautan
kedua pada blok hasil — tautan pertama adalah judul.

## Catatan dari putaran pengujian

- `run_python` hanya menyetel direktori kerja, **bukan** kotak pasir keamanan:
  kode tetap bisa membaca berkas lain dan memakai jaringan. Jangan menulis klaim
  isolasi di dokumentasi. Alat file (`_safe_path`) memakai
  `Path.is_relative_to`, bukan `startswith`, supaya `conv_abc` tidak bisa
  membaca folder `conv_abcdef`.
- `openpyxl` wajib ada untuk unggah XLSX (pandas membutuhkannya saat menulis;
  pembacaan juga). Sudah masuk `requirements.txt` dan pengecekan `run.sh`.
- `GET /api/app`, `GET /api/memories`, dan `DELETE /api/memories/{key}` ada di
  README; jangan hapus rutenya tanpa memperbarui tabel API.
- Aset statis dikirim dengan `Cache-Control: no-cache`; tanpa itu browser
  memakai `app.js` lama setelah server di-restart.
- Uji XSS perender markdown ada di `tests/js/md_check.mjs` (dijalankan lewat
  `tests/test_frontend.py`, butuh Node). Semua keluaran `md()` harus lolos
  daftar tag yang diizinkan.

## Konvensi kode

- Python 3.13, tanpa framework selain FastAPI/httpx; frontend tanpa build step.
- Katalog model ada di `app/models.py`; jangan menaruh logika model di `main.py`.
- Alat baru: daftarkan di `tools.TOOLS` lalu tambahkan namanya ke `tools=[...]`
  pada mode di `modes.py`. Ikon UI dipetakan di `app/static/app.js` (`TOOL_ICONS`).
- Semua teks UI dan persona berbahasa Indonesia.
- Ikon UI memakai SVG inline (`ICONS` di `app.js`), jangan emoji: font emoji
  tidak tersedia di lingkungan browser runtime.
- Tangkapan layar README ada di `assets/screenshots/` dan dibuat dari app yang
  benar-benar berjalan: jalankan server di `:12000`, isi satu percakapan demo
  lewat `/api/chat` (pilih yang memakai alat, mis. `calculator`), lalu potret
  dengan chromium headless (`puppeteer-core`, `executablePath: /usr/bin/chromium`,
  `--no-sandbox`). Di halaman, set `localStorage.nara_conv` ke id percakapan itu
  sebelum load agar isi chat langsung terbuka, dan `#thread.scrollTop = 0` supaya
  potret mulai dari pertanyaan pengguna.
