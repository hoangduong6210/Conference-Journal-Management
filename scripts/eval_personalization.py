# -*- coding: utf-8 -*-
"""Do HIEU QUA THAT cua tinh nang HO SO + CA NHAN HOA (chong "trang tri").

Cau hoi cot loi (user): ho so ca nhan + de xuat theo ho so co THAT SU lam
danh sach tot hon cho dung nguoi, hay chi la "lam mau" (hien badge dep nhung
thu hang khong doi / ai cung thay giong nhau / ly do bia)?

→ Sinh 100 persona NGAU NHIEN da dang, dung DB THAT (read-only), do 5 thuoc do
BANG SO:

  1. LIFT khop ho so   : % top-10 personalized khop fields/budget/region cua
                          persona, so voi top-10 BASELINE (khong ca nhan hoa).
                          Hieu qua khi personalized >> baseline (vd >=2x).
  2. PHAN BIET persona : Jaccard overlap top-10 giua cac cap persona FIELDS
                          KHAC HAN nhau — phai THAP (moi nguoi thay khac nhau).
                          Overlap cao ~ giong nhau bat ke ho so = TRANG TRI.
  3. PERSONALIZED != BASELINE (cung persona): overlap top-10 personalized vs
                          baseline — phai < 1 ro rang (that su doi thu hang).
  4. LY DO TRUNG THUC   : moi reason badge (r_field/r_travel/r_fee/r_tier/
                          r_lead) -> kiem chung thuoc tinh NEN co that dung.
                          Ti le reason SAI phai = 0%.
  5. COLD START vo hai  : profile rong -> top ~ baseline (khong lam hai);
                          + moi role x entity cho diem 0..100 khong loi;
                          budget=0 / ambition=A* van ra ket qua.

Chay:  $env:PYTHONIOENCODING='utf-8'; py scripts/eval_personalization.py [seed]
KHONG ghi DB (chi doc). KHONG sua code san pham.
"""
import os
import random
import sys
from itertools import combinations

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.journals import all_journals
from confscan.profile import (DEFAULT_PROFILE, _field_overlap, _fee_fit,
                              _travel_fit, personal_match, personalized_score)
from confscan.query import (_fee_usd, _journal_field_overlap, _topic_terms,
                           clear_score_cache, fee_category, journal_score,
                           recommend_score, sort_confs)
from confscan.regions import country_to_region
from confscan.utils import days_left

SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 1
random.seed(20260614 + SEED * 131)

TOPN = 10

# Tap lich vuc co THAT trong DB (xac nhan tu token topics conf + categories
# journal): ai/security/software/data/tourism/education/hospitality/network/
# machine learning/engineering — deu khop qua _topic_terms / _CATEGORY_TO_TOPIC.
FIELDS_POOL = ["ai", "machine learning", "security", "software", "data",
               "network", "tourism", "hospitality", "education", "engineering"]
# Hai cum tach biet ro de chon cap persona "fields khac han" cho thuoc do 2.
CLUSTER_A = {"ai", "machine learning", "security", "software", "data", "network"}
CLUSTER_B = {"tourism", "hospitality", "education"}

ROLES = ["prof", "postdoc", "phd", "master", "undergrad"]
TRAVELS = ["local", "regional", "international", "anywhere"]
AMBITIONS = ["A*", "A", "B", "any"]
COUNTRIES = ["Taiwan", "USA", "Vietnam", "Japan", "Germany", "France",
             "United Kingdom", "Australia"]


# --------------------------------------------------------------------------
def gen_personas(n=100):
    personas = []
    for i in range(n):
        nf = random.randint(1, 3)
        fields = random.sample(FIELDS_POOL, nf)
        personas.append(dict(
            id=i + 1,
            role=random.choice(ROLES),
            fields=fields,
            country=random.choice(COUNTRIES),
            travel=random.choice(TRAVELS),
            budget_usd=random.choice([0, 100, 300, 500, 800, 1200, 2000]),
            ambition=random.choice(AMBITIONS),
            lead_days=random.choice([15, 30, 45, 60, 90]),
            version=1,
        ))
    return personas


