# -*- coding: utf-8 -*-
"""Scraper 'university' - kham pha hoi nghi do cac TRUONG DAI HOC tu to chuc.

Cac hoi nghi nay (vd AIUSR cua DH Dai Diep/Dayeh, Taiwan) khong nam trong
nguon index nao (WikiCFP/conferenceindex), thuong free / co ho tro kinh phi.
Cach tiep can: tim qua DuckDuckGo (khong can API key) tren cac domain dai hoc
(.edu.tw, .edu.vn, .ac.jp...), roi probe tung trang de trich thong tin.
"""
import re
import time
from typing import List
from urllib.parse import parse_qs, quote, urlparse

import requests
from bs4 import BeautifulSoup

from ..models import Conference
from ..regions import country_to_region
from ..utils import extract_year, iso
from .base import BaseScraper, register

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMEOUT = 25
SLEEP_BETWEEN_QUERIES = 2.0

# Domain dai hoc -> quoc gia (mo rong duoc trong Settings sau nay)
UNI_DOMAINS = {
    "edu.tw": "Taiwan", "edu.vn": "Vietnam", "ac.jp": "Japan",
    "ac.kr": "South Korea", "edu.cn": "China", "edu.hk": "Hong Kong",
    "edu.sg": "Singapore", "ac.th": "Thailand", "edu.my": "Malaysia",
    "ac.id": "Indonesia", "ac.in": "India", "ac.uk": "United Kingdom",
    "edu.au": "Australia", "edu": "USA",
}

# Cau truy van mac dinh: {year} duoc thay bang nam hien tai/ke tiep
DEFAULT_QUERIES = [
    '"international conference" {year} site:edu.tw',
    '"international conference" {year} site:edu.vn',
    '"international conference" {year} site:ac.jp',
    '"international conference" {year} site:ac.kr',
    '"call for papers" {year} site:edu.sg',
    '"call for papers" conference {year} site:edu',          # dai hoc My
    '"international symposium" {year} site:ac.jp',
    '國際學術研討會 {year} site:edu.tw',
    '"hội thảo quốc tế" {year} site:edu.vn',
    '"hội thảo khoa học" {year} site:edu.vn',
    'conference {year} "free registration" OR scholarship site:edu.tw OR site:edu.vn',
    # Sprint 2: nganh Hospitality & Tourism Management (nhu cau user)
    '"international conference" tourism OR hospitality {year} site:edu.tw OR site:edu.vn',
    '"call for papers" "hospitality and tourism" {year} site:edu',
    # Nhieu truong host hoi nghi tren Google Sites (vd AIUSR cua DH Dai Diep:
    # sites.google.com/mail.dyu.edu.tw/...) - site:edu.tw KHONG quet trung
    '研討會 {year} site:sites.google.com edu.tw',
    'hội thảo {year} site:sites.google.com edu.vn',
    '"international conference" OR symposium {year} site:sites.google.com "edu.tw" OR "ac.jp"',
]

_CONF_WORDS = re.compile(
    r"(conference|symposium|workshop|congress|研討會|学术会议|學術|hội thảo|seminar)",
    re.I)
_ACRO = re.compile(r"\b([A-Z][A-Z0-9]{2,9})\b")


def _ddg_html(query: str, max_results: int) -> list:
    url = "https://html.duckduckgo.com/html/?q=" + quote(query)
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    if "complete the following challenge" in resp.text:
        return []  # bi CAPTCHA chan -> de engine khac thu
    soup = BeautifulSoup(resp.text, "html.parser")
    out = []
    for a in soup.select("a.result__a")[:max_results]:
        href = a.get("href", "")
        title = a.get_text(" ", strip=True)
        # Link DDG dang redirect: //duckduckgo.com/l/?uddg=<url-that>
        if "uddg=" in href:
            qs = parse_qs(urlparse(href).query)
            href = qs.get("uddg", [href])[0]
        if href.startswith("http"):
            out.append((href, title))
    return out


def _ddg_lite(query: str, max_results: int) -> list:
    url = "https://lite.duckduckgo.com/lite/?q=" + quote(query)
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    if "complete the following challenge" in resp.text:
        return []
    soup = BeautifulSoup(resp.text, "html.parser")
    out = []
    for a in soup.select("a.result-link")[:max_results]:
        href = a.get("href", "")
        if "uddg=" in href:
            qs = parse_qs(urlparse(href).query)
            href = qs.get("uddg", [href])[0]
        if href.startswith("http"):
            out.append((href, a.get_text(" ", strip=True)))
    return out


def _bing(query: str, max_results: int) -> list:
    """Bing RSS - khong can key, khong dinh trang consent nhu HTML."""
    import xml.etree.ElementTree as ET
    url = "https://www.bing.com/search?q={}&format=rss&count={}".format(
        quote(query), max_results)
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    out = []
    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError:
        return []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if link.startswith("http"):
            out.append((link, title))
        if len(out) >= max_results:
            break
    return out


