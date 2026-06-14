# -*- coding: utf-8 -*-
"""Them conference thu cong tu URL bat ky (workshop nho, trang Google Sites...).

Cac trang nay khong nam trong nguon index nao va thuong render bang JS,
nen chi trich xuat best-effort de prefill form - user kiem tra/bo sung tay.
Entry luu voi source='manual' va tracked=1 (khong bao gio bi prune).
"""
import re
from typing import Optional

import requests

from .enrich.fees import _extract_fees
from .models import Conference
from .regions import country_to_region
from .render import is_available as _render_available
from .render import render_page
from .utils import extract_year, iso

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMEOUT = 20
# Trang JS-render (Google Sites...) co HTML tho gan rong: text thuc duoi
# nguong nay -> thu render bang Playwright (neu da cai, xem render.py)
RENDER_MIN_TEXT = 800


def _strip_text(html: str) -> str:
    """Bo script/style/tag -> text thuc nguoi doc thay."""
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                  flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()

_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_OG = re.compile(
    r'<meta[^>]+property=["\']og:(title|description)["\'][^>]+content=["\']([^"\']+)', re.I)
_DEADLINE_NEAR = re.compile(
    r"(?:deadline|submission|submit by|due)[^.<>]{0,80}?"
    r"((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+20\d{2}"
    r"|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]20\d{2})",
    re.I,
)
_FREE = re.compile(r"\b(free of charge|no registration fee|free registration|"
                   r"registration[^.<>]{0,40}free)\b", re.I)


def probe_url(url: str) -> dict:
    """Lay thong tin best-effort tu 1 URL de prefill form them thu cong.

    Tra ve dict: name, year, deadline, fee, note. Truong nao khong trich
    duoc se rong - user dien tay (vd: Google Sites render bang JS).
    """
    out = {"name": "", "year": None, "deadline": "", "fee": "", "note": ""}
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        html = resp.text
    except requests.RequestException as e:
        out["note"] = "Khong tai duoc trang: {}".format(e)
        return out

    # Trang JS-render: HTML tho gan nhu khong co text -> thu Playwright
    # (tuy chon; chua cai thi render_page tra None va giu hanh vi cu)
    text = _strip_text(html)
    if len(text) < RENDER_MIN_TEXT:
        rendered = render_page(url)
        if rendered and len(_strip_text(rendered)) > len(text):
            html = rendered
            text = _strip_text(html)

    m = _TITLE.search(html)
    if m:
        title = re.sub(r"\s+", " ", m.group(1)).strip()
        title = re.sub(r"\s*[-|]\s*(Google\s*Sites?|Home(page)?)\s*$", "", title, flags=re.I)
        out["name"] = title
    for prop, content in _OG.findall(html):
        if prop == "title" and not out["name"]:
            out["name"] = content.strip()

    out["year"] = extract_year(out["name"]) or extract_year(url)

    dm = _DEADLINE_NEAR.search(text)
    if dm:
        out["deadline"] = iso(dm.group(1)) or dm.group(1)

    if _FREE.search(text):
        out["fee"] = "Free"
    else:
        out["fee"] = _extract_fees(html)

    if "sites.google.com" in url and not out["deadline"]:
        if _render_available():
            out["note"] = ("Da render JS (Playwright) nhung khong thay "
                           "deadline - vui long kiem tra/dien tay.")
        else:
            out["note"] = ("Trang Google Sites render bang JavaScript - "
                           "cai Playwright (xem README, tuy chon) de trich "
                           "tu dong, hoac dien tay.")
    return out


def build_manual(acronym: str, name: str, link: str, year: Optional[int] = None,
                 paper_deadline: str = "", country: str = "", city: str = "",
                 fee_text: str = "", topics: str = "", target: str = "",
                 reg_link: str = "", process: str = "") -> Conference:
    return Conference(
        source="manual",
        acronym=acronym.strip(),
        name=name.strip(),
        year=year,
        link=link.strip(),
        paper_deadline=iso(paper_deadline) or paper_deadline,
        country=country.strip(),
        city=city.strip(),
        region=country_to_region(country),
        fee_text=fee_text.strip(),
        topics=topics.strip(),
        target=target.strip(),
        reg_link=reg_link.strip(),
        process=process.strip(),
        tracked=1,
    )