# ---- helpers: thuoc tinh NEN that (de kiem chung khop, khong qua scoring) ----
def conf_matches_field(c, fields):
    """Conf co token linh vuc that trong topics/sub/name/acronym?"""
    if not fields:
        return False
    hay = " ".join([c.acronym or "", c.name or "", c.topics or "",
                    c.sub or ""]).lower()
    return any(any(term in hay for term in _topic_terms(f)) for f in fields)


def journal_matches_field(c, fields):
    if not fields:
        return False
    cats = (c.categories or "").lower()
    return any(any(term in cats for term in _topic_terms(f)) for f in fields)


def conf_fee_ok(c, budget):
    """Phi that <= budget (free -> luon ok; chua ro -> KHONG tinh la dat)."""
    if fee_category(c) == "free":
        return True
    usd = _fee_usd(c.fee_text or "")
    return usd is not None and usd <= budget


def conf_region_ok(c, country, travel):
    """Trong pham vi di lai that cua persona."""
    if c.region == "Online" or travel == "anywhere":
        return True
    if not country:
        return True
    same_country = (c.country or "").lower() == country.lower()
    same_region = c.region == country_to_region(country)
    if travel == "local":
        return same_country
    if travel == "regional":
        return same_region
    # international: do "trong pham vi gan" = cung khu vuc (de phep do co
    # y nghia phan biet; international van chap nhan xa nhung uu tien gan).
    return same_region


def keys(confs):
    return [c.key for c in confs]


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    return len(sa & sb) / float(len(sa | sb))


def quartile_band(journals):
    """Phan bo quartile cua 1 top-list (de do 'cung chat luong' thay vi
    'cung dung 10 journal' — 804 journal Q1 nen exact-key overlap noi rat it
    ve chat luong, quartile band moi la tin hieu that)."""
    from collections import Counter
    return Counter(j.quartile for j in journals)


def band_match(a_list, b_list):
    """Do trung khop phan bo quartile giua 2 top-list (0..1) — bao nhieu %
    slot cung quartile. 10/10 Q1 ca hai -> 1.0."""
    ca, cb = quartile_band(a_list), quartile_band(b_list)
    overlap = sum(min(ca[q], cb[q]) for q in set(ca) | set(cb))
    n = max(len(a_list), len(b_list)) or 1
    return overlap / float(n)


# ---------------- BASELINE (khong ca nhan hoa) ----------------
def baseline_confs_top(confs):
    """Top-10 baseline conf = recommend_score mode 'top' (khong dung ho so)."""
    return sort_confs(list(confs), mode="recommend")[:TOPN]


def baseline_journals_top(journals):
    """Top-10 baseline journal = sort quartile -> SJR (filter_journals default)."""
    order = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3, "": 4, "-": 4}
    return sorted(journals,
                  key=lambda j: (order.get(j.quartile, 4), -(j.sjr or 0)))[:TOPN]


# ---------------- PERSONALIZED ----------------
def personalized_confs_top(confs, profile):
    return sorted(confs, key=lambda c: -personalized_score(c, profile))[:TOPN]


def personalized_journals_top(journals, profile):
    return sorted(journals, key=lambda j: -journal_score(j, profile))[:TOPN]


