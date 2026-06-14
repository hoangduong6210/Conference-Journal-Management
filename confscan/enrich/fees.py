"""Quet phi dang ky best-effort tu trang chu hoi nghi.

Phi thuong nam o trang 'Registration' rieng va doi format lien tuc,
nen day chi la trich xuat gan dung: tim cac con so kem don vi tien te
gan tu khoa 'registration'/'fee'. Chay cham (1 request/conf) -> chi bat
khi co co --fees.
"""
import re
from typing import Optional

import requests

# NGUON DUY NHAT cho danh sach don vi tien te (quyet dinh PM 2026-06-12):
# query._CURRENCY_TO_USD — fees.py import, KHONG duplicate. An toan vi
# query.py khong import enrich/* (khong circular).
from ..query import _CURRENCY_TO_USD

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMEOUT = 15

# Don vi dai truoc (NT$ truoc $, US$ truoc $) de regex khong an mat prefix
_CUR_ALT = "|".join(re.escape(c.upper())
                    for c in sorted(_CURRENCY_TO_USD, key=len, reverse=True))
# So tien: co dau phan cach nghin (50,000 / 2.000.000 / 50 000) hoac so tron
_NUM_PAT = r"\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d{2})?|\d{2,7}(?:[.,]\d{2})?"
_MONEY = re.compile(
    r"(?:(?:{cur})\s?(?:{num}))|(?:(?:{num})\s?(?:{cur})(?![A-Za-z]))".format(
        cur=_CUR_ALT, num=_NUM_PAT),
    re.I,
)
_CONTEXT = re.compile(r"(registration|fee|early[- ]?bird|student)", re.I)


_REG_LINK = re.compile(
    r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>([^<]*(?:regist|registration)[^<]*)</a>',
    re.I,
)


def _extract_fees(html_text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html_text)
    fees = []
    for m in _MONEY.finditer(text):
        start = max(0, m.start() - 200)
        window = text[start:m.end() + 100]
        if _CONTEXT.search(window):
            val = m.group(0).strip()
            # Gan nhan muc phi SV de loc 'student-friendly' nhan ra
            if re.search(r"student|sinh\s*vi[eê]n|学生|學生", window, re.I):
                val = "Student: " + val
            if val not in fees:
                fees.append(val)
        if len(fees) >= 3:
            break
    return " / ".join(fees)


def _extract_reg_link(html_text: str, base_url: str) -> str:
    from urllib.parse import urljoin
    for m in _REG_LINK.finditer(html_text):
        href = m.group(1).strip()
        if href.startswith(("javascript:", "#", "mailto:")):
            continue
        return urljoin(base_url, href)
    return ""


def fetch_fee_and_reg(link: str):
    """Tra ve (fee_text, reg_link) best-effort tu trang chu hoi nghi.

    Neu tim duoc trang Registration rieng thi quet them trang do de lay phi
    (phi thuong khong nam o trang chu).
    """
    if not link or "wikicfp.com" in link or "conferenceindex.org" in link:
        return "", ""
    try:
        resp = requests.get(link, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException:
        return "", ""

    fee = _extract_fees(resp.text)
    reg = _extract_reg_link(resp.text, resp.url)

    if reg and not fee:
        try:
            r2 = requests.get(reg, headers=HEADERS, timeout=TIMEOUT)
            r2.raise_for_status()
            fee = _extract_fees(r2.text)
        except requests.RequestException:
            pass
    return fee, reg


def fetch_fee(link: str) -> str:
    """Giu tuong thich cu: chi tra ve chuoi phi."""
    return fetch_fee_and_reg(link)[0]
