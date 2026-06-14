# -*- coding: utf-8 -*-
"""Test contract confscan/journals.py (PM viet, Sprint 2 — data-qa KHONG sua
file nguon, chi kiem chung hanh vi):

(a) Journal.key: uu tien ISSN (bo moi ky tu ngoai 0-9/X), fallback title slug
(b) upsert_journals merge: field khong rong ghi de, rong/0 giu cu,
    tracked do user quan ly — scan khong ghi de
(c) filter_journals: tung nhanh loc + thu tu sort (quartile tot truoc,
    trong cung quartile SJR giam dan)
(d) apc_category: cac bucket free | lt1000 | b1000_2000 | gt2000 | unknown

Chay: py -m pytest tests/test_journals.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.journals import (Journal, all_journals, apc_category,
                               filter_journals, journal_count,
                               set_journal_tracked, upsert_journals)


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "journals.db"))
    yield d
    d.close()


def _j(title, **kw):
    return Journal(source="scimago", title=title, **kw)


# ---------- (a) Journal.key ----------

def test_key_prefers_issn_strips_separators():
    j = _j("Annals of Tourism Research", issn="0160-7383")
    assert j.key == "issn:01607383"
    # ISSN co check digit X (hoa) — giu nguyen
    assert _j("X Journal", issn="2049-732X").key == "issn:2049732X"


def test_key_falls_back_to_title_slug():
    j = _j("Journal of Hospitality & Tourism Research")
    assert j.key == "title:journal-of-hospitality-tourism-research"
    # slug cat o 80 ky tu, khong de dash thua dau/duoi
    long = _j("A" * 200)
    assert long.key.startswith("title:a")
    assert len(long.key) <= len("title:") + 80


def test_key_same_issn_different_title_is_same_record():
    a = _j("Tourism Management", issn="0261-5177")
    b = _j("Tourism Management (Pergamon)", issn="02615177")
    assert a.key == b.key


# ---------- (b) upsert merge ----------

def test_upsert_insert_and_count(db):
    n = upsert_journals(db, [_j("Tourism Management", issn="0261-5177"),
                             _j("Annals of Tourism Research", issn="0160-7383")])
    assert n == 2
    assert journal_count(db) == 2
    titles = {j.title for j in all_journals(db)}
    assert titles == {"Tourism Management", "Annals of Tourism Research"}


def test_upsert_merge_nonempty_wins_empty_keeps(db):
    upsert_journals(db, [_j("Tourism Management", issn="0261-5177",
                            publisher="Elsevier", quartile="Q1", sjr=2.5,
                            h_index=210, apc_text="3200 USD", apc_usd=3200.0)])
    # lan ingest sau (vd DOAJ) thieu publisher/quartile nhung co OA + link
    upsert_journals(db, [_j("Tourism Management", issn="0261-5177",
                            publisher="", quartile="", sjr=0.0,
                            open_access=1, link="https://doaj.org/tm")])
    assert journal_count(db) == 1
    got = all_journals(db)[0]
    assert got.publisher == "Elsevier"      # rong -> giu cu
    assert got.quartile == "Q1"             # rong -> giu cu
    assert got.sjr == 2.5                   # 0.0 coi nhu rong -> giu cu
    assert got.h_index == 210
    assert got.open_access == 1             # khong rong -> ghi de
    assert got.link == "https://doaj.org/tm"
    assert got.apc_usd == 3200.0


def test_upsert_does_not_overwrite_tracked(db):
    j = _j("Tourism Management", issn="0261-5177")
    upsert_journals(db, [j])
    set_journal_tracked(db, j.key, True)
    # scan lai: object moi luon tracked=0 — khong duoc ghi de
    upsert_journals(db, [_j("Tourism Management", issn="0261-5177",
                            quartile="Q1")])
    got = all_journals(db)[0]
    assert got.tracked == 1, "upsert ghi de tracked!"
    assert got.quartile == "Q1"
    set_journal_tracked(db, j.key, False)
    assert all_journals(db)[0].tracked == 0


# ---------- (d) apc_category ----------

def test_apc_free_buckets():
    assert apc_category(_j("J", open_access=1, apc_usd=0.0)) == "free"
    # OA + text "No APC" du apc_usd chua parse duoc
    assert apc_category(_j("J", open_access=1, apc_usd=None,
                           apc_text="No APC")) == "free"
    # apc_usd <= 0 -> free ke ca khong OA
    assert apc_category(_j("J", apc_usd=0.0)) == "free"


def test_apc_unknown_buckets():
    assert apc_category(_j("J", apc_usd=None, apc_text="")) == "unknown"
    assert apc_category(_j("J", apc_usd=None, apc_text="N/A")) == "unknown"
    # co text nhung chua quy doi duoc USD -> van unknown (khong doan)
    assert apc_category(_j("J", apc_usd=None, apc_text="1500 EUR")) == "unknown"


def test_apc_paid_bucket_boundaries():
    assert apc_category(_j("J", apc_usd=999.0)) == "lt1000"
    assert apc_category(_j("J", apc_usd=1000.0)) == "b1000_2000"
    assert apc_category(_j("J", apc_usd=2000.0)) == "b1000_2000"
    assert apc_category(_j("J", apc_usd=2001.0)) == "gt2000"


# ---------- (c) filter_journals ----------

@pytest.fixture
def sample():
    return [
        _j("Tourism Management", issn="0261-5177", quartile="Q1", sjr=2.5,
           publisher="Elsevier", country="United Kingdom",
           categories="Tourism, Leisure and Hospitality Management",
           apc_usd=3200.0),
        _j("Annals of Tourism Research", issn="0160-7383", quartile="Q1",
           sjr=3.1, publisher="Elsevier", country="United Kingdom",
           categories="Tourism, Leisure and Hospitality Management",
           apc_usd=None),
        _j("Heliyon", issn="2405-8440", quartile="Q2", sjr=0.6,
           publisher="Cell Press", country="Netherlands",
           categories="Multidisciplinary", open_access=1, apc_usd=1850.0,
           tracked=1),
        _j("Predatory Tourism Letters", quartile="", sjr=0.0,
           publisher="Shady House", country="Unknown",
           categories="Tourism", predatory="high", open_access=1,
           apc_usd=500.0),
        _j("Journal of Travel Research", issn="0047-2875", quartile="Q1",
           sjr=2.9, publisher="SAGE", country="United States",
           categories="Tourism, Leisure and Hospitality Management",
           predatory="caution", apc_usd=900.0),
    ]


def test_filter_default_hides_predatory_high_keeps_caution(sample):
    out = filter_journals(sample)
    titles = [j.title for j in out]
    assert "Predatory Tourism Letters" not in titles
    assert "Journal of Travel Research" in titles      # caution van hien
    assert len(out) == 4
    shown = filter_journals(sample, hide_predatory=False)
    assert len(shown) == 5


def test_filter_sort_quartile_then_sjr_desc(sample):
    out = filter_journals(sample, hide_predatory=False)
    titles = [j.title for j in out]
    # Q1 truoc (SJR giam dan: 3.1 > 2.9 > 2.5), roi Q2, quartile rong cuoi
    assert titles == ["Annals of Tourism Research",
                      "Journal of Travel Research",
                      "Tourism Management",
                      "Heliyon",
                      "Predatory Tourism Letters"]


def test_filter_quartiles(sample):
    out = filter_journals(sample, quartiles=["Q2"])
    assert [j.title for j in out] == ["Heliyon"]
    assert filter_journals(sample, quartiles=["Q3", "Q4"]) == []


def test_filter_category_substring_case_insensitive(sample):
    out = filter_journals(sample, category="hospitality management")
    assert len(out) == 3
    assert all("Hospitality" in j.categories for j in out)
    assert filter_journals(sample, category="MULTIDISCIPLINARY")[0].title == \
        "Heliyon"


def test_filter_apc_buckets(sample):
    out = filter_journals(sample, apc_cats=["lt1000"])
    assert [j.title for j in out] == ["Journal of Travel Research"]
    out = filter_journals(sample, apc_cats=["unknown", "b1000_2000"])
    assert {j.title for j in out} == {"Annals of Tourism Research", "Heliyon"}


def test_filter_oa_and_countries(sample):
    assert [j.title for j in filter_journals(sample, oa_only=True)] == \
        ["Heliyon"]
    out = filter_journals(sample, countries=["united kingdom"])
    assert {j.title for j in out} == {"Tourism Management",
                                      "Annals of Tourism Research"}


def test_filter_search_title_publisher_categories(sample):
    assert len(filter_journals(sample, search="tourism")) == 3   # title/cat
    assert [j.title for j in filter_journals(sample, search="SAGE")] == \
        ["Journal of Travel Research"]                            # publisher
    assert [j.title for j in filter_journals(sample, search="multidis")] == \
        ["Heliyon"]                                               # categories
    assert filter_journals(sample, search="zzz_khong_co") == []


def test_filter_tracked_only(sample):
    assert [j.title for j in filter_journals(sample, tracked_only=True)] == \
        ["Heliyon"]


def test_filter_combined(sample):
    out = filter_journals(sample, quartiles=["Q1"], category="tourism",
                          apc_cats=["gt2000"], search="elsevier")
    assert [j.title for j in out] == ["Tourism Management"]


# ---------- (c+) filter_journals regions (Sprint 4 — facet CHUNG conf/journal,
# tham so PM them; data-qa chi test, KHONG sua journals.py) ----------

@pytest.fixture
def region_sample():
    """Journal co region (du lieu that: Europe/North America/Asia...) de test
    facet khu vuc DUNG CHUNG voi conference sau khi hop nhat Sprint 4."""
    return [
        _j("Euro Tourism Review", issn="1000-0001", quartile="Q1", sjr=2.0,
           region="Europe", country="United Kingdom",
           categories="Tourism", apc_usd=1200.0),
        _j("Asia Pacific Hospitality", issn="1000-0002", quartile="Q2",
           sjr=1.1, region="Asia", country="Japan",
           categories="Hospitality", open_access=1, apc_usd=800.0),
        _j("Journal of Asian Travel", issn="1000-0003", quartile="Q1",
           sjr=1.8, region="Asia", country="Singapore",
           categories="Tourism", apc_usd=0.0, open_access=1),
        _j("American Leisure Studies", issn="1000-0004", quartile="Q3",
           sjr=0.7, region="North America", country="United States",
           categories="Leisure", apc_usd=2500.0),
        _j("Region-less Letters", issn="1000-0005", quartile="Q4", sjr=0.3,
           region="", country="", categories="Misc"),
    ]


def test_filter_regions_single(region_sample):
    out = filter_journals(region_sample, regions=["Asia"])
    assert {j.title for j in out} == {"Asia Pacific Hospitality",
                                      "Journal of Asian Travel"}


def test_filter_regions_multiple(region_sample):
    out = filter_journals(region_sample, regions=["Asia", "North America"])
    assert {j.title for j in out} == {"Asia Pacific Hospitality",
                                      "Journal of Asian Travel",
                                      "American Leisure Studies"}


def test_filter_regions_case_insensitive(region_sample):
    # facet UI truyen "Europe" dung hoa-thuong; loc khong phan biet hoa-thuong
    out = filter_journals(region_sample, regions=["europe"])
    assert [j.title for j in out] == ["Euro Tourism Review"]


def test_filter_regions_none_keeps_all(region_sample):
    # regions=None (mac dinh) -> KHONG loc theo khu vuc, giu nguyen so luong
    assert len(filter_journals(region_sample, regions=None)) == \
        len(region_sample)
    assert len(filter_journals(region_sample)) == len(region_sample)
    # regions=[] cung khong loc (falsy)
    assert len(filter_journals(region_sample, regions=[])) == \
        len(region_sample)


def test_filter_regions_excludes_empty_region(region_sample):
    # journal khong co region khong lot vao bat ky bo loc khu vuc nao
    out = filter_journals(region_sample, regions=["Europe", "Asia",
                                                  "North America"])
    assert "Region-less Letters" not in {j.title for j in out}


def test_filter_regions_combined_with_countries_and_quartiles(region_sample):
    # ket hop regions + countries + quartiles (cac facet AND voi nhau)
    out = filter_journals(region_sample, regions=["Asia"],
                          countries=["singapore"], quartiles=["Q1"])
    assert [j.title for j in out] == ["Journal of Asian Travel"]
    # region khop nhung quartile loai het
    assert filter_journals(region_sample, regions=["Asia"],
                           quartiles=["Q4"]) == []
    # region khop nhung country khong khop -> rong
    assert filter_journals(region_sample, regions=["Europe"],
                           countries=["japan"]) == []
