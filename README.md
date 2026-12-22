# NARA — satu agen, banyak kemampuan

NARA adalah agen AI multi-fungsi berbahasa Indonesia: satu percakapan yang bisa
mencari di web, menjalankan kode Python, menghitung, membaca dokumen yang kamu
lampirkan, dan mengingat fakta antar-percakapan. Semua berjalan lokal di satu
proses FastAPI dengan antarmuka web satu halaman.

![Antarmuka NARA di desktop: mode Analisis Data menjawab pertanyaan cicilan KPR dengan tiga kartu alat calculator, tabel hasil, dan blok rumus](assets/screenshots/nara-desktop.png)

## Fitur

- **8 mode kerja** — Asisten Umum, Riset & Berita, Coding & Debug, Analisis Data,
  Dokumen & PDF, Penulis Konten, Penerjemah, Tutor & Penjelasan. Tiap mode punya
  persona sendiri dan daftar alat yang diizinkan. Mode Riset otomatis melakukan
  pencarian awal agar jawaban selalu berpijak pada sumber terbaru.
- **Tool use nyata** — agen memanggil alat lewat protokol JSON, hasilnya
  dikembalikan ke agen sebelum ia menyusun jawaban. Maksimal 4 langkah per pesan,
  dan setiap pemanggilan tampil sebagai kartu yang bisa dibuka di dalam jawaban.
- **10 alat**: `web_search`, `fetch_url`, `calculator`, `python` (sandbox),
  `write_file`, `read_file`, `list_files`, `remember`, `recall`, `now`.
- **Unggah dokumen** — PDF, DOCX, XLSX, CSV, TXT, MD. Teks diekstrak, dikirim
  sebagai konteks, dan file aslinya disalin ke sandbox agar bisa diolah `pandas`.
- **Percakapan persisten** — riwayat, judul otomatis, dan memori jangka panjang
  tersimpan di SQLite (`data/app.db`).
- **Streaming SSE** — token mengalir real-time, kartu alat muncul saat dieksekusi,
  jawaban dirender sebagai Markdown (tabel, kode, tautan).
- **UI gelap satu halaman** — tanpa framework, tanpa build step. Responsif sampai
  layar ponsel, dengan laci riwayat dan pemilih model.

## Tangkapan layar

| Ponsel — jawaban | Ponsel — laci menu |
| --- | --- |
| <img src="assets/screenshots/nara-mobile.png" alt="NARA di ponsel menampilkan jawaban dengan tabel" width="290"> | <img src="assets/screenshots/nara-mobile-menu.png" alt="Laci menu NARA di ponsel berisi mode, riwayat, dan pemilih model" width="290"> |

| Panel kiri |
| --- |
| <img src="assets/screenshots/nara-sidebar.png" alt="Panel kiri NARA: delapan mode dengan jumlah alat, riwayat percakapan, pemilih model" width="290"> |

Tangkapan layar diambil dari aplikasi yang benar-benar berjalan (`chromium`
headless, 1440×900 dan 390×844), bukan mockup. Contoh percakapannya memakai mode
Analisis Data: pertanyaan cicilan KPR Rp500 juta, tiga panggilan `calculator`,
lalu tabel dan rumus anuitas.

## Menjalankan

```bash
./run.sh                       # memasang dependensi bila belum ada, lalu jalan di port 12000
```

Setara dengan `pip install -r requirements.txt && python -m uvicorn app.main:app --port 12000`.

Buka <http://localhost:12000>. Untuk menjalankan instance kedua (misalnya untuk
membandingkan konfigurasi), cukup ganti port — keduanya berbagi `data/app.db`:

```bash
APP_PORT=12001 python -m uvicorn app.main:app --port 12001
```

Semua respons `/api/*` dikirim dengan `Cache-Control: no-store` dan mengizinkan
lintas origin, jadi UI boleh dilayani dari host lain (GitHub Pages, CDN, atau
`file://`) tanpa cache basi.

## Konfigurasi

Semua opsional; nilai default sudah cocok untuk runtime OpenHands.

| Variabel | Default | Fungsi |
| --- | --- | --- |
| `LLM_BASE_URL` | `http://127.0.0.1:60000/v1` | Endpoint OpenAI-compatible |
| `LLM_API_KEY` | — | Kunci eksplisit (mis. kunci provider sendiri) |
| `SESSION_API_KEY` | dibaca otomatis | Kunci sesi agent-server runtime |
| `LLM_MODEL` | `openhands_Default` | Model default |
| `MODEL_PREFLIGHT` | `1` | Uji tiap model sebelum ditampilkan |
| `MODEL_CACHE_TTL` | `21600` | Umur cache katalog model (detik) |
| `AGENT_MAX_STEPS` | `4` | Batas langkah alat per pesan |
| `LLM_TIMEOUT` | `300` | Timeout HTTP ke LLM (detik) |
| `APP_PORT` | `12000` | Port server |
| `NARA_ALLOWED_ORIGINS` | `*` | Origin yang boleh memanggil API (dipisah koma) |

