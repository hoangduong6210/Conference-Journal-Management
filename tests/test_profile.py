# -*- coding: utf-8 -*-
"""Test confscan/profile.py — ca nhan hoa (PM viet theo tu van Grok 2026-06-12).

Pham vi:
(a) load_profile: tra default khi settings trong; merge dung khi co saved
    (bo key la, giu default cho key thieu)
(b) save_profile: lam sach key la, dien default cho key thieu
(c) is_profile_filled: dem so truong khac default
(d) _field_overlap: fields rong -> (0.5, []); khop qua synonym _topic_terms
(e) _travel_fit: cac nhanh local/regional/international/anywhere + Online luon 1.0
(f) _fee_fit: free/unknown/trong budget/vuot 1.5x
(g) _tier_fit: ambition any / A* / B
(h) _lead_fit: het han -> 0.0 + cac nguong lead_days
(i) personal_match: reasons dung i18n key khi khop tot
(j) personalized_score: base easy cho undergrad/master, top cho con lai; thang 0-100

Chay: py -m pytest tests/ -q
"""
import os
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.models import Conference
from confscan.profile import (
    DEFAULT_PROFILE,
    PROFILE_KEY,
    TRAVELS,
    _fee_fit,
    _field_overlap,
    _lead_fit,
    _tier_fit,
    _travel_fit,
    is_profile_filled,
    load_profile,
    personal_match,
    personalized_score,
    save_profile,
)


def _future(days):
    """ISO date cach hom nay <days> ngay (am = qua khu/het han)."""
    return (date.today() + timedelta(days=days)).isoformat()


def _conf(**kw):
    kw.setdefault("source", "wikicfp")
    kw.setdefault("acronym", "TEST")
    kw.setdefault("year", 2026)
    return Conference(**kw)


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    yield d
    d.close()


# ---------- (a) load_profile ----------

def test_load_profile_default_when_settings_empty(db):
    p = load_profile(db)
    assert p == DEFAULT_PROFILE
    assert p is not DEFAULT_PROFILE  # phai la ban sao, khong dua thang default ra


def test_load_profile_merges_saved_and_drops_unknown(db):
    db.setting_set(PROFILE_KEY, {
        "role": "undergrad", "budget_usd": 200, "junk_key": "x", "hacker": 1,
    })
    p = load_profile(db)
    assert p["role"] == "undergrad"          # saved ghi de
    assert p["budget_usd"] == 200            # saved ghi de
    assert "junk_key" not in p               # key la bi bo
    assert "hacker" not in p
    # key khong co trong saved giu default
    assert p["travel"] == DEFAULT_PROFILE["travel"]
    assert p["ambition"] == DEFAULT_PROFILE["ambition"]
    assert p["lead_days"] == DEFAULT_PROFILE["lead_days"]


# ---------- (b) save_profile ----------

def test_save_profile_strips_unknown_fills_missing(db):
    save_profile(db, {"role": "master", "fields": ["ai"], "evil_key": "boom"})
    raw = db.setting_get(PROFILE_KEY)
    assert set(raw) == set(DEFAULT_PROFILE), "save_profile phai lam sach key la"
    assert raw["role"] == "master"
    assert raw["fields"] == ["ai"]
    # key thieu duoc dien default
    assert raw["budget_usd"] == DEFAULT_PROFILE["budget_usd"]
    assert raw["version"] == DEFAULT_PROFILE["version"]


def test_save_then_load_roundtrip(db):
    p = dict(DEFAULT_PROFILE)
    p.update({"role": "undergrad", "fields": ["tourism"], "country": "Vietnam",
              "travel": "regional", "budget_usd": 150, "ambition": "any",
              "lead_days": 30})
    save_profile(db, p)
    assert load_profile(db) == p


# ---------- (c) is_profile_filled ----------

def test_is_profile_filled_counts():
    assert is_profile_filled(dict(DEFAULT_PROFILE)) == 0
    p = dict(DEFAULT_PROFILE)
    p["role"] = "undergrad"
    p["country"] = "Vietnam"
    assert is_profile_filled(p) == 2
    # doi het 7 truong (version khong tinh)
    full = {"version": 1, "role": "prof", "fields": ["ai"], "country": "Japan",
            "travel": "local", "budget_usd": 100, "ambition": "A*",
            "lead_days": 10}
    assert is_profile_filled(full) == 7


# ---------- (d) _field_overlap ----------

def test_field_overlap_empty_fields_neutral():
    c = _conf(name="Anything Conference")
    assert _field_overlap(c, []) == (0.5, [])
    assert _field_overlap(c, None or []) == (0.5, [])


