"""Scraper WikiCFP (wikicfp.com) - Call for Papers da nganh, quet theo chu de."""
import re
import time
from typing import List
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from ..models import Conference
from ..regions import country_to_region, split_place
from ..utils import extract_year, iso
from .base import BaseScraper, register

BASE = "http://www.wikicfp.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
}
TIMEOUT = 30
SLEEP_BETWEEN_PAGES = 1.5  # lich su voi server


@register
class WikiCfpScraper(BaseScraper):
    name = "wikicfp"
    description = "WikiCFP - CFP da nganh, quet theo category/chu de"

    @staticmethod
    def fetch_detail(event_url: str) -> dict:
        """Parse trang chi tiet WikiCFP (event.showcfp): bang When/Where/
        Submission/Notification/Final Version + link website chinh thuc
        + categories. Tra ve dict field khong rong."""
        if "event.showcfp" not in (event_url or ""):
            return {}
        try:
            resp = requests.get(event_url, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException:
            return {}
        soup = BeautifulSoup(resp.text, "html.parser")
        out = {}

        # WikiCFP dung RDFa: <span property="v:startDate" content="2026-06-01..">
        # Bang ngay: moi hang <th>Nhan</th><td><span content=...>
        label_map = {
            "submission deadline": "paper_deadline",
            "abstract registration due": "abstract_deadline",
            "notification due": "notification",
            "final version due": "camera_ready",
        }
        for th in soup.find_all("th"):
            label = th.get_text(" ", strip=True).lower()
            td = th.find_next_sibling("td")
            if td is None:
                continue
            span = td.find("span", attrs={"content": True})
            raw_value = (span["content"][:10] if span
                         else td.get_text(" ", strip=True))
            value = iso(raw_value)
            if label in label_map:
                if value:  # chi nhan ngay parse duoc (tranh 'TBD'/text rac)
                    out[label_map[label]] = value
            elif label == "when" and raw_value:
                spans = td.find_all("span", attrs={"content": True})
                if len(spans) >= 2:
                    out["event_start"] = iso(spans[0]["content"][:10])
                    out["event_end"] = iso(spans[1]["content"][:10])
                out.setdefault("date_text", td.get_text(" ", strip=True))
            elif label == "where" and raw_value:
                out["place"] = td.get_text(" ", strip=True)

        # Link website chinh thuc: dong "Link: <a href=...>"
        link_a = soup.find("a", href=re.compile(r"^https?://"),
                           string=re.compile(r"^https?://"))
        if link_a:
            out["official_link"] = link_a["href"].strip()

        # Categories -> topics
        cats = [a.get_text(strip=True)
                for a in soup.find_all("a", href=re.compile(r"/cfp/call\?conference="))]
        if cats:
            out["topics"] = ", ".join(dict.fromkeys(cats[:6]))
        return {k: v for k, v in out.items() if v}

    def search(self, query: str) -> List[Conference]:
        """Tim dich danh theo ten/acronym tren WikiCFP (tool.search)."""
        url = "{}/cfp/servlet/tool.search?q={}&year=t".format(BASE, quote(query))
        try:
            resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            resp.raise_for_status()
        except requests.RequestException as e:
            print("  [wikicfp] loi tim '{}': {}".format(query, e))
            return []
        return self._parse_page(resp.text, query)

    def scrape(self, topic: str = "computer science", pages: int = 3, **kwargs) -> List[Conference]:
        results = []
        for page in range(1, pages + 1):
            url = "{}/cfp/call?conference={}&page={}".format(BASE, quote(topic), page)
            try:
                resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
                resp.raise_for_status()
            except requests.RequestException as e:
                print("  [wikicfp] loi trang {}: {}".format(page, e))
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
        # Moi event chiem 2 hang <tr bgcolor=...>: hang 1 = acronym + ten,
        # hang 2 = thoi gian | dia diem | deadline
        rows = [tr for tr in soup.find_all("tr") if tr.get("bgcolor")]
        i = 0
        while i + 1 < len(rows):
            r1, r2 = rows[i], rows[i + 1]
            link_tag = r1.find("a", href=re.compile(r"event\.showcfp"))
            if link_tag is None:
                i += 1
                continue
            i += 2
            acro_text = link_tag.get_text(strip=True)        # vd: "ICML 2026"
            year = extract_year(acro_text)
            acronym = re.sub(r"\s*\b20\d{2}\b\s*", "", acro_text).strip() or acro_text

            tds1 = r1.find_all("td")
            name = tds1[-1].get_text(strip=True) if len(tds1) >= 2 else ""

            tds2 = [td.get_text(strip=True) for td in r2.find_all("td")]
            when = tds2[0] if len(tds2) > 0 else ""
            where = tds2[1] if len(tds2) > 1 else ""
            deadline = tds2[2] if len(tds2) > 2 else ""

            city, country = split_place(where)
            # Deadline co the kem "(abstract)" hoac nhieu ngay - lay ngay dau
            m = re.search(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", deadline)
            deadline_clean = m.group(0) if m else deadline

            confs.append(Conference(
                source=self.name,
                acronym=acronym,
                name=name,
                year=year,
                topics=topic,
                link=BASE + link_tag["href"],
                paper_deadline=iso(deadline_clean),
                date_text=when,
                city=city,
                country=country,
                region=country_to_region(country),
                target="Researcher / PhD student / Industry",
            ))
        return confs
