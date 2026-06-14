# -*- coding: utf-8 -*-
"""Test chuan hoa acronym tu nguon (Sprint 1 #3, @scanner-dev + quyet dinh PM).

Bug goc: scraper university sinh acronym co dau cau duoi ("ICMIT-") -> key
"ICMIT-::2026" gan-trung voi "ICMIT::2026" tu conferenceindex. Chuan hoa
2 lop: __post_init__ (moi scraper deu qua dataclass) + property key (tu ve
khi acronym bi gan lai). DB cu co key "ICMIT-::2026" KHONG migrate o day —
dedup la viec cua @data-qa.
Chay: py -m pytest tests/ -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.models import Conference


def test_strip_dau_cau_duoi():
    c = Conference(source="university", acronym="ICMIT-", year=2026)
    assert c.acronym == "ICMIT"
    assert c.key == "ICMIT::2026"


def test_strip_dau_cau_dau_va_khoang_trang():
    c = Conference(source="x", acronym=" .ai_ ", year=2025)
    assert c.key == "AI::2025"


def test_khong_pha_key_chuan():
    c = Conference(source="x", acronym="NeurIPS", year=2026)
    assert c.acronym == "NeurIPS"
    assert c.key == "NEURIPS::2026"


def test_property_key_tu_ve_khi_gan_lai():
    c = Conference(source="x", acronym="OK", year=2026)
    c.acronym = "ICMIT-"
    assert c.key == "ICMIT::2026"


def test_round_trip_from_dict():
    c = Conference(source="university", acronym="ICMIT-", year=2026)
    c2 = Conference.from_dict(c.to_dict())
    assert c2.key == "ICMIT::2026"
