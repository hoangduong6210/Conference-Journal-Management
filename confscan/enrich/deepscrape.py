# -*- coding: utf-8 -*-
"""Deep-scrape website hoi nghi: lan theo cac trang con quan trong
(Important Dates / Registration / CFP / Fees) de trich du lieu day du.

Trich duoc (best-effort):
- Ngay theo nhan: mo dang ky, deadline abstract/paper, notification,
  camera-ready, early-bird
- Phi dang ky + link trang dang ky
- JSON-LD schema.org Event (startDate/endDate/location/offers)
- Ghi chu quy trinh: double-blind, proceedings (Springer/IEEE/ACM),
  indexing (Scopus/EI/WoS)
"""
import json
import re
from typing import Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from ..render import render_page
from ..utils import iso
from .fees import _extract_fees, _extract_reg_link

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMEOUT = 20
MAX_SUBPAGES = 4
# HTML tho co text thuc duoi nguong nay -> kha nang trang JS-render
# (Google Sites/Wix...) -> thu Playwright neu da cai (xem render.py)
RENDER_MIN_TEXT = 800

# Nhan -> tu khoa nhan dien tren dong chua ngay (Anh + Trung + Viet)
DATE_LABELS = [
    ("reg_open", re.compile(
        r"registration\s+(open|opens|start|begins)|open\s+registration"
        r"|kick[- ]?off\s+registration"
        r"|開放(報名|註冊)|开放(报名|注册)|mở\s*đăng\s*ký", re.I)),
    ("abstract_deadline", re.compile(
        r"abstract\s+(submission|deadline|due)|摘要(截稿|截止)", re.I)),
    ("paper_deadline", re.compile(
        r"(paper|full[- ]paper|manuscript|submission)\s+(submission\s+)?"
        r"(deadline|due)|deadline\s+for\s+(paper|submission)"
        r"|截稿|投稿截止|徵稿截止|hạn\s*(chót\s*)?nộp\s*bài", re.I)),
    ("notification", re.compile(
        r"notification|acceptance|decision\s+(date|due)|review\s+result"
        r"|(審查|审查|錄取|录取)?結果?通知|thông\s*báo\s*(kết\s*quả)?", re.I)),
    ("camera_ready", re.compile(
        r"camera[- ]?ready|final\s+(version|paper|manuscript)"
        r"|完稿|定稿|bản\s*hoàn\s*chỉnh", re.I)),
    ("early_bird", re.compile(
        r"early[- ]?bird|early\s+registration|早鳥|早鸟", re.I)),
]

# Cac dinh dang ngay hay gap tren website hoi nghi
_DATE_PATTERNS = [
    re.compile(r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
               r"\s+\d{1,2}(?:st|nd|rd|th)?,?\s*20\d{2})\b", re.I),
    re.compile(r"\b(\d{1,2}(?:st|nd|rd|th)?\s+"
               r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,?"
               r"\s*20\d{2})\b", re.I),
    re.compile(r"\b(20\d{2}-\d{1,2}-\d{1,2})\b"),
    re.compile(r"\b(\d{1,2}/\d{1,2}/20\d{2})\b"),
    re.compile(r"(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日?)"),  # 2026年9月1日
    re.compile(r"\b(\d{1,2}[./]\d{1,2}[./]20\d{2})\b"),
]

SUBPAGE_HINTS = re.compile(
    r"(important[- ]?dates?|dates?|call[- ]?for[- ]?papers?|cfp|registration|"
    r"fees?|submission|authors?|重要日期|時程|时程|徵稿|征稿|報名|报名|註冊|注册|"
    r"đăng\s*ký|ngày\s*quan\s*trọng|nộp\s*bài)", re.I)

PROCESS_HINTS = [
    (re.compile(r"double[- ]?blind", re.I), "double-blind review"),
    (re.compile(r"single[- ]?blind", re.I), "single-blind review"),
    (re.compile(r"springer", re.I), "proceedings: Springer"),
    (re.compile(r"ieee\s*(xplore|proceedings|cs press)?", re.I), "proceedings: IEEE"),
    (re.compile(r"\bacm\b", re.I), "proceedings: ACM"),
    (re.compile(r"scopus", re.I), "indexed: Scopus"),
    (re.compile(r"ei\s*compendex", re.I), "indexed: EI Compendex"),
    (re.compile(r"web\s+of\s+science|wos\b", re.I), "indexed: Web of Science"),
]


def _clean_date_str(s: str) -> str:
    s = re.sub(r"(\d)(st|nd|rd|th)", r"\1", s).replace("Sept ", "Sep ")
    s = re.sub(r"\b(Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.\s*",
               r"\1 ", s)                      # 'Mar. 13' -> 'Mar 13'
    return re.sub(r",(?=\d)", ", ", s)         # 'June 22,2026' -> 'June 22, 2026'


def _find_date(text: str) -> str:
    """Tim ngay dau tien trong doan text, tra ve ISO hoac ''."""
    for pat in _DATE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        s = m.group(1)
        cjk = re.match(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})", s)
        if cjk:
            y, mo, d = cjk.groups()
            return "{}-{:0>2}-{:0>2}".format(y, mo, d)
        dmy = re.match(r"(\d{1,2})[./](\d{1,2})[./](20\d{2})", s)
        if dmy:
            a, b, y = (int(x) for x in dmy.groups())
            # uu tien ngay/thang (ngoai My); dao lai neu khong hop le
            d, mo = (a, b) if b <= 12 else (b, a)
            if mo <= 12 and d <= 31:
                return "{}-{:0>2}-{:0>2}".format(y, mo, d)
            continue
        d = iso(_clean_date_str(s))
        if d:
            return d
    return ""


def _fetch_raw(url: str) -> Optional[str]:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.text
    except requests.RequestException:
        return None


