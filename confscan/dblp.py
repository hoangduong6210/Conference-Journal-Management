# -*- coding: utf-8 -*-
"""Lam giau conference tu DBLP (@scanner-dev, Sprint 6).

DBLP API cong khai, on dinh, phu rat rong nganh CS. LUU Y QUAN TRONG (kiem
tra thuc te 2026-06-14):
- Host `dblp.org` co the bi chan/timeout tu mot so IP -> dung MIRROR chinh thuc
  `dblp.uni-trier.de` (truong DBLP). URL trong ket qua van tro ve dblp.org
  nhung ta chi lay PATH (conf/icml) nen host-agnostic.
- Tim venue: /search/venue/api?q=<acronym>&format=json -> list hit co
  acronym + url (.../db/conf/icml/).
- Liet ke an pham 1 venue: /search/publ/api?q=stream:streams/conf/<key>:
  KET QUA NEWEST-FIRST, `h` toi da 100/trang (server bo qua h>100), `f`=offset.
  -> dem theo NAM bang query phu `year:YYYY:` (rat re, 1 req cho 1 nam) +
  trang dau (nam moi nhat) + trang cuoi (nam som nhat).

Uoc luong (best-effort, gan ~4 req/venue):
- dblp_since   : nam som nhat (lay tu TRANG CUOI cua stream newest-first).
- dblp_papers  : so bai cua KY GAN NHAT (total query year:<nam moi nhat>:).
- dblp_editions: uoc luong = (nam moi nhat - nam dau + 1) — dung cho conf
  thuong nien; la UOC LUONG nen co the lech neu co nam gian doan.

SENTINEL chong hoi lap (KHONG sua models.py/db.py cua PM): dung cot
dblp_editions == -1 cho conf da-hoi-ma-khong-co. Candidate loc theo
dblp_editions == 0 (default) nen khong hoi lai.

Chi lam cho conf nguon CS (ccfddl/wikicfp) co acronym ro de khop venue tot.
Lich su voi DBLP: sleep ~0.3s/request.
"""
import re
import time
from typing import Callable, List, Optional, Tuple

import requests

from .db import Database
from .models import Conference

# DBLP co 2 host tuong duong (chinh + mirror). Tu mot so IP, 1 trong 2 host
# co the timeout/reset (load balancer + throttle theo IP) -> THU LAN LUOT ca
# hai cho moi request (host nao song thi dung). URL ket qua luon tro dblp.org
# nhung ta chi lay PATH nen host-agnostic.
DBLP_HOSTS = ["https://dblp.org", "https://dblp.uni-trier.de"]
VENUE_PATH = "/search/venue/api"
PUBL_PATH = "/search/publ/api"
# DBLP gioi han ~1 req/s; burst -> HTTP 429 (co Retry-After). Lich su: 1.1s
# giua request + ton trong Retry-After khi bi 429.
DBLP_SLEEP = 1.1
DBLP_MAX_OFFSET = 9900   # DBLP gioi han f (offset) ~10000
DBLP_NO_DATA = -1        # sentinel dblp_editions khi hoi ma khong co

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"),
    "Accept": "application/json",
}

# Nguon CS dang tin de khop DBLP (acronym sach). conferenceindex hay co
# acronym mass-series/predatory de khop nham nen bo qua.
_CS_SOURCES = {"ccfddl", "wikicfp"}


def _as_list(x):
    """DBLP tra 0 hit -> vang; 1 hit -> dict; nhieu -> list."""
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def _venue_key_from_url(url: str) -> str:
    """URL venue -> 'key' stream: .../db/conf/icml/ -> conf/icml. '' neu khong."""
    m = re.search(r"/db/((?:conf|journals|series)/[^/]+)/?", url or "")
    return m.group(1) if m else ""


def pick_venue_key(acronym: str, venue_json: dict) -> str:
    """Chon venue conf khop nhat tu search/venue/api. PURE, test offline.

    Uu tien hit co acronym DBLP trung khit; neu khong, hit conf/ dau tien co
    acronym CHUA acronym conf; cuoi cung hit conf/ dau. '' neu khong khop.
    """
    acro = (acronym or "").strip().lower()
    hits = _as_list(((venue_json or {}).get("result") or {})
                    .get("hits", {}).get("hit"))
    conf_hits = []
    for h in hits:
        info = h.get("info") or {}
        key = _venue_key_from_url(info.get("url") or "")
        if not key or not key.startswith("conf/"):
            continue
        h_acro = (info.get("acronym") or "").strip().lower()
        if acro and h_acro == acro:
            return key
        conf_hits.append((h_acro, key))
    for h_acro, key in conf_hits:
        if acro and acro in h_acro:
            return key
    return conf_hits[0][1] if conf_hits else ""


