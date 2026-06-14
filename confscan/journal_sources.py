# -*- coding: utf-8 -*-
"""Nguon du lieu journal (@scanner-dev, Sprint 2): Scimago SJR + DOAJ.

- Scimago: CSV cong khai (out=xls nhung that ra la CSV dau ';'), ~32k dong.
  Cloudflare chan request "tran" (403 Just a moment) -> PHAI dung Session
  warm-up trang journalrank.php truoc + User-Agent trinh duyet day du.
  Cau truc cot da KIEM TRA THUC TE 2026-06-12:
    Rank;Sourceid;Title;Type;Issn;Publisher;Open Access;Open Access Diamond;
    SJR;SJR Best Quartile;H index;Total Docs. (2025);...;Country;Region;
    Publisher;Coverage;Categories;Areas
  Luu y: SJR dung dau phay thap phan ("104,065"); cot Publisher xuat hien
  2 lan (gia tri giong nhau); Issn co the nhieu ma cach nhau ", ".
- DOAJ: API public khong can key, lay APC + open access (best-effort).

Chi dung journals.py (contract cua PM) de upsert — KHONG dung db.py schema.
"""
import csv
import io
import re
import time
from typing import Callable, List, Optional

import requests

from .db import Database
from .journals import Journal, all_journals, upsert_journals
from .query import _CURRENCY_TO_USD
from .regions import country_to_region

SCIMAGO_HOME = "https://www.scimagojr.com/journalrank.php"
SCIMAGO_CSV_URL = "https://www.scimagojr.com/journalrank.php?out=xls"
SCIMAGO_LINK = "https://www.scimagojr.com/journalsearch.php?q={sid}&tip=sid"
DOAJ_URL = "https://doaj.org/api/search/journals/issn:{issn}"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": SCIMAGO_HOME,
}
TIMEOUT = 180
DOAJ_SLEEP = 0.5  # lich su: toi da 2 req/s

# Ten nuoc Scimago khac voi regions.py -> chuan hoa truoc khi map region.
# (regions.py la file cua nguoi khac — bo sung mapping o day, khong sua no.)
_COUNTRY_FIX = {
    "russian federation": "russia",
    "viet nam": "vietnam",
    "czech republic": "czech republic",
    "south korea": "south korea",
    "taiwan": "taiwan",
    "hong kong": "hong kong",
    "macao": "macau",
    "syrian arab republic": "syria",
    "iran, islamic republic of": "iran",
    "tanzania, united republic of": "tanzania",
    "moldova, republic of": "moldova",
    "brunei darussalam": "brunei",
    "lao people's democratic republic": "laos",
    "cote d'ivoire": "ivory coast",
    "united states": "united states",
    "united kingdom": "united kingdom",
}


def _norm_country(country: str) -> str:
    c = (country or "").strip()
    return _COUNTRY_FIX.get(c.lower(), c.lower())


def _region_of(country: str) -> str:
    return country_to_region(_norm_country(country))


def _decimal_comma(s: str) -> float:
    """Scimago dung dau phay thap phan: '104,065' -> 104.065."""
    s = (s or "").strip()
    if not s or s == "-":
        return 0.0
    try:
        return float(s.replace(",", "."))
    except ValueError:
        return 0.0


def _first_issn(issn_field: str) -> str:
    """Cot Issn: '15424863, 00079235' -> '15424863' (8 ky tu, khong gach)."""
    for part in (issn_field or "").split(","):
        cand = re.sub(r"[^0-9Xx]", "", part).upper()
        if len(cand) == 8:
            return cand
    return ""


def _detect_year(fieldnames) -> int:
    """Lay nam xep hang tu header 'Total Docs. (2025)'."""
    for name in fieldnames or []:
        m = re.search(r"Total Docs\. \((\d{4})\)", name or "")
        if m:
            return int(m.group(1))
    return 0