Bila `LLM_API_KEY` tidak diisi, NARA mencari kunci sesi agent-server lokal
(`SESSION_API_KEY` di proses `openhands-agent-server`) sehingga kredensial
provider tidak pernah dibaca atau disimpan. Untuk memakai provider lain, cukup
set `LLM_BASE_URL` + `LLM_API_KEY` ke endpoint OpenAI-compatible mana pun.

## Model yang tersedia

Panel kiri hanya menampilkan model yang benar-benar menjawab. Runtime tetap
mengiklankan semua profil yang tersimpan, padahal profil tanpa akses akan
membalas `500`/`403`; karena itu setiap profil diuji lebih dulu (ping satu token,
tanpa menjalankan agen) dan yang gagal disembunyikan. Hasilnya di-cache
`MODEL_CACHE_TTL` detik.

```bash
curl -s -X POST localhost:12000/api/models/refresh   # paksa uji ulang
```

Kalau model yang dipilih ternyata ditolak provider, NARA otomatis pindah ke model
default dan memberi tahu pengguna lewat status, bukan gagal.

**Umur model mengikuti kredensial, bukan aplikasi.** NARA tidak menyimpan API key
DeepSeek/OpenAI sendiri; ia meminjam kunci sesi runtime
(`SESSION_API_KEY` → `http://127.0.0.1:60000/v1`). Jadi model gratis yang muncul
sekarang hanya hidup selama runtime tempat NARA berjalan masih hidup. Untuk
pemakaian permanen, jalankan NARA di server sendiri dengan `LLM_API_KEY` milikmu.

## Hosting UI di GitHub Pages

UI-nya statis, jadi bisa dilayani GitHub Pages sementara otaknya tetap di
server lain:

```bash
python scripts/build_pages.py --api https://<host-backend>
```

Perintah itu menyalin `app/static/` ke `docs/`, menambah `config.js`
(`window.NARA_API`) dan `.nojekyll`. Pages disetel ke branch `main`, folder
`/docs`. Jangan edit `docs/` dengan tangan — ubah `app/static/`, lalu build ulang;
ada uji yang gagal kalau keduanya berbeda.

Kalau URL backend sudah mati, halaman menampilkan kolom "URL backend" berisi
tombol Simpan (disimpan di `localStorage.nara_api`), jadi situs tetap bisa
dipakai tanpa build ulang. Bisa juga lewat query: `?api=https://host-backend`.
Alamat `*.github.io` ditolak sebagai backend karena host statis membalas `404`
untuk GET dan `405` untuk POST.

## Arsitektur

```
browser ──HTTP/SSE──> FastAPI (app/main.py)
                        │
                        ├─ app/modes.py   persona + whitelist alat
                        ├─ app/agent.py   loop pikir → alat → observasi
                        ├─ app/tools.py   registry alat (sandbox, web, memori)
                        └─ app/store.py   SQLite: conversations, messages, documents, memories
                        │
                        └──/v1/chat/completions──> LLM (OpenAI-compatible)
```

Catatan desain: endpoint `/v1/chat/completions` yang dipakai runtime menjawab
berdasarkan *system prompt + pesan pengguna terakhir*, bukan seluruh riwayat.
Karena itu `agent.py` menaruh transkrip percakapan dan isi dokumen di system
prompt, dan setiap langkah mengirim ulang permintaan asli bersama hasil alat.
Ini membuat percakapan multi-giliran tetap nyambung tanpa bergantung pada
dukungan riwayat di sisi endpoint.

## API

| Metode | Path | Keterangan |
| --- | --- | --- |
| `GET` | `/api/health` | Status server + kesiapan LLM |
| `GET` | `/api/bootstrap` | Mode, model, percakapan, memori |
| `GET` | `/api/app` | Metadata aplikasi |
| `GET` | `/api/conversations` | Daftar percakapan |
| `GET` | `/api/conversations/{id}` | Satu percakapan + pesan |
| `POST` | `/api/conversations` | Buat percakapan (`{"mode": "..."}`) |
| `PATCH` | `/api/conversations/{id}` | Ganti judul / mode |
| `DELETE` | `/api/conversations/{id}` | Hapus percakapan |
| `POST` | `/api/upload?conversation_id=...` | Unggah dokumen (multipart) |
| `DELETE` | `/api/documents/{id}` | Hapus dokumen |
| `GET` | `/api/memories` · `DELETE /api/memories/{key}` | Kelola memori |
| `POST` | `/api/models/refresh` | Uji ulang semua model, segarkan katalog |
| `POST` | `/api/chat` | Streaming SSE: `step`, `token`, `tool_call`, `tool_result`, `replace`, `status`, `final`, `error` |

