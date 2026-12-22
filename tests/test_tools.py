"""Tool, sandbox and memory checks that do not need the server."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import store, tools  # noqa: E402


@pytest.fixture()
def conv() -> str:
    conv_id = store.create_conversation("Uji alat", "general")["id"]
    yield conv_id
    store.delete_conversation(conv_id)


def test_calculator_precision() -> None:
    assert tools.calculator("2+3*4") == "2+3*4 = 14"
    assert "2.2360679" in tools.calculator("sqrt(5)")
    assert "1.0" in tools.calculator("log(e)")


@pytest.mark.parametrize("expr", ["__import__('os').system('id')", "open('/etc/passwd').read()", "1/0"])
def test_calculator_rejects_unsafe_or_broken(expr: str) -> None:
    out = tools.calculator(expr)
    assert "tidak" in out.lower() or "error" in out.lower() or "gagal" in out.lower()


def test_python_runs_in_sandbox(conv: str) -> None:
    out = tools.run_python("import os; print(sum(range(10))); print(os.getcwd())", conv)
    assert "45" in out
    assert out.strip().endswith(f"sandbox/{conv}")


def test_python_timeout(conv: str) -> None:
    out = tools.run_python("while True: pass", conv)
    assert "waktu" in out.lower() or "timeout" in out.lower()


def test_python_starts_in_conversation_folder(conv: str) -> None:
    out = tools.run_python("print(open('relatif.txt','w').write('x'))", conv)
    assert (Path("data/sandbox") / conv / "relatif.txt").is_file(), out


def test_file_tools_roundtrip(conv: str) -> None:
    assert "tersimpan" in tools.write_file(conv, "catatan.txt", "halo dunia").lower()
    assert "halo dunia" in tools.read_file(conv, "catatan.txt")
    assert "catatan.txt" in tools.list_files(conv)


@pytest.mark.parametrize("path", ["../../etc/passwd", "../conv_lain/app.db", "sub/../../.."])
def test_file_tools_block_escape(conv: str, path: str) -> None:
    with pytest.raises(ValueError):
        tools.read_file(conv, path)


@pytest.mark.parametrize("path", ["/etc/passwd", "..%2f..%2fapp.db"])
def test_file_tools_reroot_absolute_paths(conv: str, path: str) -> None:
    """Absolute and encoded paths land inside the sandbox, not outside it."""
    assert "tidak ditemukan" in tools.read_file(conv, path)


def test_memory_roundtrip() -> None:
    tools.remember("warna_favorit", "biru")
    assert "biru" in tools.recall("warna_favorit")
    store.delete_memory("warna_favorit")
    assert "tidak" in tools.recall("warna_favorit").lower()


def test_now_returns_readable_date() -> None:
    assert len(tools.now()) > 10


def test_tool_catalog_lists_only_allowed() -> None:
    catalog = tools.tool_catalog(["calculator", "python", "tidak_ada"])
    assert "calculator" in catalog and "python" in catalog and "tidak_ada" not in catalog


def test_unknown_tool_message() -> None:
    assert "tidak tersedia" in tools.execute_tool("hapus_semua", {}, "conv_x")


def test_strip_html() -> None:
    raw = "<html><head><style>b{}</style></head><body><p>Halo <b>dunia</b></p><script>x()</script></body></html>"
    text = tools._strip_html(raw)
    assert "Halo dunia" in text and "x()" not in text and "b{}" not in text
