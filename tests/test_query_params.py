# -*- coding: utf-8 -*-
"""Unit test cho 2 ham thuan params_to_state / state_to_params (Sprint 3).

Boi canh: app.py chay Streamlit code o muc module nen KHONG import truc tiep
duoc trong pytest. Theo thoa thuan 📬 (data-qa -> ui-dev 2026-06-12), 2 ham
duoc dat o module thuan `confscan/urlstate.py` (import an toan, khong dung
streamlit). Khi module chua ton tai, ca file SKIP (importorskip) — khong
fail oan trong luc ui-dev dang lam song song.

Contract (mapping param <-> session-state key, chi chua gia tri KHAC default):
    lang  <-> "lang"        (str,  default "vi"; chi nhan vi/en/zh)
    q     <-> "f_search"    (str,  default "")
    reg   <-> "f_regions"   (list, csv)
    tier  <-> "f_tiers"     (list, csv; chi nhan A*/A/B/C/unranked)
    ctry  <-> "f_countries" (list, csv)
    days  <-> "f_max_days"  (int,  default 365; param khong phai so -> bo qua)
    sv    <-> "f_student"   (bool, default False; encode "1")
- params_to_state(qp: dict) -> dict: CHI tra cac key hop le co mat trong qp
  (de override len defaults); gia tri rac ("days=abc", "tier=Z9") bi bo qua.
- state_to_params(ss_like: dict) -> dict: CHI chua key khac default;
  list encode csv; ss_like thieu key -> coi nhu default.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

urlstate = pytest.importorskip(
    "confscan.urlstate")  # chua co module -> skip (cho @ui-dev tach ham)

params_to_state = urlstate.params_to_state
state_to_params = urlstate.state_to_params


# ---------------- state -> params ----------------

def test_default_state_gives_empty_params():
    ss = {"lang": "vi", "f_search": "", "f_regions": [], "f_tiers": [],
          "f_countries": [], "f_max_days": 365, "f_student": False}
    assert state_to_params(ss) == {}


def test_missing_keys_treated_as_default():
    # ss_like thieu key (vd: goi truoc khi init day du) -> khong no
    assert state_to_params({}) == {}


def test_nondefault_values_appear():
    ss = {"lang": "en", "f_search": "tourism", "f_max_days": 90,
          "f_student": True}
    params = state_to_params(ss)
    assert params.get("lang") == "en"
    assert params.get("q") == "tourism"
    assert params.get("days") == "90"
    assert params.get("sv") == "1"


def test_default_values_absent_even_when_mixed():
    ss = {"lang": "vi", "f_search": "nlp", "f_max_days": 365,
          "f_student": False, "f_regions": []}
    params = state_to_params(ss)
    assert params.get("q") == "nlp"
    for absent in ("lang", "days", "sv", "reg"):
        assert absent not in params


def test_csv_encode_lists():
    ss = {"f_regions": ["Asia", "Europe"], "f_tiers": ["A*", "B"],
          "f_countries": ["Vietnam"]}
    params = state_to_params(ss)
    assert params.get("reg") == "Asia,Europe"
    assert params.get("tier") == "A*,B"
    assert params.get("ctry") == "Vietnam"


# ---------------- params -> state ----------------

def test_csv_decode_lists():
    state = params_to_state({"reg": "Asia,Europe", "tier": "A*,B"})
    assert state.get("f_regions") == ["Asia", "Europe"]
    assert state.get("f_tiers") == ["A*", "B"]


def test_scalar_params():
    state = params_to_state({"lang": "zh", "q": "tourism", "days": "90",
                             "sv": "1"})
    assert state.get("lang") == "zh"
    assert state.get("f_search") == "tourism"
    assert state.get("f_max_days") == 90
    assert state.get("f_student") is True


def test_garbage_days_ignored():
    state = params_to_state({"days": "abc"})
    assert "f_max_days" not in state


def test_garbage_tier_dropped():
    # Toan bo gia tri rac -> khong set key
    state = params_to_state({"tier": "Z9"})
    assert not state.get("f_tiers")
    # Tron lan: giu phan hop le, bo phan rac
    state = params_to_state({"tier": "A,Z9"})
    assert state.get("f_tiers") == ["A"]
    assert "Z9" not in (state.get("f_tiers") or [])


def test_garbage_lang_ignored():
    state = params_to_state({"lang": "xx"})
    assert "lang" not in state


def test_unknown_param_ignored():
    state = params_to_state({"foo": "bar"})
    assert "foo" not in state
    assert "bar" not in list(state.values())


def test_empty_params_give_empty_state():
    # params_to_state CHI tra key co mat & hop le — qp rong thi khong
    # override gi (app giu nguyen defaults cua ss.f_*)
    assert params_to_state({}) == {}


# ---------------- roundtrip ----------------

def test_roundtrip_state_params_state():
    ss = {"lang": "en", "f_search": "machine learning",
          "f_regions": ["Asia", "North America"], "f_tiers": ["A*", "A"],
          "f_countries": ["Japan", "Vietnam"], "f_max_days": 180,
          "f_student": True}
    back = params_to_state(state_to_params(ss))
    assert back == ss


def test_roundtrip_partial_state():
    ss = {"f_tiers": ["unranked"], "f_max_days": 30}
    back = params_to_state(state_to_params(ss))
    assert back.get("f_tiers") == ["unranked"]
    assert back.get("f_max_days") == 30
    # cac key default khong duoc tu nhien moc ra sau roundtrip
    for absent in ("lang", "f_search", "f_student"):
        assert absent not in back
