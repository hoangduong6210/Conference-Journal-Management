# -*- coding: utf-8 -*-
"""Encode/decode trang thai bo loc <-> URL query params (Sprint 3).

Module THUAN Python (khong import streamlit) theo thoa thuan 📬
data-qa <-> ui-dev 2026-06-12: app.py chay Streamlit o muc module nen
pytest khong import truc tiep duoc — 2 ham nay tach ra day de unit-test
bang dict thuong (tests/test_query_params.py), app.py chi import va goi.

Contract (param <-> state key, params CHI chua gia tri KHAC default):
    lang  <-> "lang"        (str,  default "vi"; chi nhan vi/en/zh)
    q     <-> "f_search"    (str,  default "")
    reg   <-> "f_regions"   (list, csv; chi nhan gia tri trong REGION_ORDER)
    tier  <-> "f_tiers"     (list, csv; chi nhan A*/A/B/C/unranked)
    ctry  <-> "f_countries" (list, csv tu do, strip + bo phan tu rong)
    days  <-> "f_max_days"  (int,  default 365; rac/ngoai khoang -> bo qua)
    sv    <-> "f_student"   (bool, default False; encode "1")

Quyet dinh PM Sprint 3: app.py CHI doc query params MOT LAN luc khoi tao
ss.f_* (khong pha mirror pattern), ghi nguoc sau khi sidebar tinh xong
state va CHI khi gia tri thuc su doi (tranh vong lap rerun).
"""
from .i18n import LANGS
from .regions import REGION_ORDER

DEFAULT_LANG = "vi"
# Giu dong bo voi TIER_OPTIONS trong app.py
TIERS = ["A*", "A", "B", "C", "unranked"]


def params_to_state(qp):
    """Decode query params -> dict {state_key: gia_tri} CHI gom gia tri
    hop le CO MAT trong qp (de override len defaults cua caller).

    qp: mapping str -> str (st.query_params hoac dict thuong trong test).
    Gia tri rac (khu vuc/tier la, days khong phai so, lang ngoai
    vi/en/zh...) bi BO QUA — caller giu default. Khong cham session_state.
    """
    out = {}

    def _get(name):
        v = qp.get(name)
        return v if isinstance(v, str) else None

    def _csv(name, allowed=None):
        raw = _get(name)
        if not raw:
            return None
        vals = [p.strip() for p in raw.split(",") if p.strip()]
        if allowed is not None:
            vals = [v for v in vals if v in allowed]
        return vals or None

    if _get("lang") in LANGS:
        out["lang"] = _get("lang")
    if (_get("q") or "").strip():
        out["f_search"] = _get("q").strip()
    for name, state_key, allowed in (("reg", "f_regions", REGION_ORDER),
                                     ("tier", "f_tiers", TIERS),
                                     ("ctry", "f_countries", None)):
        vals = _csv(name, allowed)
        if vals:
            out[state_key] = vals
    raw_days = _get("days")
    if raw_days:
        try:
            n = int(raw_days)
        except ValueError:
            n = None
        if n is not None and 7 <= n < 365:
            out["f_max_days"] = n
    if _get("sv") == "1":
        out["f_student"] = True
    return out


def state_to_params(state):
    """Encode state -> dict query params, CHI chua gia tri KHAC default.

    state: mapping (dict thuong; thieu key -> coi nhu default). Gia tri
    ve default thi KHONG xuat hien trong dict -> caller from_dict se xoa
    key khoi URL; so sanh to_dict() truoc khi ghi de tranh rerun thua.
    """
    out = {}
    lang_v = state.get("lang", DEFAULT_LANG)
    if lang_v in LANGS and lang_v != DEFAULT_LANG:
        out["lang"] = lang_v
    q = (state.get("f_search") or "").strip()
    if q:
        out["q"] = q
    for name, state_key in (("reg", "f_regions"), ("tier", "f_tiers"),
                            ("ctry", "f_countries")):
        vals = state.get(state_key)
        if vals:
            out[name] = ",".join(str(v) for v in vals)
    days = state.get("f_max_days", 365)
    if isinstance(days, int) and days < 365:
        out["days"] = str(days)
    if state.get("f_student"):
        out["sv"] = "1"
    return out