def _years_in_hits(publ_json: dict) -> List[int]:
    """Lay danh sach nam (int) tu hits cua publ API. PURE, test offline."""
    hits = _as_list(((publ_json or {}).get("result") or {})
                    .get("hits", {}).get("hit"))
    out = []
    for h in hits:
        ytext = str((h.get("info") or {}).get("year") or "").strip()
        if re.match(r"^\d{4}$", ytext):
            out.append(int(ytext))
    return out


def _publ_total(publ_json: dict) -> int:
    """Tong so an pham (@total) tu publ API. PURE."""
    hits = ((publ_json or {}).get("result") or {}).get("hits") or {}
    try:
        return int(hits.get("@total") or 0)
    except (TypeError, ValueError):
        return 0


def estimate_editions(since: Optional[int], latest: Optional[int]) -> int:
    """Uoc luong so ky tu nam dau - nam cuoi (conf thuong nien). PURE."""
    if not since or not latest or latest < since:
        return 0
    return latest - since + 1


def summarize_from_pages(first_page: dict, last_page: dict,
                         latest_year_total: int, capped: bool = False
                         ) -> Tuple[Optional[int], int, int]:
    """Ghep ket qua trang dau (newest-first) + trang cuoi + total nam moi nhat
    -> (dblp_since, dblp_editions, dblp_papers). PURE, test offline.

    - latest = max nam trang dau; nam som nhat REACHABLE = min nam trang cuoi.
    - dblp_papers = latest_year_total (so bai ky gan nhat, chinh xac).
    - `capped`=True khi venue qua lon (total > offset cap) -> trang cuoi KHONG
      cham nam thanh lap that su: dblp_since = None (khong biet chac), editions
      = latest - earliest_reachable + 1 (CAN DUOI, van > 0 nen khong la sentinel).
    - capped=False: since = earliest_reachable that su; editions = latest-since+1.
    """
    first_years = _years_in_hits(first_page)
    last_years = _years_in_hits(last_page)
    if not first_years and not last_years:
        return None, 0, 0
    latest = max(first_years) if first_years else max(last_years)
    pool = last_years or first_years
    earliest_reachable = min(pool)
    editions = estimate_editions(earliest_reachable, latest)
    since = None if capped else earliest_reachable
    return since, editions, latest_year_total


# ----------------------------------------------------------- network ----

def _get(sess: requests.Session, path: str, params: dict) -> dict:
    """GET path tren cac host DBLP, thu lan luot cho den khi 1 host tra ve.

    - Mot so IP bi 1 host reset/timeout -> fallback host con lai.
    - HTTP 429 (Too Many Requests): doi Retry-After (toi da 1 lan) roi thu lai.
    Raise loi cua lan CUOI neu tat ca that bai (de enrich_dblp dem 'errors').
    """
    last_err = None
    for i, host in enumerate(DBLP_HOSTS):
        url = host + path
        for attempt in range(2):  # 1 lan dau + 1 retry sau 429
            try:
                resp = sess.get(url, params=params, headers=HEADERS, timeout=30)
                if resp.status_code == 429 and attempt == 0:
                    wait = resp.headers.get("Retry-After")
                    try:
                        wait = float(wait)
                    except (TypeError, ValueError):
                        wait = 5.0
                    time.sleep(min(max(wait, 1.0), 15.0))
                    continue
                resp.raise_for_status()
                return resp.json() or {}
            except Exception as e:
                last_err = e
                break  # loi khac 429 -> chuyen host
        if i + 1 < len(DBLP_HOSTS):
            time.sleep(0.5)  # nhuong truoc khi thu host khac
    raise last_err


def _fetch_venue_key(sess: requests.Session, acronym: str) -> str:
    return pick_venue_key(acronym, _get(
        sess, VENUE_PATH, {"q": acronym, "format": "json", "h": 20}))


