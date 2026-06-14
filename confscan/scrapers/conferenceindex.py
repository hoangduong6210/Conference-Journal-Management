"""Scraper conferenceindex.org - hoi nghi da nganh, quet theo chu de/quoc gia.

Luu y: nguon nay chua nhieu chuoi hoi nghi to chuc hang loat (cung acronym,
nhieu thanh pho cung ngay) - bo loc predatory rat quan trong voi nguon nay.
"""
import re
import time
from typing import List

import requests
from bs4 import BeautifulSoup

from ..models import Conference
from ..regions import country_to_region
from ..utils import extract_year, iso
from .base import BaseScraper, register

BASE = "https://conferenceindex.org"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
}
TIMEOUT = 30
SLEEP_BETWEEN_PAGES = 1.5

_ACRO = re.compile(r"\(([A-Z][A-Za-z0-9&-]{1,14})\)\s*$")
_MONTH_HEADER = re.compile(r"([A-Z][a-z]+),\s*(20\d{2})")
_DAY = re.compile(r"^([A-Z][a-z]{2})\s+(\d{1,2})\b")


def _slug(topic: str) -> str:
    return topic.strip().lower().replace(" ", "-")


@register
class ConferenceIndexScraper(BaseScraper):
    name = "conferenceindex"
    description = "conferenceindex.org - da nganh, theo chu de (canh giac predatory)"

    def scrape(self, topic: str = "computer science", pages: int = 2,
               country: str = "", **kwargs) -> List[Conference]:
        results = []
        path = "/conferences/" + _slug(topic)
        if country:
            path += "/" + _slug(country)
        for page in range(1, pages + 1):
            url = "{}{}?page={}".format(BASE, path, page)
            try:
                resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
                resp.raise_for_status()
            except requests.RequestException as e:
                print("  [conferenceindex] loi trang {}: {}".format(page, e))
                break
            page_confs = self._parse_page(resp.text, topic)
            if not page_confs:
                break
            results.extend(page_confs)
            if page < pages:
                time.sleep(SLEEP_BETWEEN_PAGES)
        return results

    def _parse_page(self, html: str, topic: str) -> List[Conference]:
        soup = BeautifulSoup(html, "html.parser")
        confs = []
        for card in soup.select("#eventList .card"):
            header = card.find(class_="card-header")
            header_text = header.get_text(strip=True) if header else ""
            m = _MONTH_HEADER.search(header_text)
            month_name, year_str = (m.group(1), m.group(2)) if m else ("", "")
            for li in card.find_all("li"):
                conf = self._parse_item(li, topic, month_name, year_str)
                if conf:
                    confs.append(conf)
        return confs

    def _parse_item(self, li, topic: str, month_name: str, year_str: str):
        link = li.find("a", href=re.compile(r"/event/"))
        if link is None:
            return None
        title = (link.get("title") or link.get_text(strip=True)).strip()
        if not title:
            return None

        m = _ACRO.search(title)
        acronym = m.group(1) if m else title[:20]
        name = _ACRO.sub("", title).strip()

        # Text trong <li>: "Jun 15\n<a>...</a> - City, Country"
        full_text = li.get_text(" ", strip=True)
        date_iso = ""
        dm = _DAY.match(full_text)
        if dm and month_name and year_str:
            date_iso = iso("{} {}, {}".format(month_name[:3], dm.group(2), year_str))

        # Dia diem: phan sau dau '-' cuoi cung
        tail = full_text.rsplit(" - ", 1)
        place = tail[1].strip() if len(tail) == 2 else ""
        parts = [p.strip() for p in place.split(",")]
        city = parts[0] if len(parts) > 1 else ""
        country = parts[-1] if parts and parts[-1] else ""

        year = int(year_str) if year_str else extract_year(title)
        return Conference(
            source=self.name,
            acronym=acronym,
            name=name,
            year=year,
            topics=topic,
            link=link["href"],
            event_start=date_iso,
            date_text=date_iso or "{} {}".format(month_name, year_str),
            city=city,
            country=country,
            region=country_to_region(country),
            target="Researcher / PhD student / Industry",
        )