def test_field_overlap_matches_via_synonym():
    # "machine learning" phai khop conf ten "AI Conference" nho _topic_terms
    c = _conf(acronym="AICONF", name="AI Conference on Robotics")
    score, matched = _field_overlap(c, ["machine learning"])
    assert score == 1.0
    assert matched == ["machine learning"]


def test_field_overlap_partial_and_zero():
    c = _conf(acronym="ITF", name="International Tourism Forum")
    score, matched = _field_overlap(c, ["tourism", "security"])
    assert score == 0.5
    assert matched == ["tourism"]
    assert _field_overlap(c, ["security"]) == (0.0, [])


# ---------- (e) _travel_fit ----------

def test_travel_online_always_full():
    c = _conf(country="", region="Online")
    for tr in TRAVELS:
        assert _travel_fit(c, "Vietnam", tr) == 1.0
    assert _travel_fit(c, "", "local") == 1.0  # Online thang ca check country rong


def test_travel_no_user_country_neutral():
    c = _conf(country="Japan", region="Asia")
    assert _travel_fit(c, "", "local") == 0.7
    assert _travel_fit(c, "", "anywhere") == 0.7


def test_travel_local_branches():
    home = "Vietnam"
    assert _travel_fit(_conf(country="Vietnam", region="Asia"), home, "local") == 1.0
    assert _travel_fit(_conf(country="vietnam", region="Asia"), home, "local") == 1.0
    assert _travel_fit(_conf(country="Japan", region="Asia"), home, "local") == 0.3
    assert _travel_fit(_conf(country="Germany", region="Europe"), home, "local") == 0.0


def test_travel_regional_branches():
    home = "Vietnam"
    assert _travel_fit(_conf(country="Japan", region="Asia"), home, "regional") == 1.0
    assert _travel_fit(_conf(country="Germany", region="Europe"), home, "regional") == 0.2


def test_travel_international_and_anywhere():
    home = "Vietnam"
    assert _travel_fit(_conf(country="Japan", region="Asia"), home, "international") == 1.0
    assert _travel_fit(_conf(country="Germany", region="Europe"), home, "international") == 0.7
    assert _travel_fit(_conf(country="Germany", region="Europe"), home, "anywhere") == 1.0
    assert _travel_fit(_conf(country="Vietnam", region="Asia"), home, "anywhere") == 1.0


# ---------- (f) _fee_fit ----------

def test_fee_fit_free_and_unknown():
    assert _fee_fit(_conf(fee_text="Free"), 800) == 1.0
    assert _fee_fit(_conf(fee_text=""), 800) == 0.5          # chua ro -> trung tinh
    assert _fee_fit(_conf(fee_text="see website"), 800) == 0.5


def test_fee_fit_budget_branches():
    assert _fee_fit(_conf(fee_text="$500"), 800) == 1.0   # trong budget
    assert _fee_fit(_conf(fee_text="$800"), 800) == 1.0   # dung tran
    assert _fee_fit(_conf(fee_text="$1000"), 800) == 0.4  # vuot nhung <= 1.5x
    assert _fee_fit(_conf(fee_text="$1300"), 800) == 0.0  # vuot 1.5x


# ---------- (g) _tier_fit ----------

def test_tier_fit_any():
    assert _tier_fit(_conf(), "any") == 1.0                       # unranked van 1.0
    assert _tier_fit(_conf(rank_core="C"), "any") == 1.0
    assert _tier_fit(_conf(predatory="high"), "any") == 0.5
    assert _tier_fit(_conf(predatory="caution"), "any") == 0.5


def test_tier_fit_ambition_astar():
    assert _tier_fit(_conf(rank_core="A*"), "A*") == 1.0
    assert _tier_fit(_conf(rank_core="A"), "A*") == 0.6   # thieu 1 bac
    assert _tier_fit(_conf(rank_core="B"), "A*") == 0.15  # thieu >1 bac nhung co rank
    assert _tier_fit(_conf(), "A*") == 0.05               # khong rank


def test_tier_fit_ambition_b():
    assert _tier_fit(_conf(rank_core="A*"), "B") == 1.0   # cao hon mong muon
    assert _tier_fit(_conf(rank_core="A"), "B") == 1.0
    assert _tier_fit(_conf(rank_ccf="B"), "B") == 1.0     # rank_ccf cung tinh
    assert _tier_fit(_conf(rank_core="C"), "B") == 0.6
    assert _tier_fit(_conf(), "B") == 0.05


