# -*- coding: utf-8 -*-
"""Test render.py + hook nguong-text trong probe_url/deep_scrape (Sprint 3).

KHONG goi browser that, KHONG goi mang: playwright "vang mat" duoc gia lap
bang sys.modules[...] = None (import se ImportError); render_page duoc
monkeypatch trong test hook. Kem test sentinel da-thu DOAJ (Sprint 3 muc 2).

Chay: py -m pytest tests/ -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan import render as render_mod
from confscan import url_import
from confscan.db import Database
from confscan.enrich import deepscrape
from confscan.journal_sources import (
    DOAJ_MISS, DOAJ_NO_APC, enrich_doaj,
)
from confscan.journals import Journal, all_journals, upsert_journals

# HTML "trang JS": text thuc gan rong (kieu Google Sites tho)
JS_SHELL_HTML = (
    "<html><head><title>AIUSR 2026 Workshop</title>"
    "<script>var data = '" + "x" * 3000 + "';</script>"
    "<style>body{color:red}" + "y" * 1000 + "</style>"
    "</head><body><div id='root'></div></body></html>"
)

# HTML sau khi render JS: co title + deadline + ngay co nhan + nhieu text
RENDERED_HTML = (
    "<html><head><title>AIUSR 2026 Workshop</title></head><body>"
    "<p>Welcome to the AIUSR 2026 international workshop on AI for "
    "university social responsibility. " + ("Lorem ipsum dolor sit amet. " * 40)
    + "</p><table><tr><td>Submission deadline</td><td>March 15, 2026</td></tr>"
    "<tr><td>Notification</td><td>April 10, 2026</td></tr></table>"
    "<p>Registration is free of charge.</p></body></html>"
)

# HTML tinh binh thuong: du text (> nguong 800) -> KHONG duoc goi render
STATIC_HTML = (
    "<html><head><title>Static Conf 2026</title></head><body><p>"
    + ("Plenty of real visible text here. " * 50)
    + "Submission deadline March 15, 2026.</p></body></html>"
)


class _FakeResp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass


# ------------------------------------------------ render.py: vang mat ----

def _block_playwright(monkeypatch):
    """Gia lap playwright CHUA cai: sys.modules entry = None -> ImportError."""
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)


def test_render_page_missing_returns_none_no_raise(monkeypatch, capsys):
    _block_playwright(monkeypatch)
    monkeypatch.setattr(render_mod, "_warned", False)
    assert render_mod.render_page("https://example.com") is None
    out1 = capsys.readouterr().out
    assert "playwright chua cai" in out1
    # log huong dan chi in 1 lan / process
    assert render_mod.render_page("https://example.com") is None
    assert "playwright chua cai" not in capsys.readouterr().out


def test_is_available_false_when_missing(monkeypatch):
    _block_playwright(monkeypatch)
    assert render_mod.is_available() is False


def test_is_available_returns_bool():
    assert render_mod.is_available() in (True, False)


# ------------------------------------- probe_url: nguong text -> render ----

def test_probe_url_renders_js_shell(monkeypatch):
    calls = []
    monkeypatch.setattr(url_import.requests, "get",
                        lambda *a, **k: _FakeResp(JS_SHELL_HTML))
    monkeypatch.setattr(url_import, "render_page",
                        lambda url, **k: calls.append(url) or RENDERED_HTML)
    out = url_import.probe_url("https://sites.google.com/view/aiusr2026")
    assert calls == ["https://sites.google.com/view/aiusr2026"]
    assert out["name"].startswith("AIUSR 2026")
    # deadline + fee phai den tu HTML RENDER (HTML tho khong he co)
    assert out["deadline"] == "2026-03-15"
    assert out["fee"] == "Free"


def test_probe_url_skips_render_when_enough_text(monkeypatch):
    monkeypatch.setattr(url_import.requests, "get",
                        lambda *a, **k: _FakeResp(STATIC_HTML))
    monkeypatch.setattr(
        url_import, "render_page",
        lambda url, **k: pytest.fail("render_page khong duoc goi khi du text"))
    out = url_import.probe_url("https://conf.example.org")
    assert out["name"] == "Static Conf 2026"
    assert out["deadline"] == "2026-03-15"


def test_probe_url_old_behavior_when_render_unavailable(monkeypatch):
    # render_page tra None (playwright chua cai) -> giu hanh vi cu, khong no
    monkeypatch.setattr(url_import.requests, "get",
                        lambda *a, **k: _FakeResp(JS_SHELL_HTML))
    monkeypatch.setattr(url_import, "render_page", lambda url, **k: None)
    monkeypatch.setattr(url_import, "_render_available", lambda: False)
    out = url_import.probe_url("https://sites.google.com/view/aiusr2026")
    assert out["name"].startswith("AIUSR 2026")   # title van lay duoc tu tho
    assert out["deadline"] == ""
    assert "Playwright" in out["note"]            # goi y cai tuy chon


def test_probe_url_ignores_render_with_less_text(monkeypatch):
    # Ban render NGAN hon ban tho (render loi/trang trang) -> giu ban tho
    monkeypatch.setattr(url_import.requests, "get",
                        lambda *a, **k: _FakeResp(JS_SHELL_HTML))
    monkeypatch.setattr(url_import, "render_page",
                        lambda url, **k: "<html><body></body></html>")
    out = url_import.probe_url("https://example.org/x")
    assert out["name"].startswith("AIUSR 2026")


# ------------------------------------ deep_scrape: nguong text -> render ----

def test_deepscrape_fetch_renders_js_shell(monkeypatch):
    monkeypatch.setattr(deepscrape, "_fetch_raw", lambda url: JS_SHELL_HTML)
    monkeypatch.setattr(deepscrape, "render_page",
                        lambda url, **k: RENDERED_HTML)
    result = deepscrape.deep_scrape("https://sites.google.com/view/aiusr2026")
    # ngay co nhan phai den tu HTML render
    assert result.get("paper_deadline") == "2026-03-15"
    assert result.get("notification") == "2026-04-10"


def test_deepscrape_fetch_skips_render_when_enough_text(monkeypatch):
    monkeypatch.setattr(deepscrape, "_fetch_raw", lambda url: STATIC_HTML)
    monkeypatch.setattr(
        deepscrape, "render_page",
        lambda url, **k: pytest.fail("render_page khong duoc goi khi du text"))
    assert deepscrape._fetch("https://conf.example.org") == STATIC_HTML


def test_deepscrape_fetch_old_behavior_when_render_unavailable(monkeypatch):
    monkeypatch.setattr(deepscrape, "_fetch_raw", lambda url: JS_SHELL_HTML)
    monkeypatch.setattr(deepscrape, "render_page", lambda url, **k: None)
    assert deepscrape._fetch("https://x.example") == JS_SHELL_HTML


def test_deepscrape_fetch_raw_none_no_render(monkeypatch):
    monkeypatch.setattr(deepscrape, "_fetch_raw", lambda url: None)
    monkeypatch.setattr(
        deepscrape, "render_page",
        lambda url, **k: pytest.fail("khong render khi fetch tho da fail"))
    assert deepscrape._fetch("https://down.example") is None


def test_visible_len_strips_script_style():
    assert deepscrape._visible_len(JS_SHELL_HTML) < 100
    assert deepscrape._visible_len(RENDERED_HTML) > 800


# ----------------------------- DOAJ: danh dau da-thu, khong hoi lai mai ----

@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    yield d
    d.close()


def _mk_journal(title, issn, quartile="Q1", apc_text=""):
    return Journal(source="scimago", title=title, issn=issn,
                   quartile=quartile, sjr=1.0, apc_text=apc_text)


def test_enrich_doaj_marks_miss_and_skips_next_run(monkeypatch, db):
    import confscan.journal_sources as js
    upsert_journals(db, [_mk_journal("Journal Khong OA", "11112222"),
                         _mk_journal("Da co APC", "33334444",
                                     apc_text="1000 USD")])
    monkeypatch.setattr(js.time, "sleep", lambda s: None)
    asked = []

    class _R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": []}  # khong co trong DOAJ

    def fake_get(url, **k):
        asked.append(url)
        return _R()

    monkeypatch.setattr(js.requests, "get", fake_get)
    stats = enrich_doaj(db, log=lambda *a: None, limit=10)
    # chi hoi journal CHUA co apc_text (1 cai), va danh dau da-thu
    assert stats["checked"] == 1 and stats["miss"] == 1
    marked = {j.issn: j.apc_text for j in all_journals(db)}
    assert marked["11112222"] == DOAJ_MISS
    assert marked["33334444"] == "1000 USD"
    # lan chay sau: khong con candidate nao -> khong hoi lai mai
    asked[:] = []
    stats2 = enrich_doaj(db, log=lambda *a: None, limit=10)
    assert stats2["checked"] == 0 and asked == []


def test_enrich_doaj_marks_found_without_apc(monkeypatch, db):
    import confscan.journal_sources as js
    upsert_journals(db, [_mk_journal("OA nhung khong ro APC", "55556666")])
    monkeypatch.setattr(js.time, "sleep", lambda s: None)

    class _R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": [{"bibjson": {}}]}  # co trong DOAJ, khong APC

    monkeypatch.setattr(js.requests, "get", lambda url, **k: _R())
    stats = enrich_doaj(db, log=lambda *a: None, limit=10)
    assert stats["found"] == 1 and stats["apc"] == 0
    j = all_journals(db)[0]
    assert j.apc_text == DOAJ_NO_APC and j.open_access == 1
    # lan sau khong hoi lai
    stats2 = enrich_doaj(db, log=lambda *a: None, limit=10)
    assert stats2["checked"] == 0


def test_enrich_doaj_error_not_marked(monkeypatch, db):
    # Loi mang -> KHONG danh dau, tuan sau thu lai
    import confscan.journal_sources as js
    upsert_journals(db, [_mk_journal("Loi mang", "77778888")])
    monkeypatch.setattr(js.time, "sleep", lambda s: None)

    def boom(url, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(js.requests, "get", boom)
    stats = enrich_doaj(db, log=lambda *a: None, limit=10)
    assert stats["errors"] == 1
    assert all_journals(db)[0].apc_text == ""
