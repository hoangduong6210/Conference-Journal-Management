# -*- coding: utf-8 -*-
"""Render trang JS bang Playwright (TUY CHON — Sprint 3 muc 4, quyet dinh PM).

Playwright KHONG nam trong requirements.txt bat buoc: chua cai thi moi thu
van chay nhu cu (render_page tra ve None + log huong dan cai DUNG 1 LAN).
Cai tuy chon:
    py -m pip install playwright
    py -m playwright install chromium

Dung cho cac trang render bang JavaScript (Google Sites, Wix...) ma HTML
tho gan nhu rong — probe_url/deep_scrape goi render_page khi text thuc
cua HTML tho duoi nguong (xem url_import.py / enrich/deepscrape.py).
"""
from typing import Optional

INSTALL_HINT = ("playwright chua cai — py -m pip install playwright "
                "&& py -m playwright install chromium")

_warned = False  # chi log huong dan cai 1 lan / process


def is_available() -> bool:
    """True neu package playwright da duoc cai (chua chac chromium da tai —
    render_page van best-effort tra None neu launch fail)."""
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def render_page(url: str, timeout_ms: int = 20000) -> Optional[str]:
    """Render 1 trang bang Chromium headless, tra ve HTML sau khi JS chay.

    Best-effort moi nhanh:
    - playwright chua cai -> None (log INSTALL_HINT dung 1 lan, KHONG no).
    - goto cho 'networkidle' nhung timeout mem: het gio van lay page.content().
    - moi loi khac (chromium chua tai, mang loi...) -> None.
    """
    global _warned
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        if not _warned:
            print("[render] " + INSTALL_HINT)
            _warned = True
        return None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.goto(url, timeout=timeout_ms,
                          wait_until="domcontentloaded")
                try:  # timeout mem: trang quang cao/analytics co the keo dai
                    page.wait_for_load_state("networkidle",
                                             timeout=timeout_ms)
                except Exception:
                    pass
                html = page.content()
            finally:
                browser.close()
        return html
    except Exception as e:
        print("[render] loi render {}: {}".format(
            url, str(e).splitlines()[0][:160] if str(e) else type(e).__name__))
        return None
