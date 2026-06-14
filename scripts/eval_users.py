# -*- coding: utf-8 -*-
"""Vong lap danh gia: moi vong 1 tep 50 user NGAU NHIEN khac nhau.

Cham 3 truc:
- found: tim duoc conference vua tam (>=3 ideal = tron diem)
- completeness: thong tin tren top-5 ket qua co day du khong
  (deadline/link/dia diem/ngay dien ra/phi)
- ux: checklist loi UX con ton dong (cap nhat khi fix)

Satisfaction = 0.5*found + 0.3*completeness + 0.2*ux
"TUYET VOI" = TB >= 0.85 va moi nhom >= 0.75 va khong ai FAIL (<0.4).

Chay: py scripts/eval_users.py <round>
"""
import os
import random
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.query import (fee_category, filter_confs, recommend_score,
                            sort_confs, student_support)
from confscan.utils import days_left

ROUND = int(sys.argv[1]) if len(sys.argv) > 1 else 1
random.seed(1000 + ROUND * 77)   # moi vong 1 cohort khac nhau

db = Database()
CONFS = db.all()

# ----- UX checklist: tru diem cho loi CON TON DONG (cap nhat khi fix) -----
UX_PENALTIES = {
    # da fix: state-loss bo loc, dup-element-id, khong co goi y ket qua an,
    #         khong co chip tom tat, khong co bo loc SV, khong co tim dich danh
    "table_selection_reset_sau_track": 0.05,  # gioi han Streamlit, chua fix
    "khong_co_nhac_deadline_email": 0.05,     # backlog
}
UX_BASE = 1.0 - sum(UX_PENALTIES.values())

COUNTRY_REGION = {"Taiwan": "Asia", "USA": "North America",
                  "Vietnam": "Asia", "Japan": "Asia"}
KEYWORDS = ["", "", "", "ai", "machine learning", "security", "data",
            "software", "education", "engineering"]

ROLE_DEFS = [
    ("GS/PI top-tier",   dict(tiers=["A*", "A"], fee=None, anywhere=True)),
    ("Postdoc",          dict(tiers=["A", "B"], fee=None, anywhere=True)),
    ("NCS (PhD)",        dict(tiers=["A", "B", "C"], fee=None, anywhere=True)),
    ("Thac si",          dict(tiers=["B", "C", "unranked"],
                              fee=["free", "lt300", "unknown"], anywhere=False)),
    ("SV yeu - hoc bong", dict(tiers=None, fee=["free", "lt300", "unknown"],
                               anywhere=False, scholarship=True)),
    ("Ky su industry",   dict(tiers=["A*", "A", "B"], fee=None, anywhere=True)),
]


def gen_personas(n=50):
    personas = []
    countries = list(COUNTRY_REGION)
    for i in range(n):
        country = random.choice(countries)
        role, crit = random.choices(
            ROLE_DEFS, weights=[2, 2, 3, 2, 3, 1])[0]
        kw = random.choice(KEYWORDS) if not crit.get("scholarship") else ""
        personas.append(dict(
            id=i + 1, role=role, country=country,
            region=COUNTRY_REGION[country], kw=kw, **crit))
    return personas


def completeness(c):
    score = 0.0
    if c.best_deadline:
        score += 0.35
    if c.link:
        score += 0.20
    if c.country:
        score += 0.15
    if c.date_text or c.event_start:
        score += 0.15
    if fee_category(c) != "unknown" or student_support(c):
        score += 0.15
    elif c.source in ("university", "manual"):
        score += 0.10  # UI hien goi y "su kien truong DH - thuong free/re"
    return score


