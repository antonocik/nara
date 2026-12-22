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

## Pencarian web

DuckDuckGo HTML diakses lewat proxy pembaca `https://r.jina.ai/` karena
Mojeek/DDG langsung sering diblokir. Bila hasil kosong, `web_search` mengulang
dengan kueri yang disederhanakan (`_simplify`). Snippet diambil dari tautan
kedua pada blok hasil — tautan pertama adalah judul.

## Konvensi kode

- Python 3.13, tanpa framework selain FastAPI/httpx; frontend tanpa build step.
- Katalog model ada di `app/models.py`; jangan menaruh logika model di `main.py`.
- Alat baru: daftarkan di `tools.TOOLS` lalu tambahkan namanya ke `tools=[...]`
  pada mode di `modes.py`. Ikon UI dipetakan di `app/static/app.js` (`TOOL_ICONS`).
- Semua teks UI dan persona berbahasa Indonesia.
- Ikon UI memakai SVG inline (`ICONS` di `app.js`), jangan emoji: font emoji
  tidak tersedia di lingkungan browser runtime.
