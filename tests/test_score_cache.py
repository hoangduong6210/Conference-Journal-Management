# -*- coding: utf-8 -*-
"""Test memoize hot-path scoring (Sprint 5, @data-qa).

Chung minh:
- recommend_score / fee_category / personalized_score memoize -> CUNG input
  ra CUNG output (khong doi ket qua, chi nhanh hon).
- Cache co HIT thuc su (lan 2 khong tinh lai _compute).
- clear_score_cache() xoa sach moi cache (recommend + fee + personal).
- Cache KHONG tra ket qua cu khi conf cung key doi field trong 1 phien
  (signature bao gom field anh huong diem).
- _topic_terms lru_cache tra cung gia tri.

Chay: py -m pytest tests/test_score_cache.py -q
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan import query
from confscan.models import Conference
from confscan.profile import DEFAULT_PROFILE, personalized_score
from confscan.query import (
    PERSONAL_CACHE,
    _topic_terms,
    clear_score_cache,
    fee_category,
    recommend_score,
)


def _future(days):
    return (date.today() + timedelta(days=days)).isoformat()


def _conf(**kw):
    kw.setdefault("source", "wikicfp")
    kw.setdefault("acronym", "CACHE")
    kw.setdefault("year", 2030)
    return Conference(**kw)


# ---------------- memoize = cung ket qua ----------------

def test_recommend_score_memoized_same_result():
    clear_score_cache()
    c = _conf(rank_core="A", paper_deadline=_future(60))
    first = recommend_score(c, mode="top")
    # lan 2: phai bang het + co trong cache
    assert recommend_score(c, mode="top") == first
    assert recommend_score(c, mode="top") == first
    assert any(k[0] == c.key and k[1] == "top" for k in query._RECO_CACHE)


def test_recommend_score_cache_hit_skips_compute(monkeypatch):
    clear_score_cache()
    c = _conf(rank_core="A", paper_deadline=_future(60))
    val = recommend_score(c, mode="top")
    calls = {"n": 0}
    real = query._recommend_score_compute

    def spy(conf, mode):
        calls["n"] += 1
        return real(conf, mode)

    monkeypatch.setattr(query, "_recommend_score_compute", spy)
    # da cache -> khong goi lai compute
    assert recommend_score(c, mode="top") == val
    assert calls["n"] == 0


def test_recommend_score_modes_independent():
    clear_score_cache()
    c = _conf(rank_core="A", fee_text="Free", paper_deadline=_future(60))
    top = recommend_score(c, mode="top")
    easy = recommend_score(c, mode="easy")
    # 2 mode cache rieng, khong de len nhau
    assert recommend_score(c, mode="top") == top
    assert recommend_score(c, mode="easy") == easy


def test_fee_category_memoized_keyed_on_fee_text():
    clear_score_cache()
    a = _conf(fee_text="$299")
    b = _conf(fee_text="$601")   # CUNG key CACHE::2030, khac fee_text
    assert fee_category(a) == "lt300"
    assert fee_category(b) == "gt600"   # khong bi a lam ban cache
    assert "$299" in query._FEE_CACHE and "$601" in query._FEE_CACHE


def test_personalized_score_memoized_same_result():
    clear_score_cache()
    c = _conf(rank_core="A", fee_text="$200", paper_deadline=_future(60))
    prof = dict(DEFAULT_PROFILE)
    first = personalized_score(c, prof)
    assert personalized_score(c, prof) == first
    assert len(PERSONAL_CACHE) == 1


def test_personalized_score_profile_signature_distinct():
    clear_score_cache()
    c = _conf(rank_core="A", fee_text="$200", paper_deadline=_future(60))
    p1 = dict(DEFAULT_PROFILE)
    p2 = dict(DEFAULT_PROFILE, budget_usd=50)   # budget thap -> diem khac
    s1 = personalized_score(c, p1)
    s2 = personalized_score(c, p2)
    # 2 profile khac signature -> 2 entry, ket qua doc lap
    assert personalized_score(c, p1) == s1
    assert personalized_score(c, p2) == s2
    assert len(PERSONAL_CACHE) == 2


# ---------------- invalidate ----------------

def test_clear_score_cache_empties_all():
    clear_score_cache()
    c = _conf(rank_core="A", fee_text="$200", paper_deadline=_future(60))
    recommend_score(c, mode="top")
    fee_category(c)
    personalized_score(c, dict(DEFAULT_PROFILE))
    assert query._RECO_CACHE and query._FEE_CACHE and PERSONAL_CACHE
    clear_score_cache()
    assert not query._RECO_CACHE
    assert not query._FEE_CACHE
    assert not PERSONAL_CACHE


def test_cache_no_stale_when_same_key_field_changes():
    # Conf cung key nhung doi field anh huong diem -> signature khac ->
    # KHONG tra ket qua cu (chung minh memoize an toan).
    clear_score_cache()
    a = _conf(rank_core="C", paper_deadline=_future(60))
    b = _conf(rank_core="A*", paper_deadline=_future(60))  # cung key, tier cao hon
    sa = recommend_score(a, mode="top")
    sb = recommend_score(b, mode="top")
    assert sb > sa   # A* phai cao hon C du cung key
    pa = personalized_score(a, dict(DEFAULT_PROFILE))
    pb = personalized_score(b, dict(DEFAULT_PROFILE))
    assert pb != pa


# ---------------- _topic_terms lru_cache ----------------

def test_topic_terms_cached_and_stable():
    t1 = _topic_terms("machine learning")
    t2 = _topic_terms("machine learning")
    assert t1 == t2
    assert t1[0] == "machine learning"
    assert "artificial intelligence" in t1
    # input chuoi ngan, hashable -> lru_cache khong loi
    assert _topic_terms("") == ("",)
