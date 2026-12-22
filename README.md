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
- **Berkas hasil agen bisa diunduh** — grafik, CSV, GIF, atau MP4 yang dibuat agen di
  sandbox tampil langsung di chat (pemutar video/gambar) dan bisa diunduh lewat
  `/api/files/<id_percakapan>/<nama_berkas>`.
- **Pemilih model jujur** — saat start, NARA menguji tiap model sekali. Model yang tidak
  bisa menjawab ditandai "belum aktif" dan tidak bisa dipilih; kalau tetap terpilih,
  permintaan otomatis dialihkan ke model default dengan pemberitahuan.
- **UI gelap satu halaman** — tanpa framework, tanpa build step.

## Keterampilan (skill) dari GitHub

NARA bisa dipasangi keterampilan pihak ketiga lewat panel **Keterampilan** di sidebar, atau
cukup minta di chat: _"pasang skill dari https://github.com/anthropics/skills/tree/main/skills/pdf"_.

Bentuk tautan yang diterima:

| Tautan | Arti |
|---|---|
| `github.com/pemilik/repo` | akar repo (kalau repo itu satu keterampilan) |
| `github.com/pemilik/repo/tree/<branch>/<folder>` | folder keterampilan |
| `github.com/pemilik/repo/blob/<branch>/<folder>/SKILL.md` | berkas SKILL.md |
| `raw.githubusercontent.com/.../SKILL.md` | berkas mentah |
| `pemilik/repo/folder` | singkatan tanpa domain |

Aturan yang berlaku:

- Folder harus punya `SKILL.md` di akarnya (fallback: `README.md`). Frontmatter `name` dan
  `description` dipakai sebagai judul dan ringkasan.
- Hanya berkas teks yang diunduh (maks 40 berkas, 200 KB per berkas, 800 KB total).
- Sub-folder yang punya `SKILL.md` sendiri tidak diserap, supaya satu repo berisi banyak
  skill tidak tercampur.
- Instalasi **ditolak** bila isi keterampilan mengandung pola berbahaya: menyuruh mengabaikan
  aturan sebelumnya, `curl … | sh`, `rm -rf /`, kunci privat, token rahasia, atau permintaan
  mengirim kredensial. Temuan ringan (mis. menyebut "prompt sistem") hanya ditandai.
- Isi keterampilan diperlakukan sebagai bahan referensi, bukan perintah: prompt agen meminta
  NARA mengabaikan bagian yang meminta kredensial atau perubahan konfigurasi.
- Agen melihat indeks keterampilan aktif di prompt dan membaca isi lengkapnya lewat alat
  `use_skill`. Tersedia juga alat `install_skill` dan `list_skills`.

API: `GET /api/skills`, `POST /api/skills {"url": …}`, `PATCH /api/skills/{slug} {"enabled": …}`,
`DELETE /api/skills/{slug}`. Berkas tersimpan di `data/skills/<slug>/` dengan indeks
`data/skills/index.json`.

## Versi GitHub Pages

UI NARA statis, jadi bisa dilayani GitHub Pages; otaknya tetap berjalan di server sendiri.

```bash
python scripts/build_pages.py --api https://server-anda.example.com
```

Skrip ini menyalin `app/static` ke `docs/`, menulis `docs/config.js` berisi
`window.NARA_API`, dan menambah `.nojekyll`. Pages disetel ke branch `nara-app`, folder
`/docs` → https://antonocik.github.io/nara/. Backend harus mengizinkan origin Pages
(`ALLOWED_ORIGINS` atau `ALLOWED_ORIGIN_REGEX`), dan URL backend harus hidup — kalau
server mati, halaman tetap terbuka tapi status di sidebar berubah jadi "backend tidak
terjangkau".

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
| `GET` | `/api/models` | Daftar model + status `available` hasil uji runtime |
| `GET` | `/api/files/{conv_id}/{nama}` | Unduh berkas hasil kerja agen (sandbox) |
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

- `python` dan operasi file berjalan di `data/sandbox/<conversation_id>` dengan
  timeout 30 detik; tidak ada akses jaringan khusus dari sandbox.
- Alat dibatasi per mode — mode Penerjemah, misalnya, tidak bisa menjalankan kode.
- Sandbox punya Pillow, numpy, dan imageio + imageio-ffmpeg, jadi agen bisa membuat GIF/MP4
  sendiri secara prosedural (bukan model video). Berkasnya hanya bisa diakses lewat
  `/api/files/<id_percakapan>/...` dan tidak bisa keluar dari direktori sandbox.
- Runtime membatasi satu langkah LLM maksimal 120 detik. Jika terlampaui, NARA
  mencoba sekali lagi lalu memberi pesan yang jelas ke pengguna.
- Hanya model yang aktif di runtime yang bisa dipakai; model lain akan
  menghasilkan pesan "belum aktif", bukan kegagalan senyap.

## Struktur berkas

```
app/
  config.py    konfigurasi + resolusi kredensial LLM
  store.py     SQLite (percakapan, pesan, dokumen, memori)
  modes.py     definisi 8 mode
  tools.py     registry alat + sandbox python
  agent.py     loop agen, parsing tool-call, streaming
  main.py      FastAPI, SSE, unggah dokumen
  static/      index.html, styles.css, app.js
data/          app.db, sandbox/ (dibuat otomatis, tidak di-commit)
```
