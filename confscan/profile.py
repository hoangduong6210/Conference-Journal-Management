# -*- coding: utf-8 -*-
"""Ca nhan hoa (thiet ke theo tu van Grok 2026-06-12).

Ho so user luu LOCAL trong bang settings (key "profile", JSON phang co version).
Diem ca nhan = 0.65 * diem nen (top/easy) + 0.35 * do khop ho so, kem
danh sach LY DO giai thich duoc (i18n key + tham so) de UI hien badge
"Vi sao goi y conf nay".

Nguyen tac (PM_BOARD): khong hard-filter mac dinh (catalog nho, de "echo
chamber"); ho so rong van cho diem trung tinh.
"""
from typing import List, Tuple

from .db import Database
from .models import Conference
from .query import (PERSONAL_CACHE, _fee_usd, _topic_terms, fee_category,
                   recommend_score)
from .regions import country_to_region
from .utils import days_left


def _profile_signature(profile: dict) -> tuple:
    """Chu ky bat bien cua profile cho cache key personalized_score —
    gom MOI truong anh huong diem (fields la list -> tuple de hashable)."""
    return (
        profile.get("role"),
        tuple(profile.get("fields") or []),
        profile.get("country", ""),
        profile.get("travel", "international"),
        float(profile.get("budget_usd", 800)),
        profile.get("ambition", "B"),
        int(profile.get("lead_days", 45)),
    )

PROFILE_KEY = "profile"

DEFAULT_PROFILE = {
    "version": 1,
    "role": "phd",            # prof | postdoc | phd | master | undergrad
    "fields": [],             # danh sach tu khoa linh vuc user chon/tu go
    "country": "",            # quoc gia cua user
    "travel": "international",  # local | regional | international | anywhere
    "budget_usd": 800,        # tran ngan sach phi dang ky (uoc luong USD)
    "ambition": "B",          # A* | A | B | C | any  (tier toi thieu mong muon)
    "lead_days": 45,          # so ngay toi thieu can co truoc deadline
}

ROLES = ["prof", "postdoc", "phd", "master", "undergrad"]
TRAVELS = ["local", "regional", "international", "anywhere"]
AMBITIONS = ["A*", "A", "B", "C", "any"]

_TIER_LEVEL = {"A*": 4, "A": 3, "B": 2, "C": 1, "": 0}


def load_profile(db: Database) -> dict:
    saved = db.setting_get(PROFILE_KEY, {}) or {}
    profile = dict(DEFAULT_PROFILE)
    profile.update({k: v for k, v in saved.items() if k in DEFAULT_PROFILE})
    # Copy list de mutate in-place khong lam ban DEFAULT_PROFILE (phat hien boi data-qa)
    profile["fields"] = list(profile.get("fields") or [])
    return profile


def save_profile(db: Database, profile: dict) -> None:
    clean = {k: profile.get(k, v) for k, v in DEFAULT_PROFILE.items()}
    db.setting_set(PROFILE_KEY, clean)


def is_profile_filled(profile: dict) -> int:
    """So truong user da dien khac mac dinh (de hien progress 'x/7')."""
    n = 0
    for k in ("role", "fields", "country", "travel", "budget_usd",
              "ambition", "lead_days"):
        if profile.get(k) != DEFAULT_PROFILE[k]:
            n += 1
    return n


# ---------------- cac thanh phan do khop (0..1) ----------------
def _field_overlap(c: Conference, fields: list):
    if not fields:
        return 0.5, []          # chua khai bao -> trung tinh
    hay = " ".join([c.acronym, c.name or "", c.topics or "",
                    c.sub or ""]).lower()
    matched = []
    for f in fields:
        if any(term in hay for term in _topic_terms(f)):
            matched.append(f)
    return (len(matched) / float(len(fields)), matched)


def _travel_fit(c: Conference, country: str, travel: str) -> float:
    if c.region == "Online":
        return 1.0
    if not country:
        return 0.7
    same_country = (c.country or "").lower() == country.lower()
    same_region = c.region == country_to_region(country)
    if travel == "local":
        return 1.0 if same_country else (0.3 if same_region else 0.0)
    if travel == "regional":
        return 1.0 if same_region else 0.2
    if travel == "international":
        return 1.0 if same_region else 0.7
    return 1.0  # anywhere