Contoh verifikasi cepat:

```bash
curl -s localhost:12000/api/health
CID=$(curl -s -X POST localhost:12000/api/conversations -H 'Content-Type: application/json' -d '{"mode":"general"}' | python -c 'import json,sys;print(json.load(sys.stdin)["id"])')
curl -N -X POST localhost:12000/api/chat -H 'Content-Type: application/json' \
  -d "{\"conversation_id\":\"$CID\",\"message\":\"Hitung 4839*291 dengan kalkulator\",\"mode\":\"general\"}"
```

## Keamanan dan batasan

- `python` dan operasi file berjalan dengan direktori kerja
  `data/sandbox/<conversation_id>` dan timeout 45 detik. Alat file (`read_file`,
  `write_file`, `list_files`) menolak path di luar folder itu. Ini batas
  **kerja**, bukan batas keamanan: kode Python yang dijalankan tetap bisa
  membaca berkas lain di mesin dan memakai jaringan, jadi jalankan NARA hanya
  untuk pengguna yang kamu percaya (default `APP_HOST=0.0.0.0` membuka akses
  dari jaringan lokal).
- Alat dibatasi per mode — mode Penerjemah, misalnya, tidak bisa menjalankan kode.
- CORS default `*` supaya UI di GitHub Pages bisa memanggil API. Kalau API-nya
  publik, set `NARA_ALLOWED_ORIGINS=https://situsmu` dan taruh autentikasi di
  depan NARA (reverse proxy) sebelum dipakai banyak orang.
- Runtime membatasi satu langkah LLM maksimal 120 detik. Jika terlampaui, NARA
  mencoba sekali lagi lalu memberi pesan yang jelas ke pengguna.

## Pengujian

```bash
python -m pip install pytest
python -m pytest tests -q                  # butuh app berjalan di :12000
NARA_LLM=0 python -m pytest tests -q       # lewati uji yang memanggil model
NARA_URL=http://127.0.0.1:12001 python -m pytest tests -q   # instance lain
```

Cakupannya: kontrak API, siklus percakapan, unggah PDF/DOCX/XLSX/CSV dan
penolakan format lain, kedelapan mode beserta batas alatnya, eksekusi alat,
percobaan keluar dari sandbox, fallback model, chat bersamaan, klien yang
memutus stream, permintaan rusak, header no-store, CORS, kesegaran build
`docs/`, serta uji XSS pada perender markdown.

## Struktur berkas

```
app/
  config.py    konfigurasi + resolusi kredensial LLM
  store.py     SQLite (percakapan, pesan, dokumen, memori)
  modes.py     definisi 8 mode
  tools.py     registry alat + sandbox python
  models.py    katalog model: preflight + cache
  agent.py     loop agen, parsing tool-call, streaming
  main.py      FastAPI, SSE, unggah dokumen
  static/      index.html, styles.css, app.js
assets/
  screenshots/ gambar untuk README
docs/          hasil build GitHub Pages (jangan diedit manual)
scripts/
  build_pages.py   app/static → docs/ + config.js
data/          app.db, sandbox/ (dibuat otomatis, tidak di-commit)
tests/         uji end-to-end, alat, dokumen, dan ketahanan
```

## Pemecahan masalah

| Gejala | Sebab | Solusi |
| --- | --- | --- |
| "Failed to fetch" saat membuka UI | backend mati atau URL-nya salah | isi URL backend di spanduk lalu Simpan; cek `curl <url>/api/health` |
| `Terjadi kesalahan. HTTP 405` di jawaban | POST dikirim ke host statis (GitHub Pages) | pastikan `docs/config.js` menunjuk backend, lalu build ulang `docs/` |
| Panel model kosong | katalog belum terisi atau kredensial ditolak | klik tombol ↻ di bawah panel model, atau `POST /api/models/refresh` |
| Model pindah sendiri saat chat | model yang dipilih ditolak provider | pilih model lain dari daftar; status akan menjelaskan alasannya |
| Jawaban berhenti di tengah | langkah LLM melewati batas waktu | kirim ulang; naikkan `LLM_TIMEOUT` bila perlu |