# ---------- (h) _lead_fit ----------

def test_lead_fit_branches():
    assert _lead_fit(_conf(paper_deadline=_future(-5)), 45) == 0.0   # het han
    assert _lead_fit(_conf(), 45) == 0.5                             # chua ro deadline
    assert _lead_fit(_conf(paper_deadline=_future(60)), 45) == 1.0   # du lead
    assert _lead_fit(_conf(paper_deadline=_future(45)), 45) == 1.0   # dung nguong
    assert _lead_fit(_conf(paper_deadline=_future(30)), 45) == 0.5   # >= 1/2 lead
    assert _lead_fit(_conf(paper_deadline=_future(10)), 45) == 0.1   # qua gap


# ---------- (i) personal_match ----------

def _good_profile():
    p = dict(DEFAULT_PROFILE)
    p.update({"fields": ["tourism"], "country": "Vietnam", "travel": "regional",
              "budget_usd": 800, "ambition": "B", "lead_days": 45})
    return p


def test_personal_match_reasons_when_all_fit():
    c = _conf(acronym="ICTH",
              name="International Conference on Tourism and Hospitality",
              country="Vietnam", region="Asia", rank_core="B",
              fee_text="$250", paper_deadline=_future(90))
    match, reasons = personal_match(c, _good_profile())
    keys = [r[0] for r in reasons]
    assert keys == ["r_field", "r_travel", "r_fee", "r_tier", "r_lead"]
    got = {r[0]: r[1:] for r in reasons}
    assert got["r_field"] == ("tourism",)
    assert got["r_travel"] == ("Vietnam",)
    assert got["r_fee"] == ("$250", 800)
    assert got["r_tier"] == ("B",)
    assert got["r_lead"] == (90,)
    assert abs(match - 1.0) < 1e-9  # moi thanh phan 1.0 -> match tron 1.0


def test_personal_match_neutral_profile_no_reasons():
    # Ho so mac dinh (fields rong, country rong) + conf tran: khong badge nao,
    # match trung tinh trong (0, 1)
    c = _conf()
    match, reasons = personal_match(c, dict(DEFAULT_PROFILE))
    assert reasons == []
    assert 0.0 < match < 1.0


# ---------- (j) personalized_score ----------

def _student_conf():
    return _conf(acronym="SWC", name="Student Workshop on Computing",
                 fee_text="Free", country="Vietnam", region="Asia",
                 paper_deadline=_future(60))


def _top_conf():
    return _conf(acronym="TOPV", name="Top Venue Conference", rank_core="A*",
                 fee_text="$1200", country="Germany", region="Europe",
                 paper_deadline=_future(60))


def test_personalized_score_uses_easy_base_for_students():
    p_und = dict(DEFAULT_PROFILE)
    p_und["role"] = "undergrad"
    p_mas = dict(DEFAULT_PROFILE)
    p_mas["role"] = "master"
    p_phd = dict(DEFAULT_PROFILE)  # role mac dinh = phd -> base top

    sconf = _student_conf()
    # conf free + ho tro SV: diem easy >> top -> undergrad/master cao hon phd
    assert personalized_score(sconf, p_und) > personalized_score(sconf, p_phd)
    # undergrad va master cung dung base easy (match khong phu thuoc role)
    assert personalized_score(sconf, p_und) == personalized_score(sconf, p_mas)

    tconf = _top_conf()
    # conf A* dat tien: diem top >> easy -> phd cao hon undergrad
    assert personalized_score(tconf, p_phd) > personalized_score(tconf, p_und)


def test_personalized_score_in_0_100():
    confs = [
        _conf(),                                          # tran trui
        _student_conf(),
        _top_conf(),
        _conf(acronym="BAD", name="World Congress", predatory="high",
              fee_text="$2000", paper_deadline=_future(-10)),  # base am -> clamp 0
        _conf(acronym="PERF", name="Tourism and Hospitality Research",
              rank_core="A*", fee_text="Free", country="Vietnam",
              region="Asia", paper_deadline=_future(90)),
    ]
    profiles = [dict(DEFAULT_PROFILE), _good_profile()]
    for role in ("prof", "postdoc", "phd", "master", "undergrad"):
        for base in profiles:
            p = dict(base)
            p["role"] = role
            for c in confs:
                s = personalized_score(c, p)
                assert isinstance(s, int)
                assert 0 <= s <= 100, "score {} ngoai 0-100 ({}, {})".format(
                    s, c.acronym, role)