def _fee_fit(c: Conference, budget: float) -> float:
    cat = fee_category(c)
    if cat == "free":
        return 1.0
    usd = _fee_usd(c.fee_text or "")
    if usd is None:
        return 0.5              # chua ro phi -> trung tinh
    if usd <= budget:
        return 1.0
    if usd <= budget * 1.5:
        return 0.4
    return 0.0


def _tier_fit(c: Conference, ambition: str) -> float:
    tier = (c.rank_core or c.rank_ccf or "").strip().upper()
    if ambition == "any":
        return 1.0 if not c.predatory else 0.5
    want = _TIER_LEVEL.get(ambition, 2)
    have = _TIER_LEVEL.get(tier if tier in _TIER_LEVEL else "", 0)
    if have >= want:
        return 1.0
    if have == want - 1:
        return 0.6
    return 0.15 if have else 0.05


def _lead_fit(c: Conference, lead_days: int) -> float:
    dl = days_left(c.best_deadline)
    if dl is None:
        return 0.5
    if dl < 0:
        return 0.0
    if dl >= lead_days:
        return 1.0
    if dl >= lead_days / 2.0:
        return 0.5
    return 0.1


def personal_match(c: Conference, profile: dict):
    """Tra ve (match 0..1, reasons) — reasons la list (i18n_key, *args),
    chi gom thanh phan khop tot (>=0.7) de UI hien badge 'Vi sao'."""
    reasons: List[Tuple] = []

    f_score, matched = _field_overlap(c, profile.get("fields") or [])
    t_score = _travel_fit(c, profile.get("country", ""),
                          profile.get("travel", "international"))
    fee_score = _fee_fit(c, float(profile.get("budget_usd", 800)))
    tier_score = _tier_fit(c, profile.get("ambition", "B"))
    lead_score = _lead_fit(c, int(profile.get("lead_days", 45)))

    if matched and f_score >= 0.5:
        reasons.append(("r_field", ", ".join(matched[:3])))
    if t_score >= 0.9 and (c.country or c.region == "Online"):
        reasons.append(("r_travel", c.country or "Online"))
    if fee_score >= 0.9 and (c.fee_text or fee_category(c) == "free"):
        reasons.append(("r_fee", c.fee_text or "Free",
                        int(profile.get("budget_usd", 800))))
    if tier_score >= 0.9 and (c.rank_core or c.rank_ccf):
        reasons.append(("r_tier", c.rank_core or c.rank_ccf))
    dl = days_left(c.best_deadline)
    if lead_score >= 0.9 and dl is not None:
        reasons.append(("r_lead", dl))

    match = (0.30 * f_score + 0.20 * t_score + 0.15 * fee_score +
             0.15 * tier_score + 0.10 * lead_score + 0.10)
    return match, reasons


def personalized_score(c: Conference, profile: dict) -> int:
    """0.65 * diem nen (chuan hoa) + 0.35 * do khop ho so, thang 100.

    Memoize theo (c.key, profile_signature) — goi hang nghin lan/rerun. Cache
    dung chung PERSONAL_CACHE trong query.py, xoa qua query.clear_score_cache()
    (ui-dev goi khi reload DB / profile doi)."""
    ck = (c.key, _conf_score_signature(c), _profile_signature(profile))
    cached = PERSONAL_CACHE.get(ck)
    if cached is not None:
        return cached
    cached = _personalized_score_compute(c, profile)
    PERSONAL_CACHE[ck] = cached
    return cached


def _conf_score_signature(c: Conference) -> tuple:
    """Cac field conf anh huong personalized_score (recommend + personal_match)
    -> cache khong tra ket qua cu khi conf cung key doi field trong 1 phien."""
    return (c.acronym, c.name, c.topics, c.sub, c.rank_core, c.rank_ccf,
            c.predatory, c.region, c.country, c.fee_text, c.process,
            c.best_deadline)


def _personalized_score_compute(c: Conference, profile: dict) -> int:
    base_mode = ("easy" if profile.get("role") in ("master", "undergrad")
                 else "top")
    base = max(0, recommend_score(c, mode=base_mode)) / 100.0
    match, _ = personal_match(c, profile)
    return int(round((0.65 * min(base, 1.0) + 0.35 * match) * 100))