def parse_scimago_csv(text: str, categories: Optional[List[str]] = None,
                      year: Optional[int] = None) -> List[Journal]:
    """Parse CSV Scimago (dau ';') -> list Journal. PURE, test duoc offline.

    categories: list keyword (case-insensitive) khop cot Categories HOAC Areas
    (vd "Computer Science" la AREA, "Tourism" nam trong category
    "Tourism, Leisure and Hospitality Management"). None = lay tat ca.
    Chi giu Type == "journal" (bo book series/trade journal/conference series).
    """
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    rank_year = year or _detect_year(reader.fieldnames)
    cats_l = [c.lower().strip() for c in categories if c.strip()] \
        if categories else None
    out = []
    for row in reader:
        if (row.get("Type") or "").strip().lower() != "journal":
            continue
        cat_field = (row.get("Categories") or "").strip()
        area_field = (row.get("Areas") or "").strip()
        if cats_l:
            hay = (cat_field + "; " + area_field).lower()
            if not any(k in hay for k in cats_l):
                continue
        title = (row.get("Title") or "").strip()
        if not title:
            continue
        country = (row.get("Country") or "").strip()
        sid = (row.get("Sourceid") or "").strip()
        oa = (row.get("Open Access") or "").strip().lower() == "yes"
        out.append(Journal(
            source="scimago",
            title=title,
            issn=_first_issn(row.get("Issn") or ""),
            publisher=(row.get("Publisher") or "").strip(),
            country=country,
            region=_region_of(country),
            sjr=_decimal_comma(row.get("SJR") or ""),
            quartile=(row.get("SJR Best Quartile") or "").strip(),
            h_index=int(_decimal_comma(row.get("H index") or "0")),
            categories=cat_field,
            open_access=1 if oa else 0,
            link=SCIMAGO_LINK.format(sid=sid) if sid else "",
            rank_year=rank_year,
        ))
    return out


def fetch_scimago_csv(year: Optional[int] = None,
                      log: Callable[[str], None] = print) -> str:
    """Tai CSV Scimago. Can session warm-up de qua Cloudflare (da test thuc te)."""
    s = requests.Session()
    s.headers.update(HEADERS)
    try:
        s.get(SCIMAGO_HOME, timeout=60)  # warm-up lay cookie, bo qua loi
    except requests.RequestException:
        pass
    url = SCIMAGO_CSV_URL
    if year:
        url += "&year={}".format(year)
    resp = s.get(url, timeout=TIMEOUT)
    resp.raise_for_status()
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if "csv" not in ctype and "<html" in resp.text[:200].lower():
        raise RuntimeError(
            "Scimago tra ve HTML (Cloudflare chan?) thay vi CSV — thu lai sau")
    return resp.content.decode("utf-8-sig", errors="replace")


def scan_scimago(db: Database, log: Callable[[str], None] = print,
                 categories: Optional[List[str]] = None,
                 year: Optional[int] = None) -> dict:
    """Tai + parse + upsert journal Scimago vao bang journals. Tra ve stats."""
    stats = {"rows": 0, "kept": 0, "upserted": 0, "unknown_region": 0,
             "year": year or 0, "errors": []}
    log("-> Tai Scimago SJR CSV (~11MB, co the mat 1-2 phut) ...")
    try:
        text = fetch_scimago_csv(year=year, log=log)
    except Exception as e:
        msg = "Loi tai Scimago: {}".format(e)
        stats["errors"].append(msg)
        log("  ! " + msg)
        return stats
    stats["rows"] = max(0, text.count("\n") - 1)
    journals = parse_scimago_csv(text, categories=categories, year=year)
    stats["kept"] = len(journals)
    if journals and not stats["year"]:
        stats["year"] = journals[0].rank_year
    unknown = [j.country for j in journals
               if j.region == "Unknown" and j.country]
    stats["unknown_region"] = len(unknown)
    if unknown:
        sample = sorted(set(unknown))[:8]
        log("  ? {} journal chua map duoc region (vd: {})".format(
            len(unknown), ", ".join(sample)))
    log("  + {} dong CSV -> giu {} journal (Type=journal{})".format(
        stats["rows"], stats["kept"],
        ", categories={}".format(categories) if categories else ""))
    stats["upserted"] = upsert_journals(db, journals)
    log("=> Da upsert {} journal vao DB".format(stats["upserted"]))
    return stats


