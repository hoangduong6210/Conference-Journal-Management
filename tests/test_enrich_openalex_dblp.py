# -*- coding: utf-8 -*-
"""Test parser OpenAlex (journal) + DBLP (conference) - KHONG goi mang.

Mau JSON nhung ben duoi rut gon tu cau truc THAT cua API:
- OpenAlex Sources: https://api.openalex.org/sources/issn:<issn>
- DBLP venue:  https://dblp.org/search/venue/api?q=...&format=json
- DBLP publ:   https://dblp.org/search/publ/api?q=stream:streams/conf/..&format=json

Chay: py -m pytest tests/ -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.dblp import (
    _venue_key_from_url, _years_in_hits, estimate_editions,
    pick_venue_key, summarize_from_pages,
)
from confscan.journal_sources import apply_openalex_source
from confscan.journals import Journal


# ----------------------------------------------------------- OpenAlex ----

def _journal(**kw):
    base = dict(source="scimago", title="T", issn="01628828")
    base.update(kw)
    return Journal(**base)


def test_openalex_fills_works_citations_hindex():
    data = {
        "works_count": 12345,
        "cited_by_count": 678910,
        "summary_stats": {"h_index": 250, "2yr_mean_citedness": 5.5},
        "apc_list": None,
        "apc_paid": None,
    }
    j = _journal(h_index=0)
    assert apply_openalex_source(j, data) is True
    assert j.works_count == 12345
    assert j.cited_by_count == 678910
    assert j.h_index == 250


def test_openalex_does_not_overwrite_existing_hindex():
    data = {"works_count": 100, "cited_by_count": 5,
            "summary_stats": {"h_index": 99}}
    j = _journal(h_index=42)
    apply_openalex_source(j, data)
    assert j.h_index == 42  # giu nguyen, khong de OpenAlex ghi de


def test_openalex_apc_value_usd():
    data = {"works_count": 50, "cited_by_count": 10,
            "apc_list": {"value": 2500, "currency": "USD", "value_usd": 2500}}
    j = _journal()
    apply_openalex_source(j, data)
    assert j.apc_usd == 2500.0
    assert "2500" in j.apc_text


def test_openalex_apc_non_usd_converts_via_rate():
    # currency EUR -> dung value_usd neu co, neu khong thi quy doi.
    data = {"works_count": 50, "cited_by_count": 10,
            "apc_list": {"value": 2000, "currency": "EUR", "value_usd": 2180}}
    j = _journal()
    apply_openalex_source(j, data)
    assert j.apc_usd == 2180.0  # uu tien value_usd cua OpenAlex


def test_openalex_apc_for_non_open_access_journal():
    # Diem hon DOAJ: APC ngay ca khi journal KHONG open access.
    data = {"works_count": 800, "cited_by_count": 9000,
            "apc_paid": {"value": 3000, "currency": "USD", "value_usd": 3000}}
    j = _journal(open_access=0)
    assert apply_openalex_source(j, data) is True
    assert j.apc_usd == 3000.0


def test_openalex_apc_prices_real_shape():
    # Cau truc THAT 2026: top-level apc_usd + apc_prices list.
    data = {"works_count": 999, "cited_by_count": 100,
            "apc_usd": 1805, "apc_prices": [{"price": 1805, "currency": "USD"}]}
    j = _journal(open_access=1)
    assert apply_openalex_source(j, data) is True
    assert j.apc_usd == 1805.0
    assert "1805" in j.apc_text and "USD" in j.apc_text


def test_openalex_apc_usd_only():
    data = {"works_count": 10, "cited_by_count": 1, "apc_usd": 500}
    j = _journal()
    apply_openalex_source(j, data)
    assert j.apc_usd == 500.0
    assert "500 USD" == j.apc_text


def test_openalex_no_apc_leaves_unset():
    data = {"works_count": 10, "cited_by_count": 1,
            "apc_usd": None, "apc_prices": None}
    j = _journal()
    apply_openalex_source(j, data)
    assert j.apc_usd is None
    assert (j.apc_text or "") == ""


def test_openalex_empty_returns_false():
    j = _journal()
    assert apply_openalex_source(j, {}) is False
    assert apply_openalex_source(j, None) is False


# --------------------------------------------------------------- DBLP ----

_VENUE_JSON = {
    "result": {"hits": {"@total": "2", "hit": [
        {"info": {"venue": "International Conference on Machine Learning",
                  "acronym": "ICML",
                  "url": "https://dblp.org/db/conf/icml/"}},
        {"info": {"venue": "Some Journal",
                  "url": "https://dblp.org/db/journals/icml/"}},
    ]}}
}

_VENUE_JSON_ONE_HIT = {
    "result": {"hits": {"@total": "1", "hit":
        {"info": {"venue": "Intl Conf on Data Engineering", "acronym": "ICDE",
                  "url": "https://dblp.org/db/conf/icde/"}}}}
}

# publ API NEWEST-FIRST, type that la "Conference and Workshop Papers".
_FIRST_PAGE = {
    "result": {"hits": {"@total": "300", "@sent": "100", "hit": [
        {"info": {"type": "Conference and Workshop Papers", "year": "2024"}},
        {"info": {"type": "Conference and Workshop Papers", "year": "2024"}},
        {"info": {"type": "Conference and Workshop Papers", "year": "2023"}},
    ]}}
}
_LAST_PAGE = {
    "result": {"hits": {"@total": "300", "hit": [
        {"info": {"type": "Conference and Workshop Papers", "year": "1995"}},
        {"info": {"type": "Conference and Workshop Papers", "year": "1994"}},
    ]}}
}


def test_venue_key_from_url():
    assert _venue_key_from_url("https://dblp.org/db/conf/icml/") == "conf/icml"
    assert _venue_key_from_url("https://dblp.org/db/journals/tods/") == \
        "journals/tods"
    assert _venue_key_from_url("https://example.com/x") == ""


def test_pick_venue_key_exact_acronym():
    assert pick_venue_key("ICML", _VENUE_JSON) == "conf/icml"


def test_pick_venue_key_single_hit_dict():
    # DBLP tra 1 hit duoi dang dict (khong phai list).
    assert pick_venue_key("ICDE", _VENUE_JSON_ONE_HIT) == "conf/icde"


def test_pick_venue_key_no_conf_returns_empty():
    only_journal = {"result": {"hits": {"hit": [
        {"info": {"url": "https://dblp.org/db/journals/tods/"}}]}}}
    assert pick_venue_key("TODS", only_journal) == ""


def test_pick_venue_key_empty():
    assert pick_venue_key("X", {}) == ""
    assert pick_venue_key("X", {"result": {"hits": {}}}) == ""


def test_years_in_hits_ignores_bad_year():
    j = {"result": {"hits": {"hit": [
        {"info": {"year": "n/a"}}, {"info": {"year": "2022"}},
        {"info": {}},
    ]}}}
    assert _years_in_hits(j) == [2022]


def test_estimate_editions():
    assert estimate_editions(2000, 2024) == 25
    assert estimate_editions(2024, 2024) == 1
    assert estimate_editions(None, 2024) == 0
    assert estimate_editions(2025, 2024) == 0  # latest < since -> 0


def test_summarize_from_pages():
    # latest = 2024 (trang dau), since = 1994 (trang cuoi), papers = total nam moi.
    since, editions, papers = summarize_from_pages(
        _FIRST_PAGE, _LAST_PAGE, latest_year_total=2611)
    assert since == 1994
    assert editions == 2024 - 1994 + 1   # 31
    assert papers == 2611


def test_summarize_from_pages_small_venue():
    # Venue nho: trang cuoi == trang dau (total<=100).
    since, editions, papers = summarize_from_pages(
        _FIRST_PAGE, _FIRST_PAGE, latest_year_total=50)
    assert since == 2023 and papers == 50
    assert editions == 2024 - 2023 + 1


def test_summarize_from_pages_capped():
    # Venue qua lon: since khong dang tin -> None; editions van la can duoi >0.
    since, editions, papers = summarize_from_pages(
        _FIRST_PAGE, _LAST_PAGE, latest_year_total=3343, capped=True)
    assert since is None
    assert editions == 2024 - 1994 + 1   # can duoi tu nam reachable
    assert papers == 3343


def test_summarize_from_pages_empty():
    assert summarize_from_pages({}, {}, 0) == (None, 0, 0)