def _visible_len(html: str) -> int:
    """Do dai TEXT thuc (bo script/style/tag, gop khoang trang)."""
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                  flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return len(re.sub(r"\s+", " ", text).strip())


def _fetch(url: str) -> Optional[str]:
    """Fetch HTML; trang JS-render (text thuc < nguong) thi thu Playwright.

    Playwright tuy chon: chua cai -> render_page tra None, giu HTML tho
    (hanh vi cu). Chi dung ban render khi no co NHIEU text hon ban tho.
    """
    html = _fetch_raw(url)
    if html is not None and _visible_len(html) < RENDER_MIN_TEXT:
        rendered = render_page(url)
        if rendered and _visible_len(rendered) > _visible_len(html):
            return rendered
    return html


def _extract_jsonld(html: str) -> dict:
    """Doc schema.org Event tu <script type=application/ld+json>."""
    out = {}
    for m in re.finditer(
            r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>',
            html, re.S | re.I):
        try:
            data = json.loads(m.group(1).strip())
        except (json.JSONDecodeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for it in items:
            if not isinstance(it, dict):
                continue
            if "Event" not in str(it.get("@type", "")):
                continue
            if it.get("startDate"):
                out["event_start"] = iso(str(it["startDate"])[:10])
            if it.get("endDate"):
                out["event_end"] = iso(str(it["endDate"])[:10])
            loc = it.get("location") or {}
            if isinstance(loc, dict):
                addr = loc.get("address") or {}
                if isinstance(addr, dict):
                    if addr.get("addressLocality"):
                        out["city"] = addr["addressLocality"]
                    if addr.get("addressCountry"):
                        out["country"] = str(addr["addressCountry"])
            offers = it.get("offers") or []
            if isinstance(offers, dict):
                offers = [offers]
            prices = []
            for of in offers:
                if isinstance(of, dict) and of.get("price"):
                    prices.append("{} {}".format(
                        of.get("priceCurrency", ""), of["price"]).strip())
            if prices:
                out["fee_text"] = " / ".join(prices[:3])
    return out


def _extract_labeled_dates(html: str) -> dict:
    """Quet tung dong text, khop nhan (notification, camera-ready...) + ngay."""
    text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html,
                  flags=re.S | re.I)
    # Tach theo the dong/bang de nhan va ngay nam gan nhau
    raw_lines = re.split(r"</?(?:tr|li|p|div|h\d|br|td)[^>]*>", text, flags=re.I)
    segs = []
    for raw in raw_lines:
        line0 = re.sub(r"<[^>]+>", " ", raw)
        # Nhieu trang gom het 'Important Dates' vao 1 dong, phan cach bang
        # bullet (vd IMPACT: '✔ Abstract Deadline June 22 ✔ Notification...')
        for seg in re.split(r"[✔☑✓•●▪◆►★]|(?<=\d{4})\s*[|;]", line0):
            seg = re.sub(r"\s+", " ", seg).strip()
            if 2 < len(seg) < 300:
                segs.append(seg)

    out = {}
    for i, seg in enumerate(segs):
        for field, label_re in DATE_LABELS:
            if field in out or not label_re.search(seg):
                continue
            d = _find_date(seg)
            if not d:
                # Nhan va ngay co the o 2 o lien ke (bang 2 cot / 2 dong)
                for j in (i + 1, i + 2):
                    if j < len(segs) and len(segs[j]) < 60:
                        d = _find_date(segs[j])
                        if d:
                            break
            if d:
                out[field] = d
    return out


def _find_subpages(html: str, base_url: str) -> list:
    soup = BeautifulSoup(html, "html.parser")
    base_host = urlparse(base_url).netloc
    found, seen = [], set()
    for a in soup.find_all("a", href=True):
        label = " ".join([a.get_text(" ", strip=True), a["href"]])
        if not SUBPAGE_HINTS.search(label):
            continue
        url = urljoin(base_url, a["href"])
        if urlparse(url).netloc != base_host or url.split("#")[0] in seen:
            continue
        if url.lower().endswith((".pdf", ".doc", ".docx", ".zip", ".jpg", ".png")):
            continue
        seen.add(url.split("#")[0])
        found.append(url)
        if len(found) >= MAX_SUBPAGES:
            break
    return found


def _extract_process(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    notes = []
    for pat, note in PROCESS_HINTS:
        if pat.search(text) and note not in notes:
            notes.append(note)
    return " · ".join(notes)


def deep_scrape(link: str) -> dict:
    """Quet sau 1 website hoi nghi. Tra ve dict cac field khong rong."""
    if not link:
        return {}
    home = _fetch(link)
    if home is None:
        return {}

    result = {}
    result.update(_extract_jsonld(home))
    result.update(_extract_labeled_dates(home))
    fee = _extract_fees(home)
    if fee:
        result["fee_text"] = fee
    reg = _extract_reg_link(home, link)
    if reg:
        result["reg_link"] = reg
    process = _extract_process(home)

    # Lan theo cac trang con: Important Dates / Registration / CFP / Fees
    for sub_url in _find_subpages(home, link):
        sub = _fetch(sub_url)
        if sub is None:
            continue
        for k, v in _extract_labeled_dates(sub).items():
            result.setdefault(k, v)
        if "fee_text" not in result:
            fee = _extract_fees(sub)
            if fee:
                result["fee_text"] = fee
        if "reg_link" not in result and re.search(r"registr", sub_url, re.I):
            result["reg_link"] = sub_url
        p2 = _extract_process(sub)
        for note in p2.split(" · "):
            if note and note not in process:
                process = (process + " · " + note).strip(" ·")

    if process:
        result["process"] = process
    return {k: v for k, v in result.items() if v}