def _mojeek(query: str, max_results: int) -> list:
    """Mojeek - index doc lap, than thien scraper, ho tro site:."""
    url = "https://www.mojeek.com/search?q=" + quote(query)
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    out = []
    for a in soup.select("ul.results-standard h2 a")[:max_results]:
        href = a.get("href", "")
        if href.startswith("http"):
            out.append((href, a.get_text(" ", strip=True)))
    return out


# Trang thai lan tim gan nhat - de caller (weekly scan/service) phan biet
# "khong co ket qua" vs "TAT CA engine fail/bi chan": "" | "ok" | "blocked"
last_status = ""


def _ddg_search(query: str, max_results: int = 10) -> list:
    """Tim web khong can API key: DDG html -> DDG lite -> Mojeek -> Bing RSS
    (fallback dan khi bi rate-limit/CAPTCHA). Tra ve [(url, title)].

    Khi ca 4 engine deu fail/khong co ket qua: set module-level
    `last_status='blocked'` va in canh bao de weekly log nhin thay
    (truoc day im lang tra [] -> scan "thanh cong gia" voi 0 conf)."""
    global last_status
    for engine in (_ddg_html, _ddg_lite, _mojeek, _bing):
        try:
            hits = engine(query, max_results)
        except requests.RequestException:
            continue
        if hits:
            last_status = "ok"
            return hits
    last_status = "blocked"
    # Query co the chua Unicode (研討會...) - ve ASCII cho an toan log cmd
    q_safe = query.encode("ascii", "replace").decode("ascii")
    print("  [search] tat ca engine bi chan/khong ket qua cho query: " + q_safe)
    return []


def _university_country(url: str) -> str:
    host = urlparse(url).netloc.lower()
    # Google Sites cua truong: sites.google.com/mail.dyu.edu.tw/...
    if "sites.google.com" in host:
        path_first = urlparse(url).path.strip("/").split("/")[0]
        host = path_first
    parts = host.split(".")
    for n in (3, 2, 1):
        tail = ".".join(parts[-n:])
        if tail in UNI_DOMAINS:
            return UNI_DOMAINS[tail]
    return ""


def _derive_acronym(title: str, url: str, year) -> str:
    m = _ACRO.search(title or "")
    title_acro = m.group(1) if m and not m.group(1).isdigit() else ""
    # Slug URL thuong chuan hon: .../2026aiusr/ -> AIUSR (title chi co 'USR')
    for seg in urlparse(url).path.strip("/").split("/"):
        s = re.sub(r"^20\d{2}", "", seg)
        if 3 <= len(s) <= 10 and s.isalnum() and not s.isdigit():
            slug_acro = s.upper()
            if not title_acro or title_acro.upper() in slug_acro:
                return slug_acro
            break
    if title_acro:
        return title_acro
    host = urlparse(url).netloc.split(".")
    base = host[1] if host[0] in ("www", "sites") and len(host) > 1 else host[0]
    return "{}-{}".format(base.upper()[:8], year or "")


@register
class UniversityScraper(BaseScraper):
    name = "university"
    description = ("Kham pha hoi nghi do truong dai hoc to chuc "
                   "(DuckDuckGo + domain .edu/.ac, thuong free)")

    def scrape(self, topic: str = "", pages: int = 2,
               queries: list = None, **kwargs) -> List[Conference]:
        """pages ~ so ket qua moi truy van / 5 (toi da 10/query)."""
        from datetime import date as _d
        from ..url_import import probe_url

        year = _d.today().year
        qs = queries or DEFAULT_QUERIES
        if topic and topic.strip().lower() != "computer science":
            # Them chu de nguoi dung vao cac query tieng Anh de thu hep ket qua
            qs = [q + " " + topic if q.lstrip().startswith('"') else q for q in qs]
        max_results = min(10, max(5, pages * 5))

        seen, results = set(), []
        for q in qs:
            query = q.replace("{year}", str(year))
            try:
                hits = _ddg_search(query, max_results=max_results)
            except requests.RequestException as e:
                print("  [university] loi tim kiem '{}': {}".format(query, e))
                continue
            for url, title in hits:
                if url in seen or not _CONF_WORDS.search(title + " " + url):
                    continue
                country = _university_country(url)
                if not country:
                    continue  # khong phai domain dai hoc
                seen.add(url)
                conf = self._build(url, title, country, probe_url)
                if conf:
                    results.append(conf)
            time.sleep(SLEEP_BETWEEN_QUERIES)
        return results

    def _build(self, url, title, country, probe_url):
        info = probe_url(url)
        name = info.get("name") or title
        year = info.get("year") or extract_year(title) or extract_year(url)
        acronym = _derive_acronym(title, url, year)
        host = urlparse(url).netloc
        return Conference(
            source=self.name,
            acronym=acronym,
            name=name.strip()[:200],
            year=year,
            link=url,
            paper_deadline=iso(info.get("deadline", "")),
            fee_text=info.get("fee", ""),
            country=country,
            region=country_to_region(country),
            topics="university-hosted",
            target="Researcher / PhD student / Student (university event)",
            process="To chuc boi truong dai hoc ({})".format(host),
        )