# ---------------------------------------------------------------- DOAJ ----

# Danh dau "da hoi DOAJ" de tuan sau khong hoi lai mai (Sprint 3, quyet dinh
# PM: DOAJ chay dan --doaj-limit 200/tuan -> neu khong danh dau, ~80% journal
# khong co trong DOAJ se chiem het limit moi tuan). Luu ngay trong apc_text
# (khong can sua journals.py cua PM); apc_category van tra "unknown".
DOAJ_MISS = "(not in DOAJ)"
DOAJ_NO_APC = "(DOAJ: khong ro APC)"
_DOAJ_SENTINELS = (DOAJ_MISS, DOAJ_NO_APC)


def _issn_hyphen(issn: str) -> str:
    issn = re.sub(r"[^0-9Xx]", "", issn or "").upper()
    if len(issn) != 8:
        return ""
    return issn[:4] + "-" + issn[4:]


def apply_doaj_bibjson(j: Journal, bibjson: dict) -> bool:
    """Ap APC/OA tu ban ghi DOAJ vao Journal. PURE, test duoc offline.

    Tra ve True neu co thong tin APC. DOAJ chi liet ke journal open access
    -> co mat trong DOAJ la open_access=1.
    """
    j.open_access = 1
    apc = bibjson.get("apc") or {}
    entries = apc.get("max") or []
    if apc.get("has_apc") and entries:
        parts, usd = [], None
        for e in entries:
            price, cur = e.get("price"), (e.get("currency") or "").strip()
            if price is None:
                continue
            parts.append("{} {}".format(price, cur).strip())
            if usd is None:
                rate = _CURRENCY_TO_USD.get(cur.lower())
                if rate:
                    usd = round(float(price) * rate, 2)
        if parts:
            j.apc_text = " / ".join(parts)
            j.apc_usd = usd  # None neu tien te chua co trong bang ty gia
            return True
        return False
    if apc.get("has_apc") is False:
        j.apc_text = "No APC"
        j.apc_usd = 0.0
        return True
    return False


# --------------------------------------------------------------- OpenAlex ----
# OpenAlex Sources API: cong khai, KHONG can key, KHONG chan IP. Vao "polite
# pool" (~10 req/s) bang param ?mailto=... -> dung email chung. Va lo hong APC
# cua DOAJ (chi 20/2350 vi DOAJ chi co journal OA): OpenAlex co APC (apc_usd +
# apc_prices) CHO CA journal khong open-access -> diem hon DOAJ.
#
# SENTINEL chong hoi lap (khong sua schema journals.py cua PM): dung cot
# works_count -- journal CHUA hoi co works_count == 0 (default). Sau khi hoi:
#  - co du lieu -> works_count = so that tu OpenAlex (>0, hoac giu >0 neu da co)
#  - hoi ma OpenAlex khong co -> dat works_count = -1 (sentinel "da thu, mien").
# Lan sau loc candidate theo works_count == 0 nen khong hoi lai.
OPENALEX_URL = "https://api.openalex.org/sources/issn:{issn}"
OPENALEX_MAILTO = "confscan@example.com"
OPENALEX_SLEEP = 0.15  # ~6-7 req/s, duoi tran polite pool 10 req/s
OPENALEX_NO_DATA = -1   # sentinel works_count khi hoi ma khong co


