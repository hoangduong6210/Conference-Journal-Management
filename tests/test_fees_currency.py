# -*- coding: utf-8 -*-
"""Test fee tien te A chau so lon (Sprint 1 #1, @scanner-dev).

Bug goc: fees._MONEY chi bat 2-4 chu so, khong co dau phan cach nghin va
thieu JPY/VND/TWD/KRW/CNY/INR -> bo sot phi cua nguon university (Dai/VN/
Nhat/Han). Quyet dinh PM: query._CURRENCY_TO_USD la nguon don vi DUY NHAT,
fees.py import tu do; fees._MONEY va query._FEE_PAIR nhan cung tap don vi
+ dau nghin (50,000 / 2.000.000 / 50 000).
Chay: py -m pytest tests/ -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.enrich.fees import _extract_fees, _MONEY
from confscan.models import Conference
from confscan.query import _fee_usd, fee_category


def _cat(txt):
    return fee_category(Conference(source="t", acronym="X", fee_text=txt))


# ---------------- _fee_usd: quy doi uoc luong ----------------

def test_jpy_comma_thousands():
    assert round(_fee_usd(u"¥50,000")) == 333
    assert _cat(u"¥50,000") == "b300_600"


def test_vnd_dot_thousands():
    assert round(_fee_usd(u"2.000.000 VND")) == 80
    assert _cat(u"2.000.000 VND") == "lt300"


def test_twd_nt_dollar():
    assert round(_fee_usd(u"NT$ 12,000")) == 375
    assert _cat(u"NT$ 12,000") == "b300_600"


def test_space_thousands():
    assert round(_fee_usd(u"50 000 JPY")) == 333


def test_dong_symbol_prefix():
    assert _cat(u"₫2.000.000") == "lt300"


def test_krw_cny_inr():
    assert _cat(u"KRW 450,000") == "b300_600"
    assert _cat(u"RMB 2,400") == "b300_600"
    assert _cat(u"INR 8,000") == "lt300"


def test_usd_khong_hong_quy_cu():
    assert _fee_usd(u"USD 350") == 350
    assert _cat(u"$95") == "lt300"
    assert _cat(u"Student: $100 / $450") == "lt300"
    assert _cat(u"free for students") == "free"
    assert _cat(u"") == "unknown"
    assert _cat(u"see website") == "unknown"


# ---------------- fees._MONEY: regex trich tu HTML ----------------

def test_money_regex_bat_so_lon():
    for s in (u"¥50,000", u"2.000.000 VND", u"NT$ 12,000", u"KRW 450,000"):
        assert _MONEY.search(s), s


def test_money_regex_khong_bat_chu_dinh_lien():
    # 'VND' phai dung rieng, khong phai mot phan cua tu khac
    assert not _MONEY.search(u"500 VNDirect")


def test_extract_fees_tu_html():
    html = (u"<p>Registration fee: ¥50,000 for participants. "
            u"Sinh vien (student): ¥20,000.</p>")
    out = _extract_fees(html)
    assert u"50,000" in out and u"Student:" in out
