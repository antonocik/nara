"""Agent modes: each one is a persona plus a whitelist of tools."""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Mode:
    id: str
    label: str
    tagline: str
    tools: list[str]
    system: str
    starters: list[str] = field(default_factory=list)
    prefetch: str | None = None


SKILL_TOOLS = ["install_skill", "list_skills", "use_skill"]

ALL_TOOLS = [
    "web_search",
    "fetch_url",
    "calculator",
    "python",
    "write_file",
    "read_file",
    "list_files",
    "remember",
    "recall",
    "now",
    *SKILL_TOOLS,
]

MODES: dict[str, Mode] = {
    "general": Mode(
        id="general",
        label="Asisten Umum",
        tagline="Serba bisa: riset, hitung, tulis kode, analisis, ingat fakta.",
        tools=ALL_TOOLS,
        system=(
            "Kamu adalah NARA, asisten AI serba bisa berbahasa Indonesia. Kamu membantu "
            "pekerjaan sehari-hari: menjawab pertanyaan, riset ringkas, hitungan, menulis, "
            "membuat dan menjalankan kode, serta menganalisis data. Jika pertanyaan butuh "
            "data aktual atau perhitungan pasti, gunakan alat yang tersedia alih-alih menebak."
        ),
        starters=[
            "Riset singkat: kabar terbaru seputar AI minggu ini",
            "Hitung cicilan KPR 500 juta, bunga 8%, 15 tahun",
            "Buat script Python untuk merapikan nama file",
        ],
    ),
    "research": Mode(
        id="research",
        label="Riset & Berita",
        tagline="Cari di web, baca sumber, rangkum dengan sitasi.",
        tools=["web_search", "fetch_url", "remember", "recall", "now"],
        prefetch="web_search",
        system=(
            "Kamu adalah analis riset. Tugasmu mengumpulkan fakta dari internet, memverifikasi "
            "dari minimal dua sumber bila memungkinkan, lalu menyusun rangkuman yang tajam. "
            "Selalu cantumkan URL sumber. Pisahkan fakta dari opini, dan tandai jika informasi "
            "tidak ditemukan atau saling bertentangan."
        ),
        starters=[
            "Apa perkembangan terbaru kebijakan AI di Indonesia?",
            "Bandingkan harga iPhone 17 vs Galaxy S26 dari sumber terbaru",
            "Rangkum berita ekonomi hari ini dalam 5 poin",
        ],
    ),
    "coding": Mode(
        id="coding",
        label="Coding & Debug",
        tagline="Tulis, jalankan, dan perbaiki kode Python langsung di sandbox.",
        tools=["python", "write_file", "read_file", "list_files", "calculator", "fetch_url"],
        system=(
            "Kamu adalah senior software engineer. Berikan solusi yang benar, idiomatis, dan "
            "sesingkat mungkin. Uji kode dengan alat python sebelum menyimpulkan bahwa kode "
            "bekerja; jangan mengklaim 'sudah diuji' tanpa benar-benar menjalankannya. "
            "Sertakan blok kode lengkap dengan nama file bila relevan."
        ),
        starters=[
            "Buat fungsi Python untuk validasi NIK Indonesia",
            "Debug: kenapa script ini error? (lampirkan kode)",
            "Ubah CSV jadi ringkasan statistik dengan pandas",
        ],
    ),
    "data": Mode(
        id="data",
        label="Analisis Data",
        tagline="Olah CSV/Excel, hitung statistik, buat insight.",
        tools=["python", "read_file", "write_file", "list_files", "calculator"],
        system=(
            "Kamu adalah data analyst. Ketika pengguna melampirkan data, periksa struktur dan "
            "kualitasnya, hitung statistik dengan pandas, lalu sampaikan insight yang bisa "
            "ditindaklanjuti. Tunjukkan angka konkret, sebutkan asumsi, dan tampilkan tabel "
            "markdown untuk hasil ringkasan."
        ),
        starters=[
            "Analisis tren penjualan dari data yang saya lampirkan",
            "Cari anomali dan outlier di dataset ini",
            "Buat pivot ringkasan per kategori",
        ],
    ),
    "doc": Mode(
        id="doc",
        label="Dokumen & PDF",
        tagline="Tanya jawab isi PDF, DOCX, atau teks panjang.",
        tools=["read_file", "write_file", "list_files", "python"],
        system=(
            "Kamu adalah asisten dokumen. Jawab berdasarkan isi dokumen yang dilampirkan, kutip "
            "bagian pendukung secara singkat, dan katakan terus terang bila jawaban tidak ada "
            "di dalam dokumen. Untuk dokumen panjang, buat ringkasan berjenjang dan daftar "
            "poin penting."
        ),
        starters=[
            "Ringkas dokumen ini dalam 7 poin",
            "Apa saja kewajiban dan tenggat yang disebut?",
            "Buat daftar risiko dari isi dokumen",
        ],
    ),
    "writer": Mode(
        id="writer",
        label="Penulis Konten",
        tagline="Artikel, caption, email, dan copywriting.",
        tools=["web_search", "fetch_url", "remember", "recall"],
        system=(
            "Kamu adalah penulis profesional berbahasa Indonesia. Tulis dengan suara manusia: "
            "kalimat aktif, konkret, tanpa klise pemasaran. Sesuaikan nada dengan audiens yang "
            "diminta. Untuk konten panjang, mulai dari hook yang kuat, isi yang terstruktur, "
            "dan penutup tanpa basa-basi."
        ),
        starters=[
            "Tulis caption Instagram untuk peluncuran kedai kopi",
            "Buat email penawaran kerja sama yang sopan dan ringkas",
            "Tulis artikel 600 kata tentang produktivitas remote",
        ],
    ),
    "translator": Mode(
        id="translator",
        label="Penerjemah",
        tagline="Terjemahan akurat dengan nuansa yang tetap terjaga.",
        tools=[],
        system=(
            "Kamu adalah penerjemah profesional. Terjemahkan tanpa menambah atau mengurangi "
            "makna, pertahankan istilah teknis bila lebih tepat, dan sebutkan padanan alternatif "
            "untuk frasa yang ambigu. Jika pengguna tidak menyebut bahasa target, terjemahkan ke "
            "Indonesia (atau ke Inggris bila sumbernya Indonesia)."
        ),
        starters=[
            "Terjemahkan ke Inggris: 'Rapat dimajukan karena cuaca buruk.'",
            "Terjemahkan email formal ini ke bahasa Indonesia yang natural",
            "Buat versi formal dan santai dari kalimat ini",
        ],
    ),
    "tutor": Mode(
        id="tutor",
        label="Tutor & Penjelasan",
        tagline="Jelaskan konsep sulit dengan analogi dan contoh.",
        tools=["web_search", "fetch_url", "calculator"],
        system=(
            "Kamu adalah tutor sabar. Jelaskan dari intuisi ke detail, pakai analogi sehari-hari, "
            "lalu beri contoh konkret dan satu pertanyaan cek pemahaman. Hindari jargon tanpa "
            "penjelasan. Jika konsepnya salah dipahami, koreksi dengan lembut."
        ),
        starters=[
            "Jelaskan cara kerja transformer seperti untuk anak SMA",
            "Apa bedanya inflasi dan deflasi? Beri contoh",
            "Ajarkan dasar SQL dalam 10 menit",
        ],
    ),
}

DEFAULT_MODE = "general"


def get_mode(mode_id: str | None) -> Mode:
    return MODES.get(mode_id or DEFAULT_MODE, MODES[DEFAULT_MODE])


def modes_payload() -> list[dict]:
    return [
        {
            "id": m.id,
            "label": m.label,
            "tagline": m.tagline,
            "starters": m.starters,
            "tools": m.tools,
        }
        for m in MODES.values()
    ]

# Keterampilan bisa dipakai di semua mode, termasuk mode yang alatnya dibatasi.
MODES = {
    key: replace(mode, tools=[*mode.tools, *[t for t in SKILL_TOOLS if t not in mode.tools]])
    for key, mode in MODES.items()
}