def apply_openalex_source(j: Journal, data: dict) -> bool:
    """Ap du lieu OpenAlex Source vao Journal. PURE, test duoc offline.

    Dien: works_count, cited_by_count (luon, neu OpenAlex tra ve); h_index
    (chi neu journal dang rong); apc_usd + apc_text (tu apc_usd/apc_prices --
    OpenAlex cho CA journal khong OA, day la diem hon DOAJ).
    Tra ve True neu OpenAlex co du lieu (de phan biet voi "khong tim thay").
    """
    if not data:
        return False
    wc = data.get("works_count")
    if isinstance(wc, int) and wc >= 0:
        # >=0 that su tu OpenAlex; neu 0 ta van danh dau "da co data" qua
        # cited_by/return True ben duoi de khong dat sentinel -1.
        j.works_count = wc if wc > 0 else j.works_count
    cbc = data.get("cited_by_count")
    if isinstance(cbc, int) and cbc >= 0:
        j.cited_by_count = cbc

    stats = data.get("summary_stats") or {}
    h = stats.get("h_index")
    if isinstance(h, (int, float)) and h and not j.h_index:
        j.h_index = int(h)

    # APC: OpenAlex co `apc_usd` (gia niem yet quy doi USD, cho CA journal
    # khong open-access -> diem hon DOAJ) va `apc_prices` (list theo tien te
    # goc, vd [{"price": 1805, "currency": "USD"}]). Cau truc cu apc_list/
    # apc_paid {"value","currency","value_usd"} van ho tro de phong.
    usd_top = data.get("apc_usd")
    prices = data.get("apc_prices") if isinstance(
        data.get("apc_prices"), list) else []
    if isinstance(usd_top, (int, float)) and usd_top:
        j.apc_usd = float(usd_top)
    if prices:
        parts = []
        for p in prices:
            if not isinstance(p, dict):
                continue
            pr, cur = p.get("price"), (p.get("currency") or "").strip()
            if pr is None:
                continue
            parts.append("{} {}".format(pr, cur).strip())
            if j.apc_usd is None:
                rate = _CURRENCY_TO_USD.get(cur.lower())
                if rate:
                    j.apc_usd = round(float(pr) * rate, 2)
        if parts:
            j.apc_text = " / ".join(parts)
    elif isinstance(usd_top, (int, float)) and usd_top and \
            not (j.apc_text or "").strip():
        j.apc_text = "{} USD".format(usd_top)
    else:
        # Cau truc cu (de phong / test): apc_list/apc_paid dang dict.
        apc = data.get("apc_list") or data.get("apc_paid")
        if isinstance(apc, dict):
            uv = apc.get("value_usd")
            val = apc.get("value")
            cur = (apc.get("currency") or "").strip()
            if isinstance(uv, (int, float)):
                j.apc_usd = float(uv)
            elif isinstance(val, (int, float)):
                rate = _CURRENCY_TO_USD.get(cur.lower())
                if rate:
                    j.apc_usd = round(float(val) * rate, 2)
            if isinstance(val, (int, float)):
                j.apc_text = "{} {}".format(val, cur).strip()
            elif isinstance(uv, (int, float)):
                j.apc_text = "{} USD".format(uv)
    return True


def enrich_openalex(db: Database, log: Callable[[str], None] = print,
                    limit: int = 400) -> dict:
    """Lam giau journal tu OpenAlex (works/citations/h-index/APC) theo ISSN.

    Va lo hong APC cua DOAJ: OpenAlex co APC ca cho journal KHONG open-access.
    Chi hoi journal CHUA hoi (works_count == 0; sentinel -1 = da thu khong co).
    Uu tien tracked > Q1 > SJR cao. Lich su: sleep ~0.15s/req (polite pool).
    Loi mang KHONG danh dau (tuan sau retry).
    """
    stats = {"checked": 0, "found": 0, "apc": 0, "h_index": 0,
             "miss": 0, "errors": 0}
    order = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3, "": 4}
    cands = [j for j in all_journals(db)
             if _issn_hyphen(j.issn) and (j.works_count or 0) == 0]
    cands.sort(key=lambda j: (-j.tracked, order.get(j.quartile, 4),
                              -(j.sjr or 0)))
    cands = cands[:max(0, limit)]
    log("-> OpenAlex enrich: hoi {} journal (limit {}) ...".format(
        len(cands), limit))
    sess = requests.Session()
    sess.headers.update({"User-Agent": HEADERS["User-Agent"]})
    updated = []
    for j in cands:
        stats["checked"] += 1
        try:
            resp = sess.get(
                OPENALEX_URL.format(issn=_issn_hyphen(j.issn)),
                params={"mailto": OPENALEX_MAILTO}, timeout=30)
            if resp.status_code == 404:
                data = None
            else:
                resp.raise_for_status()
                data = resp.json() or {}
        except Exception:
            stats["errors"] += 1
            time.sleep(OPENALEX_SLEEP)
            continue
        had_apc = bool((j.apc_text or "").strip())
        had_h = bool(j.h_index)
        if data and apply_openalex_source(j, data):
            stats["found"] += 1
            if not had_apc and (j.apc_text or "").strip():
                stats["apc"] += 1
            if not had_h and j.h_index:
                stats["h_index"] += 1
            if (j.works_count or 0) <= 0:
                # OpenAlex co source nhung works_count 0/thieu -> van danh dau
                # da-thu de khong hoi lai (dat -1 sentinel).
                j.works_count = OPENALEX_NO_DATA
            updated.append(j)
        else:
            # Khong co trong OpenAlex -> danh dau da-thu (sentinel -1).
            stats["miss"] += 1
            j.works_count = OPENALEX_NO_DATA
            updated.append(j)
        time.sleep(OPENALEX_SLEEP)
    if updated:
        upsert_journals(db, updated)
    log("=> OpenAlex: {}/{} co trong OpenAlex, {} them APC, {} them h-index, "
        "{} khong tim thay (da danh dau), {} loi".format(
            stats["found"], stats["checked"], stats["apc"],
            stats["h_index"], stats["miss"], stats["errors"]))
    return stats