def _fetch_venue_stats(sess: requests.Session, venue_key: str
                       ) -> Tuple[Optional[int], int, int]:
    """Tra ve (since, editions, papers) cho 1 venue (gan ~4 req). Sleep giua."""
    q = "stream:streams/{}:".format(venue_key)
    # 1) total + trang dau (newest-first) -> nam moi nhat.
    first = _get(sess, PUBL_PATH,
                 {"q": q, "format": "json", "h": 100, "f": 0})
    total = _publ_total(first)
    if total <= 0:
        return None, 0, 0
    time.sleep(DBLP_SLEEP)
    # 2) trang cuoi -> nam som nhat.
    if total > 100:
        off = min(total - 100, DBLP_MAX_OFFSET)
        last = _get(sess, PUBL_PATH,
                    {"q": q, "format": "json", "h": 100, "f": off})
        time.sleep(DBLP_SLEEP)
    else:
        last = first
    first_years = _years_in_hits(first)
    latest = max(first_years) if first_years else None
    # 3) so bai ky gan nhat: total cua query year:<latest>:
    latest_total = 0
    if latest:
        yq = _get(sess, PUBL_PATH,
                  {"q": "{} year:{}:".format(q, latest), "format": "json",
                   "h": 1})
        latest_total = _publ_total(yq)
        time.sleep(DBLP_SLEEP)
    # capped: venue qua lon -> trang cuoi khong cham nam thanh lap that.
    capped = total > DBLP_MAX_OFFSET + 100
    return summarize_from_pages(first, last, latest_total, capped=capped)


def _candidates(db: Database) -> List[Conference]:
    out = []
    for c in db.all():
        if c.source not in _CS_SOURCES:
            continue
        if not (c.acronym or "").strip():
            continue
        if (c.dblp_editions or 0) != 0:   # 0 = chua hoi; -1/>0 = da hoi
            continue
        out.append(c)
    # Uu tien ccfddl (acronym CS sach, ty le khop DBLP cao) truoc wikicfp
    # (nhieu acronym da nganh/tourism khong co trong DBLP) -> limit/tuan cho
    # yield som tot hon. Trong nhom: theo acronym de on dinh.
    out.sort(key=lambda c: (0 if c.source == "ccfddl" else 1,
                            (c.acronym or "").upper()))
    return out


def enrich_dblp(db: Database, log: Callable[[str], None] = print,
                limit: int = 200) -> dict:
    """Lam giau dblp_since/editions/papers cho conf CS (ccfddl/wikicfp).

    Chi hoi conf CHUA hoi (dblp_editions == 0). Sentinel -1 = da thu khong co.
    Gop theo acronym (1 venue dung cho moi nam cua acronym) de do request.
    Lich su: sleep ~0.3s giua request DBLP.
    """
    stats = {"checked": 0, "matched": 0, "filled": 0, "miss": 0, "errors": 0}
    cands = _candidates(db)
    by_acro = {}
    for c in cands:
        by_acro.setdefault((c.acronym or "").strip().upper(), []).append(c)
    acros = list(by_acro.keys())[:max(0, limit)]
    total = sum(len(by_acro[a]) for a in acros)
    log("-> DBLP enrich (hosts {}): hoi {} acronym ({} conf, limit {}) ..."
        .format("/".join(DBLP_HOSTS), len(acros), total, limit))
    sess = requests.Session()
    updated = []
    for acro in acros:
        members = by_acro[acro]
        stats["checked"] += len(members)
        try:
            venue_key = _fetch_venue_key(sess, acro)
            time.sleep(DBLP_SLEEP)
        except Exception:
            stats["errors"] += len(members)
            time.sleep(DBLP_SLEEP)
            continue
        if not venue_key:
            stats["miss"] += len(members)
            for c in members:
                c.dblp_editions = DBLP_NO_DATA
                updated.append(c)
            continue
        try:
            since, editions, papers = _fetch_venue_stats(sess, venue_key)
        except Exception:
            stats["errors"] += len(members)
            continue
        if editions <= 0:
            stats["miss"] += len(members)
            for c in members:
                c.dblp_editions = DBLP_NO_DATA
                updated.append(c)
            continue
        stats["matched"] += len(members)
        for c in members:
            c.dblp_since = since
            c.dblp_editions = editions
            c.dblp_papers = papers
            stats["filled"] += 1
            updated.append(c)
    for c in updated:
        db.update_fields(c.key, dblp_since=c.dblp_since,
                         dblp_editions=c.dblp_editions,
                         dblp_papers=c.dblp_papers)
    log("=> DBLP: khop {}/{} conf, dien {} conf, {} khong tim thay venue "
        "(da danh dau), {} loi".format(
            stats["matched"], stats["checked"], stats["filled"],
            stats["miss"], stats["errors"]))
    return stats