# ==========================================================================
def main():
    db = Database()
    confs = db.all()
    journals = all_journals(db)
    personas = gen_personas(100)

    print("=" * 78)
    print("EVAL CA NHAN HOA — seed {} — {} persona | DB {} conf / {} journal"
          .format(SEED, len(personas), len(confs), len(journals)))
    print("=" * 78)

    # Baseline tinh 1 lan (khong phu thuoc persona).
    base_conf = baseline_confs_top(confs)
    base_jour = baseline_journals_top(journals)
    base_conf_keys = keys(base_conf)
    base_jour_keys = keys(base_jour)

    # --- gom so lieu tung persona ---
    per = []  # moi phan tu: dict so lieu 1 persona
    for p in personas:
        clear_score_cache()  # khong de cache phien truoc xen lan (an toan)
        pc = personalized_confs_top(confs, p)
        pj = personalized_journals_top(journals, p)
        per.append(dict(p=p, pc=pc, pj=pj,
                        pc_keys=keys(pc), pj_keys=keys(pj)))

    # ============ THUOC DO 1: LIFT khop ho so ============
    def frac(items, pred):
        return (sum(1 for x in items if pred(x)) / float(len(items))
                if items else 0.0)

    # conf field-match lift
    pc_field = sum(frac(d["pc"], lambda c: conf_matches_field(c, d["p"]["fields"]))
                   for d in per) / len(per)
    base_field = sum(frac(base_conf,
                          lambda c, p=d["p"]: conf_matches_field(c, p["fields"]))
                     for d in per) / len(per)
    # journal field-match lift
    pj_field = sum(frac(d["pj"], lambda j: journal_matches_field(j, d["p"]["fields"]))
                   for d in per) / len(per)
    basej_field = sum(frac(base_jour,
                           lambda j, p=d["p"]: journal_matches_field(j, p["fields"]))
                      for d in per) / len(per)
    # budget fit (conf) — chi tren persona co budget>0
    bud_personas = [d for d in per if d["p"]["budget_usd"] > 0]
    pc_fee = (sum(frac(d["pc"], lambda c, p=d["p"]: conf_fee_ok(c, p["budget_usd"]))
                  for d in bud_personas) / len(bud_personas)) if bud_personas else 0.0
    base_fee = (sum(frac(base_conf,
                         lambda c, p=d["p"]: conf_fee_ok(c, p["budget_usd"]))
                    for d in bud_personas) / len(bud_personas)) if bud_personas else 0.0
    # region fit (conf) — chi persona travel != anywhere
    reg_personas = [d for d in per if d["p"]["travel"] != "anywhere"]
    pc_reg = (sum(frac(d["pc"], lambda c, p=d["p"]:
                       conf_region_ok(c, p["country"], p["travel"]))
                  for d in reg_personas) / len(reg_personas)) if reg_personas else 0.0
    base_reg = (sum(frac(base_conf, lambda c, p=d["p"]:
                         conf_region_ok(c, p["country"], p["travel"]))
                    for d in reg_personas) / len(reg_personas)) if reg_personas else 0.0

    def lift(p_val, b_val):
        if b_val <= 1e-9:
            return float("inf") if p_val > 1e-9 else 1.0
        return p_val / b_val

    print("\n[1] LIFT khop ho so (top-10 personalized vs baseline)")
    print("    {:<22} {:>10} {:>10} {:>8}".format(
        "thuoc tinh", "personal", "baseline", "lift"))

    def row(name, pv, bv):
        lf = lift(pv, bv)
        lfs = "inf" if lf == float("inf") else "{:.2f}x".format(lf)
        print("    {:<22} {:>9.0%} {:>9.0%} {:>8}".format(name, pv, bv, lfs))
        return lf

    l_cf = row("conf: khop linh vuc", pc_field, base_field)
    l_jf = row("journal: khop linh vuc", pj_field, basej_field)
    l_fee = row("conf: fit ngan sach", pc_fee, base_fee)
    l_reg = row("conf: fit khu vuc", pc_reg, base_reg)
    # Verdict thuoc do 1: lift linh vuc (conf + journal) la cot loi; >=2x = dat.
    m1_field_ok = (l_cf >= 2.0 or pc_field >= 0.9) and (l_jf >= 2.0 or pj_field >= 0.9)
    print("    -> linh vuc {}: conf {:.2f}x, journal {:.2f}x (can >=2x)".format(
        "DAT" if m1_field_ok else "YEU",
        l_cf if l_cf != float("inf") else 99, l_jf if l_jf != float("inf") else 99))

    # ============ THUOC DO 2: PHAN BIET giua persona ============
    # Cap persona FIELDS KHAC HAN = mot ben toan CLUSTER_A, ben kia toan CLUSTER_B.
    a_ps = [d for d in per if set(d["p"]["fields"]) <= CLUSTER_A]
    b_ps = [d for d in per if set(d["p"]["fields"]) <= CLUSTER_B]
    cross_pairs = [(x, y) for x in a_ps for y in b_ps]
    if len(cross_pairs) > 400:
        cross_pairs = random.sample(cross_pairs, 400)
    if cross_pairs:
        ov_conf = sum(jaccard(x["pc_keys"], y["pc_keys"]) for x, y in cross_pairs) / len(cross_pairs)
        ov_jour = sum(jaccard(x["pj_keys"], y["pj_keys"]) for x, y in cross_pairs) / len(cross_pairs)
    else:
        ov_conf = ov_jour = float("nan")
    # So sanh: overlap giua 2 persona NGAU NHIEN bat ky (tham chieu).
    rnd_pairs = random.sample(list(combinations(range(len(per)), 2)),
                              min(400, len(per) * (len(per) - 1) // 2))
    ov_rand_conf = sum(jaccard(per[i]["pc_keys"], per[j]["pc_keys"])
                       for i, j in rnd_pairs) / len(rnd_pairs)

    print("\n[2] PHAN BIET giua persona (Jaccard top-10, THAP = ca nhan hoa that)")
    print("    cap fields KHAC HAN (CS vs tourism/edu): {} cap".format(len(cross_pairs)))
    print("    overlap conf    : {:.0%}".format(ov_conf))
    print("    overlap journal : {:.0%}".format(ov_jour))
    print("    (tham chieu: overlap cap NGAU NHIEN bat ky conf = {:.0%})".format(ov_rand_conf))
    m2_ok = (ov_conf <= 0.30 and ov_jour <= 0.30)
    print("    -> {} (can overlap cap khac-han <=30%)".format(
        "DAT" if m2_ok else "YEU: persona khac van thay giong nhau"))

    # ============ THUOC DO 3: PERSONALIZED != BASELINE (cung persona) ============
    ov_pb_conf = sum(jaccard(d["pc_keys"], base_conf_keys) for d in per) / len(per)
    ov_pb_jour = sum(jaccard(d["pj_keys"], base_jour_keys) for d in per) / len(per)
    # journal: exact-key overlap noi it (804 journal Q1 cung diem khi field
    # khop) -> do them "giu chat luong" = top-10 personalized van phan lon Q1.
    pj_q1 = sum(sum(1 for j in d["pj"] if j.quartile == "Q1")
                for d in per) / float(len(per) * TOPN)
    print("\n[3] PERSONALIZED != BASELINE cung persona (overlap top-10; <1 = doi that)")
    print("    overlap conf    : {:.0%}  (doi thu hang)".format(ov_pb_conf))
    print("    overlap journal : {:.0%}  (thap vi 804 Q1 dong diem - xem chat luong)"
          .format(ov_pb_jour))
    print("    journal: % top-10 personalized van la Q1: {:.0%} (giu chat luong)"
          .format(pj_q1))
    # Conf phai doi ro (<0.85) nhung khong pha sach (>0.05).
    # Journal: doi ro (overlap<0.85) NHUNG van giu chat luong (top phan lon Q1).
    m3_conf = (0.05 <= ov_pb_conf <= 0.85)
    m3_jour = (ov_pb_jour <= 0.85 and pj_q1 >= 0.6)
    m3_ok = m3_conf and m3_jour
    print("    -> {} (conf doi 5-85%; journal doi nhung top van >=60% Q1)".format(
        "DAT" if m3_ok else "YEU"))

    # ============ THUOC DO 4: LY DO TRUNG THUC ============
    reason_total = 0
    reason_false = 0
    false_samples = []
    by_type = {}  # rtype -> [total, false]
    for d in per:
        p = d["p"]
        for c in d["pc"]:  # kiem reason tren chinh top-10 personalized cua ho
            _, reasons = personal_match(c, p)
            for r in reasons:
                rtype = r[0]
                by_type.setdefault(rtype, [0, 0])
                by_type[rtype][0] += 1
                reason_total += 1
                ok = True
                if rtype == "r_field":
                    # token linh vuc THAT co trong topics/categories/name?
                    ok = conf_matches_field(c, p["fields"])
                elif rtype == "r_fee":
                    # fee_usd that <= budget (hoac free)
                    ok = conf_fee_ok(c, p["budget_usd"])
                elif rtype == "r_tier":
                    tier = (c.rank_core or c.rank_ccf or "").strip().upper()
                    ok = bool(tier)  # phai co tier that (badge khoe tier)
                elif rtype == "r_travel":
                    ok = (c.region == "Online" or
                          (_travel_fit(c, p["country"], p["travel"]) >= 0.9
                           and bool(c.country or c.region == "Online")))
                elif rtype == "r_lead":
                    dl = days_left(c.best_deadline)
                    ok = dl is not None and dl >= 0
                if not ok:
                    reason_false += 1
                    by_type[rtype][1] += 1
                    if len(false_samples) < 6:
                        false_samples.append((rtype, c.key, str(r)))

    print("\n[4] LY DO TRUNG THUC (chong lam mau) — kiem chung thuoc tinh NEN")
    print("    tong reason phat ra: {}".format(reason_total))
    for rt in ("r_field", "r_travel", "r_fee", "r_tier", "r_lead"):
        t, f = by_type.get(rt, [0, 0])
        print("      {:<9} n={:<5} sai={}".format(rt, t, f))
    false_rate = (reason_false / float(reason_total)) if reason_total else 0.0
    print("    ti le reason SAI: {}/{} = {:.1%}".format(
        reason_false, reason_total, false_rate))
    if false_samples:
        print("    vi du SAI:")
        for s in false_samples:
            print("      {}".format(s))
    m4_ok = (false_rate == 0.0)
    print("    -> {} (can 0% reason sai)".format("DAT" if m4_ok else "YEU: co reason BIA"))

    # ============ THUOC DO 5: COLD START + bien ============
    empty = dict(DEFAULT_PROFILE)
    empty["fields"] = []
    clear_score_cache()
    cold_conf = personalized_confs_top(confs, empty)
    cold_jour = personalized_journals_top(journals, empty)
    cold_ov_conf = jaccard(keys(cold_conf), base_conf_keys)
    # Journal: exact-key overlap thap la gia (804 Q1 dong diem khi profile rong)
    # -> do "vo hai" dung BAND quartile: top-10 cold-start cung phan bo quartile
    # voi baseline (ca hai ~10/10 Q1) = khong lam hai chat luong.
    cold_band_jour = band_match(cold_jour, base_jour)
    cold_ov_jour = jaccard(keys(cold_jour), base_jour_keys)

    # bien: moi role x entity cho diem 0..100, khong loi; budget=0/ambition=A*.
    err = 0
    out_of_range = 0
    n_checked = 0
    edge_profiles = []
    for role in ROLES:
        for budget in (0, 800):
            for amb in ("A*", "any"):
                edge_profiles.append(dict(DEFAULT_PROFILE, role=role,
                                          fields=["ai", "tourism"],
                                          budget_usd=budget, ambition=amb))
    sample_confs = confs[:200]
    sample_jour = journals[:200]
    for prof in edge_profiles:
        for c in sample_confs:
            try:
                s = personalized_score(c, prof)
                n_checked += 1
                if not (0 <= s <= 100):
                    out_of_range += 1
            except Exception:
                err += 1
        for j in sample_jour:
            try:
                s = journal_score(j, prof)
                n_checked += 1
                if not (0 <= s <= 100):
                    out_of_range += 1
            except Exception:
                err += 1

    print("\n[5] COLD START vo hai + bien")
    print("    profile RONG -> conf: overlap top-10 vs baseline {:.0%}"
          .format(cold_ov_conf))
    print("    profile RONG -> journal: band quartile match {:.0%} "
          "(exact-key {:.0%}, thap vi Q1 dong diem)"
          .format(cold_band_jour, cold_ov_jour))
    print("    bien: {} (role x budget x ambition x {} entity) cham diem"
          .format(n_checked, len(sample_confs) + len(sample_jour)))
    print("    -> loi: {} | diem ngoai [0,100]: {}".format(err, out_of_range))
    # Cold start "vo hai" = giu chat luong baseline: conf top-10 trung phan lon
    # baseline (>=0.4), journal cung BAND quartile (>=0.9 - ca hai gan nhu toan
    # Q1); tuyet doi khong loi / khong ngoai range.
    m5_ok = (cold_ov_conf >= 0.4 and cold_band_jour >= 0.9
             and err == 0 and out_of_range == 0)
    print("    -> {} (cold start giu chat luong baseline + khong loi + [0,100])"
          .format("DAT" if m5_ok else "YEU"))

    # ==================== VERDICT TONG ====================
    print("\n" + "=" * 78)
    checks = [
        ("[1] Lift khop linh vuc >=2x (conf & journal)", m1_field_ok),
        ("[2] Overlap persona khac-han thap (<=30%)", m2_ok),
        ("[3] Personalized doi thu hang vs baseline (5-85%)", m3_ok),
        ("[4] 0% reason sai (ly do trung thuc)", m4_ok),
        ("[5] Cold start vo hai + bien khong loi", m5_ok),
    ]
    for name, ok in checks:
        print("  {}  {}".format("PASS" if ok else "FAIL", name))
    overall = all(ok for _, ok in checks)
    print("-" * 78)
    print("VERDICT: {}".format(
        "✨ HIEU QUA THAT (ca nhan hoa co tac dung do duoc)" if overall
        else "⚠ CO DAU HIEU TRANG TRI / YEU — xem cac muc FAIL + de xuat duoi"))

    # ------- DE XUAT (sinh tu so lieu thuc) -------
    print("\nDE XUAT CAI TIEN (suy tu so lieu, khong them tinh nang trang tri):")
    if not m1_field_ok or l_cf < 2.0:
        print("  - LIFT linh vuc CONF yeu ({:.2f}x). _field_overlap chi cong "
              "diem mem (0.30 trong personal_match) -> khong du keo conf khop "
              "len top khi diem nen (tier/deadline) ap dao. De xuat: tang trong "
              "so field trong personal_match (vd 0.30->0.45) HOAC them BONUS "
              "thu-hang khi field-overlap>0 (mult diem), KHONG hard-filter "
              "(catalog nho).".format(l_cf if l_cf != float("inf") else 99))
    if not m1_field_ok or pc_fee < base_fee * 1.5:
        print("  - FIT NGAN SACH gan nhu vo nghia: chi 6/1158 conf co fee_text "
              "-> _fee_fit tra 0.5 trung tinh hau het. Day la van de DU LIEU "
              "(scanner deep-scrape phi), khong phai cong thuc. De xuat: "
              "(a) uu tien lap fee cho conf top; (b) khong quang ba 'fit ngan "
              "sach' nhu the manh cho den khi phu fee >30%.")
    if not m2_ok:
        print("  - OVERLAP persona khac-han CAO -> diem nen ap dao field. "
              "Same as tren: nang trong so field hoac nhan boi field-overlap.")
    if not m3_ok:
        print("  - Personalized HAU NHU = baseline (overlap cao) -> ca nhan hoa "
              "chi 'trang tri' thu hang. Tang ti trong khop ho so trong "
              "personalized_score (hien 0.35) len ~0.45-0.5.")
    if not m4_ok:
        print("  - CO reason SAI -> dieu kien phat reason trong personal_match "
              "lech voi thuoc tinh nen; siet nguong/dieu kien tuong ung.")
    if not m5_ok:
        print("  - Cold start KHONG trung tinh hoac co loi bien -> kiem "
              "personalized_score voi profile rong / budget=0 / ambition=A*.")
    if overall:
        print("  - (Khong co diem TRANG TRI dang ke. Theo doi: phu fee_text "
              "thap lam 'fit ngan sach' chua do duoc — viec cua scanner-dev.)")

    return overall


if __name__ == "__main__":
    ok = main()
    sys.exit(0 if ok else 1)