def enrich_doaj(db: Database, log: Callable[[str], None] = print,
                limit: int = 200) -> dict:
    """Lam giau APC/open-access tu DOAJ cho journal co ISSN (best-effort).

    Chi hoi nhung journal CHUA co apc_text (ke ca sentinel "da thu" — xem
    DOAJ_MISS/DOAJ_NO_APC: journal hoi roi ma khong co data se duoc danh dau
    de khong hoi lai, limit moi tuan danh cho journal CHUA THU). Uu tien
    quartile tot/SJR cao. Loi mang thi KHONG danh dau (tuan sau thu lai).
    Lich su voi DOAJ: sleep ~0.5s/request.
    """
    stats = {"checked": 0, "found": 0, "apc": 0, "errors": 0, "miss": 0}
    order = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3, "": 4}
    cands = [j for j in all_journals(db)
             if _issn_hyphen(j.issn) and not (j.apc_text or "").strip()]
    cands.sort(key=lambda j: (-j.tracked, order.get(j.quartile, 4),
                              -(j.sjr or 0)))
    cands = cands[:max(0, limit)]
    log("-> DOAJ enrich: hoi {} journal (limit {}) ...".format(
        len(cands), limit))
    updated = []
    for j in cands:
        stats["checked"] += 1
        try:
            resp = requests.get(
                DOAJ_URL.format(issn=_issn_hyphen(j.issn)),
                headers=HEADERS, timeout=30)
            resp.raise_for_status()
            results = (resp.json() or {}).get("results") or []
        except Exception:
            stats["errors"] += 1
            time.sleep(DOAJ_SLEEP)
            continue
        if results:
            stats["found"] += 1
            if apply_doaj_bibjson(j, results[0].get("bibjson") or {}):
                stats["apc"] += 1
            else:
                # Co trong DOAJ nhung khong ro APC -> danh dau da-thu
                j.apc_text = DOAJ_NO_APC
            updated.append(j)
        else:
            # Khong co trong DOAJ (journal khong OA — da so) -> danh dau
            # da-thu de limit tuan sau danh cho journal chua hoi
            stats["miss"] += 1
            j.apc_text = DOAJ_MISS
            updated.append(j)
        time.sleep(DOAJ_SLEEP)
    if updated:
        upsert_journals(db, updated)
    log("=> DOAJ: {}/{} co trong DOAJ (open access), {} co thong tin APC, "
        "{} khong co trong DOAJ (da danh dau, khong hoi lai), {} loi".format(
            stats["found"], stats["checked"], stats["apc"], stats["miss"],
            stats["errors"]))
    return stats
