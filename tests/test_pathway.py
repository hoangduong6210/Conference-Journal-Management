# -*- coding: utf-8 -*-
"""Test Sprint 6 (@data-qa): journal_score + lo trinh cong bo
(related_journals / related_conferences) trong confscan/query.py.

Chung minh:
- journal_score: Q1 cung field > Q4 khac field; tra 0..100; APC re/free diem cao.
- related_journals: tra journal DUNG NGANH voi 1 conference, uu tien Q1.
- related_conferences: tra conf DUNG NGANH voi 1 journal, uu tien tier cao.
- Memoize: cung input -> cung output; clear_score_cache() xoa JOURNAL_CACHE.
- KHONG goi mang/DB that — Journal la fake duck-typed, Conference la dataclass.

Chay: py -m pytest tests/test_pathway.py -q
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan import query
from confscan.models import Conference
from confscan.profile import DEFAULT_PROFILE
from confscan.query import (
    JOURNAL_CACHE,
    clear_score_cache,
    journal_score,
    related_conferences,
    related_journals,
)


def _future(days):
    return (date.today() + timedelta(days=days)).isoformat()


class FakeJournal:
    """Journal duck-typed (KHONG dung journals.Journal de tranh DB schema)."""

    def __init__(self, key="j1", quartile="", categories="", apc_usd=None,
                 apc_text="", region="", h_index=0, sjr=0.0):
        self.key = key
        self.quartile = quartile
        self.categories = categories
        self.apc_usd = apc_usd
        self.apc_text = apc_text
        self.region = region
        self.h_index = h_index
        self.sjr = sjr


def _conf(**kw):
    kw.setdefault("source", "wikicfp")
    kw.setdefault("acronym", "PWAY")
    kw.setdefault("year", 2030)
    return Conference(**kw)


def _profile(fields=None, budget=800):
    return dict(DEFAULT_PROFILE, fields=fields or [], budget_usd=budget)


# ==================== journal_score ====================

def test_journal_score_q1_same_field_beats_q4_other_field():
    clear_score_cache()
    prof = _profile(fields=["tourism"])
    q1_match = FakeJournal(key="a", quartile="Q1",
                           categories="Tourism, Leisure and Hospitality Management",
                           apc_usd=0)
    q4_other = FakeJournal(key="b", quartile="Q4",
                           categories="Nuclear Physics", apc_usd=3000)
    s1 = journal_score(q1_match, prof)
    s4 = journal_score(q4_other, prof)
    assert s1 > s4
    assert 0 <= s1 <= 100 and 0 <= s4 <= 100


def test_journal_score_in_range():
    clear_score_cache()
    prof = _profile(fields=["ai"])
    for q in ("Q1", "Q2", "Q3", "Q4", ""):
        j = FakeJournal(quartile=q, categories="Artificial Intelligence")
        s = journal_score(j, prof)
        assert 0 <= s <= 100


def test_journal_score_sjr_tiebreak_same_band():
    # 2 journal CUNG quartile + CUNG field + CUNG APC -> chi khac SJR.
    # Journal SJR cao phai diem cao hon (tie-break on dinh), nhung KHONG vuot 1
    # diem (cung band/diem chinh).
    clear_score_cache()
    # APC > budget de diem chinh < 100 (tranh tran 100 noi eps bi cat).
    prof = _profile(fields=["ai"], budget=500)
    hi = FakeJournal(key="hi", quartile="Q1",
                     categories="Artificial Intelligence", apc_usd=2000, sjr=12.0)
    lo = FakeJournal(key="lo", quartile="Q1",
                     categories="Artificial Intelligence", apc_usd=2000, sjr=0.3)
    s_hi = journal_score(hi, prof)
    s_lo = journal_score(lo, prof)
    assert s_hi > s_lo                       # SJR cao len truoc
    assert int(s_hi) == int(s_lo)            # cung diem chinh (cung band)
    assert (s_hi - s_lo) < 1.0               # tie-break < 1 diem -> khong doi band


def test_journal_score_sjr_tiebreak_stable_among_equal():
    # Nhieu journal Q1 DONG DIEM chinh (giong canh "804 journal Q1 cung diem"):
    # them SJR khac nhau -> thu tu xep on dinh & dung (SJR giam dan).
    clear_score_cache()
    prof = _profile(fields=["ai"], budget=500)
    sjrs = [0.1, 5.0, 1.2, 9.9, 0.0, 3.3]
    js = [FakeJournal(key="k%d" % i, quartile="Q1",
                      categories="Artificial Intelligence", apc_usd=2000, sjr=s)
          for i, s in enumerate(sjrs)]
    ordered = sorted(js, key=lambda j: -journal_score(j, prof))
    got_sjr = [j.sjr for j in ordered]
    assert got_sjr == sorted(sjrs, reverse=True)   # SJR cao -> dau bang


def test_journal_score_tiebreak_never_crosses_band():
    # Tie-break KHONG bao gio dua journal band thap (Q2) vuot journal band cao
    # (Q1) du Q2 co SJR cuc lon. Diem chinh (band) van quyet dinh truoc.
    clear_score_cache()
    prof = _profile(fields=["ai"])
    q1_low_sjr = FakeJournal(key="q1", quartile="Q1",
                             categories="Artificial Intelligence",
                             apc_usd=0, sjr=0.01)
    q2_huge_sjr = FakeJournal(key="q2", quartile="Q2",
                              categories="Artificial Intelligence",
                              apc_usd=0, sjr=999.0)
    assert journal_score(q1_low_sjr, prof) > journal_score(q2_huge_sjr, prof)


def test_journal_score_caps_at_100():
    # Perfect-match Q1 (diem chinh 100) + SJR khong lo -> KHONG vuot 100.
    clear_score_cache()
    prof = _profile(fields=["ai"], budget=5000)
    perfect = FakeJournal(key="perfect", quartile="Q1",
                          categories="Artificial Intelligence",
                          apc_usd=0, sjr=999.0)
    s = journal_score(perfect, prof)
    assert s <= 100.0


def test_journal_score_cheap_apc_beats_expensive():
    clear_score_cache()
    prof = _profile(fields=["ai"], budget=500)
    cheap = FakeJournal(key="c", quartile="Q2",
                        categories="Artificial Intelligence", apc_usd=0)
    pricey = FakeJournal(key="p", quartile="Q2",
                         categories="Artificial Intelligence", apc_usd=3000)
    assert journal_score(cheap, prof) > journal_score(pricey, prof)


def test_journal_score_category_topic_map():
    # category "Artificial Intelligence" phai khop field "ai" qua map Scimago.
    clear_score_cache()
    prof = _profile(fields=["ai"])
    j_ai = FakeJournal(quartile="Q1", categories="Artificial Intelligence")
    j_off = FakeJournal(key="off", quartile="Q1", categories="Marine Biology")
    assert journal_score(j_ai, prof) > journal_score(j_off, prof)


def test_journal_score_empty_fields_neutral():
    clear_score_cache()
    prof = _profile(fields=[])
    j = FakeJournal(quartile="Q2", categories="Anything")
    s = journal_score(j, prof)
    assert 0 <= s <= 100


# ==================== memoize ====================

def test_journal_score_memoized_same_result():
    clear_score_cache()
    prof = _profile(fields=["ai"])
    j = FakeJournal(quartile="Q1", categories="Artificial Intelligence",
                    apc_usd=100)
    first = journal_score(j, prof)
    assert journal_score(j, prof) == first
    assert journal_score(j, prof) == first
    assert len(JOURNAL_CACHE) == 1


def test_journal_score_cache_hit_skips_compute(monkeypatch):
    clear_score_cache()
    prof = _profile(fields=["ai"])
    j = FakeJournal(quartile="Q1", categories="Artificial Intelligence")
    val = journal_score(j, prof)
    calls = {"n": 0}
    real = query._journal_score_compute

    def spy(jj, p):
        calls["n"] += 1
        return real(jj, p)

    monkeypatch.setattr(query, "_journal_score_compute", spy)
    assert journal_score(j, prof) == val
    assert calls["n"] == 0


def test_journal_score_profiles_distinct():
    clear_score_cache()
    j = FakeJournal(quartile="Q2", categories="Artificial Intelligence",
                    apc_usd=2000)
    p1 = _profile(fields=["ai"], budget=3000)   # du ngan sach
    p2 = _profile(fields=["ai"], budget=300)    # vuot ngan sach -> APC-fit thap
    s1 = journal_score(j, p1)
    s2 = journal_score(j, p2)
    assert s1 != s2
    assert len(JOURNAL_CACHE) == 2


def test_clear_score_cache_empties_journal_cache():
    clear_score_cache()
    journal_score(FakeJournal(quartile="Q1", categories="AI"),
                  _profile(fields=["ai"]))
    assert JOURNAL_CACHE
    clear_score_cache()
    assert not JOURNAL_CACHE


def test_journal_score_no_stale_on_field_change():
    # cung key nhung doi quartile -> signature khac -> khong tra ket qua cu.
    clear_score_cache()
    prof = _profile(fields=["ai"])
    low = FakeJournal(key="x", quartile="Q4", categories="Artificial Intelligence")
    high = FakeJournal(key="x", quartile="Q1", categories="Artificial Intelligence")
    assert journal_score(high, prof) > journal_score(low, prof)


def test_journal_score_no_stale_on_sjr_change():
    # cung key nhung doi SJR -> signature khac -> cache khong tra ket qua cu.
    clear_score_cache()
    prof = _profile(fields=["ai"])
    lo = FakeJournal(key="z", quartile="Q1",
                     categories="Artificial Intelligence", apc_usd=2000, sjr=0.1)
    hi = FakeJournal(key="z", quartile="Q1",
                     categories="Artificial Intelligence", apc_usd=2000, sjr=15.0)
    s_lo = journal_score(lo, prof)
    s_hi = journal_score(hi, prof)
    assert s_hi > s_lo


# ==================== related_journals ====================

def test_related_journals_returns_same_field():
    journals = [
        FakeJournal(key="tj", quartile="Q1",
                    categories="Tourism, Leisure and Hospitality Management",
                    sjr=2.0),
        FakeJournal(key="aij", quartile="Q1",
                    categories="Artificial Intelligence", sjr=3.0),
        FakeJournal(key="bio", quartile="Q1", categories="Marine Biology",
                    sjr=5.0),
    ]
    conf = _conf(name="Int Conf on Tourism Management", topics="tourism hotel")
    out = related_journals(conf, journals, top=5)
    keys = [j.key for j in out]
    assert "tj" in keys
    assert "bio" not in keys


def test_related_journals_q1_before_q4():
    journals = [
        FakeJournal(key="q4", quartile="Q4", categories="Artificial Intelligence",
                    sjr=9.0),
        FakeJournal(key="q1", quartile="Q1", categories="Artificial Intelligence",
                    sjr=1.0),
    ]
    conf = _conf(name="AI Conference", topics="artificial intelligence",
                 sub="AI")
    out = related_journals(conf, journals)
    assert out[0].key == "q1"   # Q1 truoc Q4 du SJR thap hon


def test_related_journals_top_limit():
    journals = [FakeJournal(key="j%d" % i, quartile="Q1",
                            categories="Artificial Intelligence", sjr=i)
                for i in range(10)]
    conf = _conf(name="AI", topics="artificial intelligence")
    assert len(related_journals(conf, journals, top=3)) == 3


def test_related_journals_no_topics_empty():
    conf = _conf(name="", topics="", sub="")
    assert related_journals(conf, [FakeJournal(categories="AI")]) == []


# ==================== related_conferences ====================

def test_related_conferences_returns_same_field():
    confs = [
        _conf(acronym="AIC", name="AI Conference",
              topics="artificial intelligence", paper_deadline=_future(30)),
        _conf(acronym="BIO", name="Biology Meet", topics="marine biology",
              paper_deadline=_future(30)),
    ]
    journal = FakeJournal(categories="Artificial Intelligence")
    out = related_conferences(journal, confs)
    acros = [c.acronym for c in out]
    assert "AIC" in acros
    assert "BIO" not in acros


def test_related_conferences_high_tier_first():
    confs = [
        _conf(acronym="LOW", name="AI Conf", topics="artificial intelligence",
              rank_core="C", paper_deadline=_future(30)),
        _conf(acronym="TOP", name="AI Conf", topics="artificial intelligence",
              rank_core="A*", paper_deadline=_future(30)),
    ]
    journal = FakeJournal(categories="Artificial Intelligence")
    out = related_conferences(journal, confs)
    assert out[0].acronym == "TOP"


def test_related_conferences_open_deadline_before_expired():
    confs = [
        _conf(acronym="EXP", name="AI Conf", topics="artificial intelligence",
              rank_core="A", paper_deadline=_future(-10)),
        _conf(acronym="OPEN", name="AI Conf", topics="artificial intelligence",
              rank_core="A", paper_deadline=_future(20)),
    ]
    journal = FakeJournal(categories="Artificial Intelligence")
    out = related_conferences(journal, confs)
    assert out[0].acronym == "OPEN"   # con han truoc het han (cung tier)


def test_related_conferences_no_categories_empty():
    journal = FakeJournal(categories="")
    conf = _conf(name="AI", topics="artificial intelligence")
    assert related_conferences(journal, [conf]) == []
