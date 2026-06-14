# -*- coding: utf-8 -*-
"""Test parser nguon journal (Sprint 2, @scanner-dev) — KHONG goi mang.

Cau truc CSV mau nhung ben duoi sao chep tu file Scimago THAT (tai va kiem
tra 2026-06-12): delimiter ';', SJR dau phay thap phan, Issn nhieu ma cach
nhau ', ', cot Publisher lap 2 lan, cot Open Access Yes/No, cot Categories
co quartile trong ngoac, cot Areas rieng (keyword "Computer Science" la
AREA chu khong nam trong Categories).

Chay: py -m pytest tests/ -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.journal_sources import (
    _decimal_comma, _first_issn, _issn_hyphen, _region_of,
    apply_doaj_bibjson, parse_scimago_csv,
)
from confscan.journals import Journal, all_journals, journal_count, upsert_journals

_HEADER = (
    "Rank;Sourceid;Title;Type;Issn;Publisher;Open Access;Open Access Diamond;"
    "SJR;SJR Best Quartile;H index;Total Docs. (2025);Total Docs. (3years);"
    "Total Refs.;Total Citations (3years);Citable Docs. (3years);"
    "Citations / Doc. (2years);Ref. / Doc.;%Female;Overton;Country;Region;"
    "Publisher;Coverage;Categories;Areas"
)

_SAMPLE = _HEADER + "\n" + "\n".join([
    # journal CS, 2 ISSN, SJR dau phay thap phan, khong OA
    '1;24823;"IEEE Transactions on Pattern Analysis";journal;'
    '"01628828, 19393539";"IEEE";No;No;6,158;Q1;395;110;350;4000;30000;340;'
    '20,5;30,1;25,0;1;United States;Northern America;"IEEE";"1979-2026";'
    '"Artificial Intelligence (Q1); Software (Q1)";"Computer Science"',
    # journal Tourism Q1, OA=Yes, country can map qua _COUNTRY_FIX khong can
    '2;14091;"Annals of Tourism Research";journal;"01607383";"Elsevier";'
    'Yes;No;3,123;Q1;200;90;280;5000;9000;270;9,8;60,2;40,0;3;'
    'United Kingdom;Western Europe;"Elsevier";"1973-2026";'
    '"Tourism, Leisure and Hospitality Management (Q1)";'
    '"Business, Management and Accounting"',
    # book series -> phai bi loai (Type != journal)
    '3;99999;"Lecture Notes in CS";book series;"03029743";"Springer";No;No;'
    '0,606;Q3;482;5000;15000;100000;90000;14000;2,1;20,0;30,0;0;Germany;'
    'Western Europe;"Springer";"1973-2026";'
    '"Computer Science (miscellaneous) (Q3)";"Computer Science"',
    # journal nganh khac (Medicine) -> bi loai khi loc categories CS/Tourism
    '4;28773;"Ca-A Cancer Journal for Clinicians";journal;'
    '"15424863, 00079235";"Wiley";No;No;104,065;Q1;236;48;127;4331;29333;76;'
    '285,55;90,23;46,34;2;United States;Northern America;"Wiley";"1950-2026";'
    '"Hematology (Q1); Oncology (Q1)";"Medicine"',
    # journal ten nuoc kieu Scimago "Viet Nam" + ISSN rong -> key theo title
    '5;55555;"Vietnam Journal of Computer Science";journal;"";"VNU";Yes;Yes;'
    '0,250;Q3;20;30;90;1000;500;85;1,2;25,0;33,0;0;Viet Nam;'
    'Asiatic Region;"VNU";"2014-2026";'
    '"Computer Science Applications (Q3)";"Computer Science"',
])


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    yield d
    d.close()


# ---------------- parse_scimago_csv ----------------

def test_parse_giu_type_journal_va_map_du_truong():
    js = parse_scimago_csv(_SAMPLE)
    titles = [j.title for j in js]
    assert "Lecture Notes in CS" not in titles  # book series bi loai
    assert len(js) == 4
    pami = js[0]
    assert pami.title == "IEEE Transactions on Pattern Analysis"
    assert pami.issn == "01628828"          # lay ISSN dau tien
    assert pami.sjr == pytest.approx(6.158)  # dau phay thap phan
    assert pami.quartile == "Q1"
    assert pami.h_index == 395
    assert pami.publisher == "IEEE"
    assert pami.country == "United States"
    assert pami.region == "North America"   # regions.py, KHONG phai cot Scimago
    assert pami.rank_year == 2025           # tu header "Total Docs. (2025)"
    assert pami.open_access == 0
    assert "Artificial Intelligence (Q1)" in pami.categories
    assert pami.source == "scimago"
    assert "tip=sid" in pami.link and "24823" in pami.link


def test_parse_loc_categories_khop_ca_categories_lan_areas():
    js = parse_scimago_csv(_SAMPLE, categories=["Computer Science", "Tourism"])
    titles = {j.title for j in js}
    # "Computer Science" la AREA cua PAMI; "Tourism" nam trong Categories
    assert "IEEE Transactions on Pattern Analysis" in titles
    assert "Annals of Tourism Research" in titles
    assert "Vietnam Journal of Computer Science" in titles
    assert "Ca-A Cancer Journal for Clinicians" not in titles  # Medicine


def test_parse_tourism_q1_va_open_access():
    js = parse_scimago_csv(_SAMPLE, categories=["Tourism"])
    assert len(js) == 1
    atr = js[0]
    assert atr.quartile == "Q1"
    assert atr.open_access == 1
    assert "Tourism, Leisure and Hospitality Management" in atr.categories
    assert atr.region == "Europe"  # United Kingdom


def test_parse_country_viet_nam_va_issn_rong():
    js = [j for j in parse_scimago_csv(_SAMPLE) if "Vietnam" in j.title]
    assert js[0].region == "Asia"   # "Viet Nam" -> _COUNTRY_FIX -> vietnam
    assert js[0].issn == ""
    assert js[0].key.startswith("title:")  # fallback key theo contract PM


def test_parse_year_param_ghi_de():
    js = parse_scimago_csv(_SAMPLE, year=2024)
    assert all(j.rank_year == 2024 for j in js)


def test_parse_upsert_vao_db(db):
    js = parse_scimago_csv(_SAMPLE, categories=["Computer Science", "Tourism"])
    assert upsert_journals(db, js) == 3
    assert journal_count(db) == 3
    # idempotent: chay lai khong nhan doi
    upsert_journals(db, parse_scimago_csv(
        _SAMPLE, categories=["Computer Science", "Tourism"]))
    assert journal_count(db) == 3


# ---------------- helpers ----------------

def test_decimal_comma():
    assert _decimal_comma("104,065") == pytest.approx(104.065)
    assert _decimal_comma("0,606") == pytest.approx(0.606)
    assert _decimal_comma("") == 0.0
    assert _decimal_comma("-") == 0.0


def test_first_issn():
    assert _first_issn("15424863, 00079235") == "15424863"
    assert _first_issn("0160738X") == "0160738X"
    assert _first_issn("") == ""
    assert _first_issn("123") == ""  # khong du 8 ky tu -> bo


def test_issn_hyphen():
    assert _issn_hyphen("19326203") == "1932-6203"
    assert _issn_hyphen("0160738x") == "0160-738X"
    assert _issn_hyphen("") == ""


def test_region_scimago_country_names():
    assert _region_of("United States") == "North America"
    assert _region_of("Russian Federation") == "Europe"
    assert _region_of("Viet Nam") == "Asia"
    assert _region_of("Taiwan") == "Asia"
    assert _region_of("Iran, Islamic Republic of") == "Asia"


# ---------------- DOAJ (parse offline, shape that tu API 2026-06-12) ----------------

def test_doaj_apc_co_gia():
    j = Journal(source="scimago", title="PLoS ONE", issn="19326203")
    bj = {"apc": {"has_apc": True,
                  "max": [{"price": 2477, "currency": "USD"}],
                  "url": "https://plos.org/publish/fees/"}}
    assert apply_doaj_bibjson(j, bj) is True
    assert j.open_access == 1
    assert j.apc_text == "2477 USD"
    assert j.apc_usd == pytest.approx(2477.0)


def test_doaj_apc_eur_quy_doi_va_nhieu_muc():
    j = Journal(source="scimago", title="X", issn="11112222")
    bj = {"apc": {"has_apc": True,
                  "max": [{"price": 1000, "currency": "EUR"},
                          {"price": 1300, "currency": "USD"}]}}
    assert apply_doaj_bibjson(j, bj) is True
    assert j.apc_text == "1000 EUR / 1300 USD"
    assert j.apc_usd == pytest.approx(1100.0)  # 1000 * 1.1 (query._CURRENCY_TO_USD)


def test_doaj_khong_apc():
    j = Journal(source="scimago", title="Y", issn="33334444")
    assert apply_doaj_bibjson(j, {"apc": {"has_apc": False}}) is True
    assert j.apc_text == "No APC"
    assert j.apc_usd == 0.0
    assert j.open_access == 1


def test_doaj_thieu_apc_van_set_oa():
    j = Journal(source="scimago", title="Z", issn="55556666")
    assert apply_doaj_bibjson(j, {}) is False
    assert j.open_access == 1
    assert j.apc_text == ""


def test_doaj_tien_te_la_khong_doan_ty_gia():
    # khong fabricate: tien te ngoai bang ty gia -> apc_usd None, giu text
    j = Journal(source="scimago", title="W", issn="77778888")
    bj = {"apc": {"has_apc": True, "max": [{"price": 900, "currency": "CHF"}]}}
    assert apply_doaj_bibjson(j, bj) is True
    assert j.apc_text == "900 CHF"
    assert j.apc_usd is None
