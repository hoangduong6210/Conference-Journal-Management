# -*- coding: utf-8 -*-
"""Test fee bucket (query.fee_category + query._fee_usd) — ton dong Sprint 1
cua @data-qa, BO SUNG cho tests/test_fees_currency.py cua @scanner-dev
(file do da phu: ¥50,000 / 2.000.000 VND / NT$ 12,000 / KRW 450,000 /
"free for students" / "" / "Student: $100 / $450" — KHONG lap lai o day).

O day them cac case con thieu:
- KRW 400,000 ~ 296 USD -> lt300 (bien doi nguoc voi KRW 450,000 -> b300_600)
- "Free" dung mot minh (viet hoa) -> free
- "Student: $100" dung mot minh -> lt300
- bien cac bucket: 299/300/600/601 USD
- so < 1 USD -> free (nhanh usd < 1)

Chay: py -m pytest tests/ -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.models import Conference
from confscan.query import _fee_usd, fee_category


def _cat(txt):
    return fee_category(Conference(source="t", acronym="X", fee_text=txt))


# ---------------- KRW quanh bien 300 USD ----------------

def test_krw_400k_quy_doi_va_bucket():
    # 400,000 / 1350 ~ 296.3 USD -> duoi nguong 300
    usd = _fee_usd(u"KRW 400,000")
    assert usd is not None
    assert round(usd) == 296
    assert _cat(u"KRW 400,000") == "lt300"


def test_krw_suffix_cung_nhan():
    # don vi dung sau so cung phai bat ("400,000 KRW")
    assert _cat(u"400,000 KRW") == "lt300"


# ---------------- free / student dung mot minh ----------------

def test_free_viet_hoa_dung_mot_minh():
    assert _cat(u"Free") == "free"
    assert _cat(u"FREE") == "free"


def test_student_prefix_dung_mot_minh():
    assert _fee_usd(u"Student: $100") == 100
    assert _cat(u"Student: $100") == "lt300"


# ---------------- bien cac bucket USD ----------------

def test_bucket_boundaries_usd():
    assert _cat(u"$299") == "lt300"      # < 300
    assert _cat(u"$300") == "b300_600"   # 300 thuoc bucket giua
    assert _cat(u"$600") == "b300_600"   # 600 van thuoc bucket giua
    assert _cat(u"$601") == "gt600"      # > 600


def test_duoi_1_usd_coi_la_free():
    # vd phi tuong trung 0.5 USD (hoac quy doi tien te ra < 1 USD)
    assert _cat(u"$0.5") == "free"