def evaluate(p):
    regions = None if p.get("anywhere") else [p["region"]]
    if regions:
        regions = regions + ["Online"]  # nguoi loc theo khu vuc deu chap nhan online
    base = dict(regions=regions, tiers=p.get("tiers"), fee_cats=p.get("fee"),
                topic=p["kw"], max_days_left=180, min_days_left=0,
                hide_predatory=True)
    if p.get("scholarship"):
        base["student_friendly"] = True
        base["fee_cats"] = None  # bo loc SV da lo phan phi
        opts = filter_confs(CONFS, **base)
        ideal = opts
        top = sort_confs(opts, mode="easy")[:5]
    elif p["role"] == "Thac si":
        # Thac si "vua tam" = de tham gia (easy mode), khong phai top-tier
        opts = filter_confs(CONFS, **base)
        ideal = [c for c in opts if recommend_score(c, mode="easy") >= 45]
        top = sort_confs(opts, mode="easy")[:5]
    else:
        opts = filter_confs(CONFS, **base)
        ideal = [c for c in opts if recommend_score(c) >= 40]
        top = sort_confs(opts, mode="recommend")[:5]

    # Hanh vi thuc te: it ket qua -> user noi bo loc (bo tu khoa / mo Online)
    # nho empty-state + chip goi y cua tool; tinh them no luc = -0.1
    effort_penalty = 0.0
    if len(ideal) < 2 and p["kw"]:
        base2 = {**base, "topic": ""}
        opts2 = filter_confs(CONFS, **base2)
        if p["role"] == "Thac si":
            ideal2 = [c for c in opts2 if recommend_score(c, mode="easy") >= 45]
            top2 = sort_confs(opts2, mode="easy")[:5]
        else:
            ideal2 = [c for c in opts2 if recommend_score(c) >= 40]
            top2 = sort_confs(opts2, mode="recommend")[:5]
        if len(ideal2) > len(ideal):
            ideal, top, effort_penalty = ideal2, top2, 0.1

    # Buoc thich nghi 2: local van trong -> mo rong khu vuc (them -0.1)
    if len(ideal) < 2 and regions and not p.get("scholarship"):
        base3 = {**base, "regions": None, "topic": ""}
        opts3 = filter_confs(CONFS, **base3)
        if p["role"] == "Thac si":
            ideal3 = [c for c in opts3 if recommend_score(c, mode="easy") >= 45]
            top3 = sort_confs(opts3, mode="easy")[:5]
        else:
            ideal3 = [c for c in opts3 if recommend_score(c) >= 40]
            top3 = sort_confs(opts3, mode="recommend")[:5]
        if len(ideal3) > len(ideal):
            ideal, top = ideal3, top3
            effort_penalty += 0.1

    found = min(1.0, len(ideal) / 3.0)
    comp = (sum(completeness(c) for c in top) / len(top)) if top else 0.0
    sat = 0.5 * found + 0.3 * comp + 0.2 * UX_BASE - effort_penalty

    complaint = ""
    if found < 0.67:
        if p.get("scholarship"):
            complaint = "thieu conf re/ho-tro-SV o " + p["country"]
        elif p["kw"] and len(filter_confs(CONFS, **{**base, "topic": ""})) >= 5:
            complaint = "tu khoa '{}' it ket qua".format(p["kw"])
        else:
            complaint = "thieu conf khop tieu chi"
    elif comp < 0.6:
        complaint = "ket qua thieu thong tin (phi/ngay)"
    return sat, found, comp, complaint


personas = gen_personas()
rows = []
for p in personas:
    sat, found, comp, complaint = evaluate(p)
    rows.append(dict(p=p, sat=sat, found=found, comp=comp, complaint=complaint))

print("=" * 78)
print("ROUND {} - cohort ngau nhien 50 user (DB: {} conf)".format(ROUND, len(CONFS)))
print("=" * 78)
groups = {}
for r in rows:
    groups.setdefault(r["p"]["role"], []).append(r)
print("{:<22} {:>3} {:>8} {:>8} {:>8} {:>6}".format(
    "NHOM", "N", "found", "complete", "satisf.", "FAIL"))
worst_group = 1.0
for role, rs in sorted(groups.items()):
    f = sum(r["found"] for r in rs) / len(rs)
    c = sum(r["comp"] for r in rs) / len(rs)
    s = sum(r["sat"] for r in rs) / len(rs)
    fail = sum(1 for r in rs if r["sat"] < 0.4)
    worst_group = min(worst_group, s)
    print("{:<22} {:>3} {:>7.0%} {:>8.0%} {:>8.0%} {:>6}".format(
        role, len(rs), f, c, s, fail))

avg = sum(r["sat"] for r in rows) / len(rows)
fails = sum(1 for r in rows if r["sat"] < 0.4)
print("-" * 78)
print("TB toan cuc: {:.0%} | nhom thap nhat: {:.0%} | FAIL: {}".format(
    avg, worst_group, fails))
verdict = avg >= 0.85 and worst_group >= 0.75 and fails == 0
print("KET LUAN: {}".format("✨ TUYET VOI - dung loop" if verdict
                            else "CHUA DAT - can fix tiep"))
print("\nComplaint pho bien:")
for c, n in Counter(r["complaint"] for r in rows if r["complaint"]).most_common(6):
    print("  {:>2}x  {}".format(n, c))
