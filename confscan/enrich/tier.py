"""Ghep tier CORE/CCF cho cac conference chua co rank.

Chien luoc:
1. Dung rank tu du lieu ccfddl da quet (acronym -> rank) - nhanh, offline.
2. (Tuy chon) tra cuu CORE Rankings Portal theo acronym, co cache trong SQLite.

Guard acronym trung (Sprint 2, @data-qa): DB gio da da nganh nen acronym de
trung giua cac linh vuc (vd ICDT = Int'l Conf on Database Theory (CS, CORE A)
vs Int'l Conf on Dark Tourism). Truoc khi gan rank theo acronym, neu CA HAI
phia deu co ten day du thi so khop mem ten (_names_compatible); thieu ten
ben nao thi giu hanh vi cu (gan binh thuong).
"""
import difflib
import re
from typing import Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

from ..db import Database
from ..models import Conference

CORE_URL = ("http://portal.core.edu.au/conf-ranks/"
            "?search={q}&by=acronym&source=all&sort=arank&page=1")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0"}
TIMEOUT = 20

_VALID_RANK = re.compile(r"^(A\*|A|B|C)$")

# Tu "vo nghia" khi so khop ten conference (bo truoc khi doi chieu)
_NAME_STOPWORDS = {
    "international", "conference", "on", "the", "of", "and", "for", "in",
    "a", "an",
}


def _name_tokens(name: str) -> set:
    """Tap tu co nghia trong ten (lower, bo stopword + tu 1 ky tu)."""
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower())
            if w not in _NAME_STOPWORDS and len(w) > 1}


def _names_compatible(name_a: str, name_b: str) -> bool:
    """So khop mem 2 ten day du. Thieu ten bat ky ben nao -> True (hanh vi cu).

    Khop khi >=1 tu co nghia trung nhau; fallback SequenceMatcher >=0.5 tren
    ten DA BO stopword (khong dung ten goc: prefix chung "International
    Conference on ..." day ratio len ~0.6 lam ICDT tourism lot luoi).
    """
    if not (name_a or "").strip() or not (name_b or "").strip():
        return True
    ta, tb = _name_tokens(name_a), _name_tokens(name_b)
    if ta & tb:
        return True
    sa, sb = " ".join(sorted(ta)), " ".join(sorted(tb))
    return difflib.SequenceMatcher(None, sa, sb).ratio() >= 0.5


def build_rank_map(confs: List[Conference]) -> Dict[str, Tuple[str, str, str]]:
    """acronym -> (rank_core, rank_ccf, name nguon) tu nhung conf da co rank.

    Name nguon dung cho guard acronym trung trong apply_tiers; uu tien giu
    ban ghi co ten day du (neu nhieu ban cung acronym, ban co ten thang ban
    khong ten de guard co du lieu doi chieu).
    """
    rank_map = {}
    for c in confs:
        if c.rank_core or c.rank_ccf:
            acro = c.acronym.upper()
            prev = rank_map.get(acro)
            if prev and prev[2] and not (c.name or "").strip():
                continue  # da co ban kem ten, dung ghi de bang ban khong ten
            rank_map[acro] = (c.rank_core, c.rank_ccf, (c.name or "").strip())
    return rank_map


def lookup_core_portal(acronym: str, db: Database) -> Optional[str]:
    """Tra cuu rank tren CORE portal (co cache). Tra ve 'A*'/'A'/'B'/'C' hoac None."""
    cached = db.core_cache_get(acronym)
    if cached is not None:
        return cached.get("rank") or None
    rank = None
    try:
        resp = requests.get(CORE_URL.format(q=acronym), headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        for row in soup.select("table tr")[1:]:
            cells = [td.get_text(strip=True) for td in row.find_all("td")]
            # Cot: Title | Acronym | Source | Rank | ...
            if len(cells) >= 4 and cells[1].upper() == acronym.upper():
                if _VALID_RANK.match(cells[3]):
                    rank = cells[3]
                break
    except requests.RequestException:
        return None  # khong cache loi mang, lan sau thu lai
    db.core_cache_set(acronym, {"rank": rank or ""})
    return rank


def apply_tiers(confs: List[Conference], db: Database,
                use_core_portal: bool = False) -> int:
    """Dien rank cho cac conf chua co. Tra ve so conf duoc cap nhat.

    Rank map duoc build tu ca batch dang quet LAN du lieu da co trong DB,
    de quet wikicfp rieng le van ghep duoc rank tu lan quet ccfddl truoc.
    """
    rank_map = build_rank_map(db.all() + confs)
    updated = 0
    for c in confs:
        if c.rank_core or c.rank_ccf:
            continue
        hit = rank_map.get(c.acronym.upper())
        if hit:
            # Guard acronym trung: chi gan khi ten 2 phia tuong thich
            # (thieu ten bat ky ben nao -> _names_compatible tra True = hanh vi cu)
            if _names_compatible(hit[2], c.name):
                c.rank_core, c.rank_ccf = hit[0], hit[1]
                updated += 1
            continue
        if use_core_portal:
            rank = lookup_core_portal(c.acronym, db)
            if rank:
                c.rank_core = rank
                updated += 1
    return updated
