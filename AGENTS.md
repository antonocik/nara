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

Tidak ada test suite; verifikasi dilakukan lewat endpoint nyata seperti di atas.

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
- Hanya model `openhands_Default` yang aktif di runtime ini; model lain membalas
  `500 Agent run ended with status: error`.
- Kredensial: `config.llm_credentials()` membaca `SESSION_API_KEY` dari proses
  `openhands-agent-server` (atau env `LLM_API_KEY`). Header wajib
  `X-Session-API-Key`.

## Pencarian web

DuckDuckGo HTML diakses lewat proxy pembaca `https://r.jina.ai/` karena
Mojeek/DDG langsung sering diblokir. Bila hasil kosong, `web_search` mengulang
dengan kueri yang disederhanakan (`_simplify`). Snippet diambil dari tautan
kedua pada blok hasil — tautan pertama adalah judul.

## Model & berkas hasil agen

- `main._probe_models_foreground()` menguji setiap model sekali saat startup (~60 detik,
  22 model) lalu mengisi `MODEL_PROBE`. `/api/models` dan `/api/bootstrap` menyertakan
  `available`; `usable_model()` mengalihkan model mati ke `DEFAULT_MODEL`.
- Tidak ada TTS lokal (espeak/pico/gtts tidak terpasang). Audio video dibuat
  sintetis dengan numpy (pad, bass, pluck, kick, whoosh FFT) lalu di-mux:
  `ffmpeg -i video.mp4 -i audio.wav -c:v copy -c:a aac -b:a 192k -shortest`.
  Biner ffmpeg diambil dari `imageio_ffmpeg.get_ffmpeg_exe()`.
- Sandbox punya Pillow, numpy, imageio + imageio-ffmpeg (tanpa ffmpeg di PATH — imageio
  membawa binernya sendiri), jadi `.gif` dan `.mp4` bisa dibuat. `tools.run_python`
  melaporkan berkas baru + tautan `/api/files/<conv>/<nama>`; frontend merendernya sebagai
  `<img>`/`<video>`/`<audio>` lewat `artifact()` di `app.js`.

## Konvensi kode

- Python 3.13, tanpa framework selain FastAPI/httpx; frontend tanpa build step.
- Alat baru: daftarkan di `tools.TOOLS` lalu tambahkan namanya ke `tools=[...]`
  pada mode di `modes.py`. Ikon UI dipetakan di `app/static/app.js` (`TOOL_ICONS`).
- Semua teks UI dan persona berbahasa Indonesia.
- Ikon UI memakai SVG inline (`ICONS` di `app.js`), jangan emoji: font emoji
  tidak tersedia di lingkungan browser runtime.

## Keterampilan dari GitHub
- `app/skills.py` menangani parse tautan (tree/blob/root/raw/singkatan), resolusi branch
  (nama branch boleh mengandung `/`), unduhan teks berbatas, dan pemindaian pola berbahaya.
- Alat `install_skill`, `list_skills`, `use_skill` ada di semua mode (`modes.SKILL_TOOLS`).
- Indeks keterampilan aktif disuntik ke system prompt oleh `agent.build_system_prompt`.
- Fixture uji: `tests/fixtures/skills/{aman,jahat}` — dipakai untuk memastikan skill jahat
  ditolak dan skill aman bisa dipasang lewat tautan GitHub sungguhan.

## Pelajaran (media & kejujuran)
- Permintaan video panjang mudah menabrak batas ~120 detik per langkah. `CAPABILITIES`
  memuat "Anggaran kerja media" (≤8 detik per render, 12–20 fps, ≤720p, gabung segmen
  dengan ffmpeg) dan cara membuat audio sintetis (numpy → WAV → `-c:a aac -shortest`).
- Model bisa mengarang "berkas sudah jadi". Dua penjaga di `app/agent.py`:
  langkah koreksi bila klaim artefak tanpa satu pun alat dijalankan, dan
  `_sanitize_links()` yang menghapus tautan `/api/files/...` yang tidak ada di sandbox.
