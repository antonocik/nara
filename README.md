# NARA — satu agen, banyak kemampuan

NARA adalah agen AI multi-fungsi berbahasa Indonesia: satu percakapan yang bisa
mencari di web, menjalankan kode Python, menghitung, membaca dokumen yang kamu
lampirkan, dan mengingat fakta antar-percakapan. Semua berjalan lokal di satu
proses FastAPI dengan antarmuka web satu halaman.

## Fitur

- **8 mode kerja** — Asisten Umum, Riset & Berita, Coding & Debug, Analisis Data,
  Dokumen & PDF, Penulis Konten, Penerjemah, Tutor & Penjelasan. Tiap mode punya
  persona sendiri dan daftar alat yang diizinkan. Mode Riset otomatis melakukan
  pencarian awal agar jawaban selalu berpijak pada sumber terbaru.
- **Tool use nyata** — agen memanggil alat lewat protokol JSON, hasilnya
  dikembalikan ke agen sebelum ia menyusun jawaban. Maksimal 4 langkah per pesan.
- **10 alat**: `web_search`, `fetch_url`, `calculator`, `python` (sandbox),
  `write_file`, `read_file`, `list_files`, `remember`, `recall`, `now`.
- **Unggah dokumen** — PDF, DOCX, XLSX, CSV, TXT, MD. Teks diekstrak, dikirim
  sebagai konteks, dan file aslinya disalin ke sandbox agar bisa diolah `pandas`.
- **Percakapan persisten** — riwayat, judul otomatis, dan memori jangka panjang
  tersimpan di SQLite (`data/app.db`).
- **Streaming SSE** — token mengalir real-time, kartu alat muncul saat dieksekusi,
  jawaban dirender sebagai Markdown (tabel, kode, tautan).
- **UI gelap satu halaman** — tanpa framework, tanpa build step.

## Hosting UI di GitHub Pages

UI-nya statis, jadi bisa dilayani GitHub Pages sementara otaknya tetap di
server lain:

```bash
python scripts/build_pages.py --api https://<host-backend>
```

Perintah itu menyalin `app/static/` ke `docs/`, menambah `config.js`
(`window.NARA_API`) dan `.nojekyll`. Pages disetel ke branch `main`, folder
`/docs`. API mengizinkan lintas origin (`NARA_ALLOWED_ORIGINS`, default `*`).

Kalau URL backend sudah mati, halaman menampilkan kolom "URL backend" berisi
tombol Simpan (disimpan di `localStorage.nara_api`), jadi situs tetap bisa
dipakai tanpa build ulang. Bisa juga lewat query: `?api=https://host-backend`.

## Menjalankan

```bash
./run.sh                       # memasang dependensi bila belum ada, lalu jalan di port 12000
```

Setara dengan `pip install -r requirements.txt && python -m uvicorn app.main:app --port 12000`.

Buka <http://localhost:12000>.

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

Bila `LLM_API_KEY` tidak diisi, NARA mencari kunci sesi agent-server lokal
(`SESSION_API_KEY` di proses `openhands-agent-server`) sehingga kredensial
provider tidak pernah dibaca atau disimpan. Untuk memakai provider lain, cukup
set `LLM_BASE_URL` + `LLM_API_KEY` ke endpoint OpenAI-compatible mana pun.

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
| `POST` | `/api/conversations` | Buat percakapan (`{"mode": "..."}`) |
| `PATCH` | `/api/conversations/{id}` | Ganti judul / mode |
| `DELETE` | `/api/conversations/{id}` | Hapus percakapan |
| `POST` | `/api/upload?conversation_id=...` | Unggah dokumen (multipart) |
| `DELETE` | `/api/documents/{id}` | Hapus dokumen |
| `GET` | `/api/memories` · `DELETE /api/memories/{key}` | Kelola memori |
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
- Runtime membatasi satu langkah LLM maksimal 120 detik. Jika terlampaui, NARA
  mencoba sekali lagi lalu memberi pesan yang jelas ke pengguna.
- Daftar model di panel kiri hanya berisi model yang benar-benar menjawab.
  Runtime tetap mengiklankan semua profil yang tersimpan, padahal profil yang
  kuncinya tidak punya akses ke modelnya akan membalas `500`. Karena itu tiap
  profil diuji lebih dulu (ping 1 token, tanpa menjalankan agen) dan yang gagal
  disembunyikan. Model default adalah model gratis bawaan runtime
  (`deepseek-v4.1-flash`), dan pilihan kedua yang juga gratis adalah
  `deepseek-v4-flash`. Akun runtime ini hanya punya akses ke dua model itu;
  profil lain (Claude, GPT, Gemini, Qwen, dan seterusnya) ditolak provider
  dengan `team_model_access_denied` sehingga tidak muncul di panel.

  Untuk menambah model gratis lain, buat profil di runtime lalu segarkan
  katalog:

  ```bash
  curl -s -X POST localhost:12000/api/models/refresh
  ```
- Kalau model yang dipilih ternyata ditolak provider (403/404), NARA otomatis
  pindah ke model default dan memberi tahu pengguna lewat status, bukan gagal.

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
data/          app.db, sandbox/ (dibuat otomatis, tidak di-commit)
tests/         uji end-to-end, alat, dokumen, dan ketahanan
```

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
memutus stream, permintaan rusak, serta uji XSS pada perender markdown.
