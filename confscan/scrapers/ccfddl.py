"""Scraper ccfddl (github.com/ccfddl/ccf-deadlines).

Du lieu YAML sach, cap nhat lien tuc cho cac hoi nghi CS top,
kem san rank CCF + CORE + TH-CPL. Tai ca repo duoi dang zip 1 lan.
"""
import io
import zipfile
from datetime import date
from typing import List

import requests
import yaml

from ..models import Conference
from ..regions import country_to_region, split_place
from ..utils import iso, parse_date
from .base import BaseScraper, register

ZIP_URL = "https://github.com/ccfddl/ccf-deadlines/archive/refs/heads/main.zip"
TIMEOUT = 60


def _pick_edition(confs: list) -> dict:
    """Chon lan to chuc phu hop nhat: nam co deadline chua qua, hoac nam moi nhat."""
    if not confs:
        return {}
    today = date.today()
    editions = sorted(confs, key=lambda c: c.get("year") or 0)
    for ed in editions:
        for tl in ed.get("timeline") or []:
            d = parse_date(str(tl.get("deadline") or ""))
            if d and d >= today:
                return ed
    return editions[-1]


def _pick_timeline(edition: dict) -> dict:
    """Trong 1 lan to chuc co the co nhieu round; lay round co deadline gan nhat chua qua."""
    today = date.today()
    timelines = edition.get("timeline") or []
    upcoming = []
    for tl in timelines:
        d = parse_date(str(tl.get("deadline") or ""))
        if d and d >= today:
            upcoming.append((d, tl))
    if upcoming:
        return min(upcoming, key=lambda x: x[0])[1]
    return timelines[-1] if timelines else {}


@register
class CcfddlScraper(BaseScraper):
    name = "ccfddl"
    description = "ccfddl/ccf-deadlines (GitHub) - hoi nghi CS top, kem rank CCF/CORE"

    def scrape(self, **kwargs) -> List[Conference]:
        resp = requests.get(ZIP_URL, timeout=TIMEOUT)
        resp.raise_for_status()
        zf = zipfile.ZipFile(io.BytesIO(resp.content))

        results = []
        for info in zf.infolist():
            path = info.filename
            if "/conference/" not in path or not path.endswith((".yml", ".yaml")):
                continue
            try:
                docs = yaml.safe_load(zf.read(path)) or []
            except yaml.YAMLError:
                continue
            if isinstance(docs, dict):
                docs = [docs]
            for doc in docs:
                conf = self._parse(doc, path)
                if conf:
                    results.append(conf)
        return results

    def _parse(self, doc: dict, path: str):
        title = (doc.get("title") or "").strip()
        if not title:
            return None
        edition = _pick_edition(doc.get("confs") or [])
        timeline = _pick_timeline(edition)
        rank = doc.get("rank") or {}

        city, country = split_place(edition.get("place") or "")
        region = country_to_region(country)

        sub = (doc.get("sub") or "").strip()
        # Sub-folder trong repo cung the hien nhanh: conference/AI/neurips.yml
        if not sub and "/conference/" in path:
            sub = path.split("/conference/")[1].split("/")[0].upper()

        return Conference(
            source=self.name,
            acronym=title,
            name=(doc.get("description") or "").strip(),
            year=edition.get("year"),
            topics=sub,
            sub=sub,
            link=(edition.get("link") or "").strip(),
            abstract_deadline=iso(str(timeline.get("abstract_deadline") or "")),
            paper_deadline=iso(str(timeline.get("deadline") or "")),
            date_text=(edition.get("date") or "").strip(),
            city=city,
            country=country,
            region=region,
            rank_core=str(rank.get("core") or "").strip(),
            rank_ccf=str(rank.get("ccf") or "").strip(),
            process=(timeline.get("comment") or "").strip(),
            target="Researcher / PhD student",
        )
