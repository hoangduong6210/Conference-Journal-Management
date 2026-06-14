# -*- coding: utf-8 -*-
"""Journal - thuc the RIENG, khac conference (PM contract cho Sprint 2).

Khac biet voi conference: khong co deadline CFP; thay bang quartile SJR
(Q1-Q4), APC (phi dang bai), open access, ISSN, h-index. Bang `journals`
rieng trong cung file SQLite, module nay tu quan ly schema cua minh
(khong dung den db.py cua @data-qa).

Nguon du kien: Scimago SJR (CSV cong khai, co quartile + category, ke ca
Hospitality & Tourism) + DOAJ API (APC, open access) - @scanner-dev lo ingest.
"""
import re
from dataclasses import asdict, dataclass, fields
from typing import List, Optional

from .db import Database

_JCOLUMNS = [
    "key", "source", "title", "issn", "publisher", "country", "region",
    "sjr", "quartile", "h_index", "categories", "apc_text", "apc_usd",
    "open_access", "link", "predatory", "rank_year",
    "works_count", "cited_by_count",
    "tracked",
]
_J_INT = {"h_index", "open_access", "tracked", "rank_year",
          "works_count", "cited_by_count"}
_J_REAL = {"sjr", "apc_usd"}

APC_BUCKETS = ["free", "lt1000", "b1000_2000", "gt2000", "unknown"]
QUARTILES = ["Q1", "Q2", "Q3", "Q4"]


@dataclass
class Journal:
    source: str
    title: str
    issn: str = ""              # ISSN chinh (8 ky tu, khong gach)
    publisher: str = ""
    country: str = ""
    region: str = ""
    sjr: float = 0.0            # diem SJR
    quartile: str = ""          # Q1 | Q2 | Q3 | Q4
    h_index: int = 0
    categories: str = ""        # "Tourism, Leisure and Hospitality Management; ..."
    apc_text: str = ""          # text phi dang bai goc
    apc_usd: Optional[float] = None
    open_access: int = 0
    link: str = ""
    predatory: str = ""
    rank_year: int = 0
    works_count: int = 0        # so cong bo (OpenAlex, Sprint 6)
    cited_by_count: int = 0     # tong trich dan (OpenAlex, Sprint 6)
    tracked: int = 0

    @property
    def key(self) -> str:
        if self.issn:
            # .upper(): check digit ISSN co the la 'x' thuong tu nguon khac
            # (phat hien boi data-qa - tranh 2 key cho cung 1 journal)
            return "issn:" + re.sub(r"[^0-9Xx]", "", self.issn).upper()
        return "title:" + re.sub(r"\W+", "-", self.title.lower()).strip("-")[:80]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Journal":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def _ensure_schema(db: Database) -> None:
    cols = []
    for c in _JCOLUMNS:
        ctype = "INTEGER" if c in _J_INT else ("REAL" if c in _J_REAL else "TEXT")
        cols.append("{} {}".format(c, ctype))
    db.conn.execute(
        "CREATE TABLE IF NOT EXISTS journals ({}, PRIMARY KEY (key))".format(
            ", ".join(cols)))
    # Migration: them cot moi cho bang journals cu (Sprint 6: works_count,
    # cited_by_count tu OpenAlex). Giong co che ALTER trong db._init_schema.
    existing = {r[1] for r in db.conn.execute("PRAGMA table_info(journals)")}
    for c in _JCOLUMNS:
        if c not in existing:
            ctype = ("INTEGER DEFAULT 0" if c in _J_INT
                     else ("REAL" if c in _J_REAL else "TEXT DEFAULT ''"))
            db.conn.execute(
                "ALTER TABLE journals ADD COLUMN {} {}".format(c, ctype))
    db.conn.commit()


def upsert_journals(db: Database, journals: List[Journal]) -> int:
    """Merge nhu conferences: field khong rong ghi de, tracked giu nguyen."""
    _ensure_schema(db)
    n = 0
    for j in journals:
        existing = db.conn.execute(
            "SELECT * FROM journals WHERE key = ?", (j.key,)).fetchone()
        new = j.to_dict()
        if existing:
            merged = dict(existing)
            for k, v in new.items():
                if k == "tracked":
                    continue
                if v not in ("", None, 0, 0.0) or merged.get(k) in ("", None):
                    merged[k] = v
            new = merged
        values = [new.get(c) for c in _JCOLUMNS]
        db.conn.execute(
            "INSERT OR REPLACE INTO journals ({}) VALUES ({})".format(
                ", ".join(_JCOLUMNS), ", ".join("?" * len(_JCOLUMNS))),
            values)
        n += 1
    db.conn.commit()
    return n


def all_journals(db: Database) -> List[Journal]:
    _ensure_schema(db)
    rows = db.conn.execute("SELECT * FROM journals").fetchall()
    return [Journal.from_dict(dict(r)) for r in rows]


def journal_count(db: Database) -> int:
    _ensure_schema(db)
    return db.conn.execute("SELECT COUNT(*) FROM journals").fetchone()[0]


def set_journal_tracked(db: Database, key: str, tracked: bool) -> None:
    _ensure_schema(db)
    db.conn.execute("UPDATE journals SET tracked = ? WHERE key = ?",
                    (1 if tracked else 0, key))
    db.conn.commit()


def apc_category(j: Journal) -> str:
    """Bucket phi dang bai (USD): free | lt1000 | b1000_2000 | gt2000 | unknown."""
    if j.open_access and (j.apc_usd == 0 or
                          re.search(r"\b(no apc|free|0 usd)\b",
                                    (j.apc_text or "").lower())):
        return "free"
    if j.apc_usd is None:
        if (j.apc_text or "").strip().lower() in ("", "n/a"):
            return "unknown"
        return "unknown"
    if j.apc_usd <= 0:
        return "free"
    if j.apc_usd < 1000:
        return "lt1000"
    if j.apc_usd <= 2000:
        return "b1000_2000"
    return "gt2000"


def filter_journals(
    journals: List[Journal],
    quartiles: Optional[List[str]] = None,
    category: str = "",
    apc_cats: Optional[List[str]] = None,
    oa_only: bool = False,
    regions: Optional[List[str]] = None,
    countries: Optional[List[str]] = None,
    search: str = "",
    tracked_only: bool = False,
    hide_predatory: bool = True,
) -> List[Journal]:
    out = []
    cat_l = category.lower().strip()
    q_l = search.lower().strip()
    regions_l = [r.lower() for r in regions] if regions else None
    countries_l = [c.lower() for c in countries] if countries else None
    for j in journals:
        if quartiles and j.quartile not in quartiles:
            continue
        if cat_l and cat_l not in (j.categories or "").lower():
            continue
        if apc_cats and apc_category(j) not in apc_cats:
            continue
        if oa_only and not j.open_access:
            continue
        if regions_l and (j.region or "").lower() not in regions_l:
            continue
        if countries_l and (j.country or "").lower() not in countries_l:
            continue
        if q_l and q_l not in " ".join(
                [j.title, j.publisher or "", j.categories or ""]).lower():
            continue
        if tracked_only and not j.tracked:
            continue
        if hide_predatory and j.predatory == "high":
            continue
        out.append(j)
    # Sap theo quartile tot -> SJR cao
    order = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3, "": 4}
    return sorted(out, key=lambda j: (order.get(j.quartile, 4), -(j.sjr or 0)))
