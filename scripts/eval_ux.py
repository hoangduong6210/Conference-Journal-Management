# -*- coding: utf-8 -*-
"""Loop danh gia UI/UX: mo phong hanh trinh nguoi dung that qua AppTest.

Moi vong: ngon ngu + gia tri bo loc NGAU NHIEN. Cham 100 diem:
  J1 (5)  Mo app: khong loi, < nguong thoi gian, co title + tab
  J2 (5)  Loc: chon khu vuc/tier -> co so ket qua + chip tom tat + badge
  J3 (15) Persist: tuong tac tiep -> bo loc KHONG mat (bug kinh dien da fix)
  J4 (15) Theo doi tu basket: nut hoat dong, DB doi, co toast phan hoi
  J5 (10) Empty state: tu khoa vo nghia -> huong dan + nut thoat
  J6 (10) Hidden-match: tim conf het han -> canh bao + nut hien
  J9 (10) Che do Journal (Sprint 4 — hop nhat, tab Journal rieng DA GO):
          ss.entity="journal" -> render khong loi; Tong quan hien metric
          jr_total = tong journal trong DB + bang journal o Danh sach
          (DB chua co journal -> skip noi dung kem ghi chu, khong fail oan)
  J10 (10) Che do Journal — facet khu vuc DUNG CHUNG (Sprint 4):
          ss.entity="journal" + f_regions=["Asia"] -> so journal hien thi
          khop voi filter_journals(all_journals, regions=["Asia"]) tinh
          doc lap (xac nhan facet khu vuc chung ap dung duoc cho journal)
  J7 (10) i18n: moi key dung trong app ton tai o ca 3 ngon ngu
  J8 (10) Hieu nang: script chay < 6s voi DB hien tai
"TUYET VOI" = >= 90 diem va khong journey nao 0 diem.

Ghi chu cau truc moi (Sprint 4, ui-dev): ss.entity in {"conf","journal"}
lai toan app; widget la st.radio(key="entity_toggle"). Trong AppTest set
at.session_state["entity"]="journal" TRUOC at.run() (DUNG set entity_toggle
bang chuoi — radio set_value loi nhu index cu). Facet khu vuc f_regions dung
CHUNG cho ca 2 entity; facet rieng journal jf_quart/jf_apc/jf_oa.

Chay: py scripts/eval_ux.py <round>
"""
import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from streamlit.testing.v1 import AppTest

from confscan.db import Database
from confscan.i18n import T

ROUND = int(sys.argv[1]) if len(sys.argv) > 1 else 1
random.seed(2000 + ROUND * 31)

LANG = random.choice(["vi", "en", "zh"])
REGION_PICK = random.choice([["Asia"], ["Europe"], ["Asia", "Europe"],
                             ["North America"]])
TIER_PICK = random.choice([["A*", "A"], ["B", "C"], ["unranked"], ["A"]])
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app.py")

scores, notes = {}, []


def note(j, msg):
    notes.append("[{}] {}".format(j, msg))


# ---------------- J1: mo app ----------------
t0 = time.time()
at = AppTest.from_file(APP)
at.run(timeout=180)
load_time = time.time() - t0
j1 = 5
if at.exception:
    j1 = 0
    note("J1", "exception khi mo app: " + str(at.exception[0].value))
if not at.title:
    j1 -= 3
    note("J1", "khong co title")
if not at.tabs:
    j1 -= 2
    note("J1", "khong co tabs")
scores["J1 mo app"] = max(0, j1)

# Doi ngon ngu ngau nhien cho ca phien test
at.sidebar.radio[0].set_value(LANG)
at.run(timeout=120)

# ---------------- J2: loc co phan hoi ----------------
j2 = 5
at.sidebar.multiselect[0].set_value(REGION_PICK)
at.run(timeout=120)
at.sidebar.multiselect[1].set_value(TIER_PICK)
at.run(timeout=120)
if at.exception:
    j2 = 0
    note("J2", "exception khi loc")
else:
    side_md = " ".join(m.value for m in at.sidebar.markdown)
    if not re.search(r"\*\*\d+\s*/\s*\d+", side_md):
        j2 -= 3
        note("J2", "khong thay so ket qua X/Y o sidebar")
    body_md = " ".join(m.value for m in at.markdown)
    if "blue-background" not in body_md:
        j2 -= 2
        note("J2", "khong thay chip tom tat bo loc")
scores["J2 loc + phan hoi"] = max(0, j2)

# Luu y harness: search box khong co key= (mirror pattern), AppTest
# set_value bi roi cach lan do widget identity doi -> set qua session state
# (f_search la key thuong, khong gan widget nen duoc phep gan truc tiep).
def set_search(value):
    at.session_state["f_search"] = value
    at.run(timeout=120)


# ---------------- J3: persist khi tuong tac tiep ----------------
j3 = 15
set_search("a")
if at.session_state["f_regions"] != REGION_PICK:
    j3 = 0
    note("J3", "MAT bo loc khu vuc sau khi go tu khoa!")
if at.session_state["f_tiers"] != TIER_PICK:
    j3 = 0
    note("J3", "MAT bo loc tier!")
set_search("")
scores["J3 giu trang thai"] = j3

# (J4 chay CUOI CUNG: tao AppTest instance thu 2 giua chung lam hong
#  runtime cua instance dau - hai instance chung process)

# ---------------- J5: empty state co huong dan ----------------
j5 = 10
set_search("zzz_khong_ton_tai_xyz")
infos = [i.value for i in at.info]
clear_btn = next((b for b in at.button if (b.key or "").endswith("_clear")), None)
if not infos:
    j5 -= 5
    note("J5", "khong co thong bao khi 0 ket qua")
if clear_btn is None:
    j5 -= 5
    note("J5", "khong co nut xoa bo loc o empty state")
scores["J5 empty state"] = max(0, j5)

# ---------------- J6: hidden-match guidance ----------------
j6 = 10
set_search("NeurIPS")
has_warning = bool(at.warning)
show_btn = next((b for b in at.button if (b.key or "").endswith("_show")), None)
visible = "neurips" in " ".join(m.value for m in at.markdown).lower()
if not (has_warning and show_btn) and not visible:
    j6 = 0
    note("J6", "tim conf het han: khong canh bao bi an, cung khong hien")
elif has_warning and show_btn:
    show_btn.click()
    at.run(timeout=120)
    if at.exception:
        j6 = 0
        note("J6", "bam nut hien ket qua an -> crash")
scores["J6 goi y ket qua an"] = j6

# ---------------- J9: che do Journal (Sprint 4 — hop nhat) ----------------
# Tab Journal RIENG da GO; journal song trong CHINH cac tab Tong quan/Danh
# sach theo ss.entity. Dung CHINH instance `at` (khong tao instance xen ke
# — bai hoc AppTest). Doi entity: set at.session_state["entity"]="journal"
# TRUOC at.run() (DUNG set entity_toggle bang chuoi — radio set_value loi).
# Don sach facet chung (J2 da dat f_regions/f_tiers) de jfiltered = toan bo
# journal -> metric jr_total phai bang journal_count(db). Chiu loi: DB chua
# co journal -> skip noi dung kem ghi chu (van cham render khong exception).
j9 = 10
from confscan.journals import all_journals, filter_journals, journal_count

_jdb = Database()
n_journals = journal_count(_jdb)
at.session_state["entity"] = "journal"
at.session_state["f_search"] = ""
at.session_state["f_regions"] = []
at.session_state["f_countries"] = []
at.session_state["jf_quart"] = []
at.session_state["jf_apc"] = []
at.run(timeout=120)
if at.exception:
    j9 = 0
    note("J9", "exception khi render che do Journal: "
         + str(at.exception[0].value))
elif n_journals == 0:
    note("J9", "DB chua co journal - skip check noi dung che do Journal "
               "(render che do journal van OK, khong tru diem)")
else:
    # (a) Tong quan: metric jr_total = so journal sau loc; khong loc nao ->
    # bang journal_count(db). So sanh str(n) voi tap gia tri metric hien.
    metric_vals = {str(m.value) for m in at.metric}
    if str(n_journals) not in metric_vals:
        j9 -= 5
        note("J9", "khong thay metric tong journal jr_total ({}) o Tong quan; "
             "metric hien: {}".format(n_journals, sorted(metric_vals)))
    # (b) Danh sach che do journal: bang journal phai xuat hien (tieu de
    # journal that nam trong 1 dataframe nao do). So cot >= 8 (bang journal
    # co Title/Quartile/SJR/H-index/Categories/APC/OA/Publisher/Country/Link).
    sample_title = all_journals(_jdb)[0].title
    seen_journal_table = False
    for d in at.dataframe:
        try:
            if sample_title in d.value.to_numpy().astype(str):
                seen_journal_table = True
                break
        except Exception:
            continue
    if not seen_journal_table:
        # fallback: bat ky dataframe nao chua >= 8 cot (bang journal rong cot)
        seen_journal_table = any(
            getattr(d.value, "shape", (0, 0))[1] >= 8 for d in at.dataframe)
    if not seen_journal_table:
        j9 -= 5
        note("J9", "khong thay bang journal o Danh sach che do journal")
scores["J9 che do Journal"] = max(0, j9)

# ---------------- J10: facet khu vuc DUNG CHUNG cho journal -------------
# Sprint 4: f_regions la facet CHUNG, ap dung cho ca conf lan journal qua
# filter_journals(regions=...) (PM da them tham so). Dat entity=journal +
# f_regions=["Asia"] -> so journal hien thi phai khop voi tinh doc lap
# filter_journals(all_journals, regions=["Asia"]) (cac facet khac o default:
# hide_predatory=True). Kiem: metric jr_total = so do VA markdown jr_results
# "{n} / {tong}" o sidebar. Chiu loi: 0 journal Asia -> skip kem ghi chu.
j10 = 10
REGION_J = "Asia"
if n_journals == 0:
    note("J10", "DB chua co journal - skip facet khu vuc journal "
                "(khong fail oan)")
else:
    expected = len(filter_journals(all_journals(_jdb), regions=[REGION_J]))
    at.session_state["entity"] = "journal"
    at.session_state["f_regions"] = [REGION_J]
    at.run(timeout=120)
    if at.exception:
        j10 = 0
        note("J10", "exception khi loc khu vuc journal: "
             + str(at.exception[0].value))
    elif expected == 0:
        note("J10", "DB khong co journal khu vuc {} - skip check ket qua "
                    "loc (facet chung van ap dung khong crash)".format(REGION_J))
    else:
        metric_vals = {str(m.value) for m in at.metric}
        if str(expected) not in metric_vals:
            j10 -= 5
            note("J10", "metric jr_total sau loc khu vuc {} khong = {} (tinh "
                 "doc lap); metric hien: {}".format(
                     REGION_J, expected, sorted(metric_vals)))
        # markdown jr_results o sidebar: "**{n} / {tong} journal**"
        side_md = " ".join(m.value for m in at.sidebar.markdown)
        want = "{} / {}".format(expected, n_journals)
        if want not in side_md:
            j10 -= 5
            note("J10", "khong thay so ket qua journal '{}' o sidebar "
                 "(jr_results)".format(want))
    # tra trang thai ve sach + entity ve conf cho cac journey sau
    at.session_state["f_regions"] = []
    at.session_state["entity"] = "conf"
    at.run(timeout=120)
scores["J10 facet khu vuc journal"] = max(0, j10)

# ---------------- J7: i18n day du ----------------
j7 = 10
src = open(APP, encoding="utf-8").read()
used = set(re.findall(r'_\("([a-z0-9_]+)"\)', src))
missing = []
for lang in ("vi", "en", "zh"):
    for k in used:
        if k not in T[lang]:
            missing.append(lang + ":" + k)
if missing:
    j7 = max(0, 10 - 2 * len(missing))
    note("J7", "thieu key i18n: " + ", ".join(missing[:8]))

# J7b: header cot export — ui-dev dang chuyen export.py COLUMNS sang
# (field, i18n_key) voi key dang "col_*". Check chiu loi: neu export.py
# CHUA tham chieu key col_* nao (chua i18n hoa xong) thi skip kem ghi chu,
# khong tru diem oan.
export_path = os.path.join(ROOT, "confscan", "export.py")
try:
    export_src = open(export_path, encoding="utf-8").read()
except OSError:
    export_src = ""
col_keys = set(re.findall(r"""['"](col_[a-z0-9_]+)['"]""", export_src))
if not col_keys:
    note("J7", "export.py chua dung i18n key col_* (chua i18n hoa cot) "
               "- skip check header cot")
else:
    col_missing = []
    for lang in ("vi", "en", "zh"):
        for k in sorted(col_keys):
            if k not in T[lang]:
                col_missing.append(lang + ":" + k)
    if col_missing:
        j7 = max(0, j7 - 2 * len(col_missing))
        note("J7", "thieu key i18n cot export: " + ", ".join(col_missing[:8]))

# J7c: key render DONG — reasons cua personal_match duoc render qua
# `_(fy_r[0])` nen regex `_("key")` o tren KHONG bat duoc (hop thu @ui-dev
# 2026-06-12). Quet cac key hang trong source: r_* tu confscan/profile.py
# + jr_*/tab_journal* tu app.py (tab Journal, neu ui-dev da them).
# Chiu loi: chi check key THUC SU xuat hien trong source; khong co thi skip.
dyn_keys = set()
profile_path = os.path.join(ROOT, "confscan", "profile.py")
try:
    profile_src = open(profile_path, encoding="utf-8").read()
except OSError:
    profile_src = ""
    note("J7", "khong doc duoc confscan/profile.py - skip check key r_*")
dyn_keys |= set(re.findall(r"""['"](r_[a-z0-9_]+)['"]""", profile_src))
# key tab Journal (Sprint 2) neu ui-dev da them vao app.py
dyn_keys |= set(re.findall(r"""['"](jr_[a-z0-9_]+)['"]""", src))
dyn_keys |= set(re.findall(r"""['"](tab_journal[a-z0-9_]*)['"]""", src))
# Loai WIDGET key (key="jr_reset", key="jr_track_" + ...) — khong phai i18n
widget_keys = set(re.findall(r"""key\s*=\s*['"]([a-z0-9_]+)['"]""", src))
dyn_keys -= widget_keys
# Prefix i18n dong dang _("jr_apc_" + bucket): expand theo key co that
# trong i18n (union 3 ngon ngu) roi bo prefix tho khoi danh sach check
all_i18n = set().union(*(T[lang].keys() for lang in ("vi", "en", "zh")))
for pref in re.findall(r"""_\(\s*['"]([a-z0-9_]+_)['"]\s*\+""",
                       src + profile_src):
    dyn_keys.discard(pref)
    expanded = {k for k in all_i18n if k.startswith(pref)}
    if expanded:
        dyn_keys |= expanded
    else:
        note("J7", "prefix i18n dong '{}' khong co key nao trong i18n".format(
            pref))
dyn_keys = {k for k in dyn_keys if not k.endswith("_")}
if not dyn_keys:
    note("J7", "khong thay key dong r_*/jr_*/tab_journal* trong source - skip")
else:
    dyn_missing = []
    for lang in ("vi", "en", "zh"):
        for k in sorted(dyn_keys):
            if k not in T[lang]:
                dyn_missing.append(lang + ":" + k)
    if dyn_missing:
        j7 = max(0, j7 - 2 * len(dyn_missing))
        note("J7", "thieu key i18n render dong: " + ", ".join(dyn_missing[:8]))
scores["J7 i18n 3 ngon ngu"] = j7

# ---------------- J8: hieu nang ----------------
j8 = 10 if load_time < 6 else (5 if load_time < 10 else 0)
if j8 < 10:
    note("J8", "mo app cham: {:.1f}s".format(load_time))
scores["J8 hieu nang"] = j8

# ---------------- J4 (chay cuoi): theo doi / bo theo doi tu basket --------
j4 = 15
import streamlit as st_mod
st_mod.cache_data.clear()   # cache load_confs song theo process
db = Database()
sample = next((c for c in db.all() if not c.tracked and c.rank_core), None)
if sample is None:
    j4 = 0
    note("J4", "khong co conf de test")
else:
    db.set_tracked(sample.key, True)   # setup: dua vao gio
    try:
        at2 = AppTest.from_file(APP)
        at2.run(timeout=180)
        btn = next((b for b in at2.button if b.key == "bk_un_" + sample.key),
                   None)
        if btn is None:
            j4 -= 7
            note("J4", "khong thay nut bo-theo-doi trong gio cho "
                 + sample.acronym)
        else:
            btn.click()
            at2.run(timeout=120)
            if db.get(sample.key).tracked:
                j4 -= 7
                note("J4", "bam nut nhung DB khong doi")
            if not ("_toast" in at2.session_state or at2.toast):
                j4 -= 4
                note("J4", "khong co toast phan hoi sau hanh dong")
    finally:
        if db.get(sample.key) and db.get(sample.key).tracked:
            db.set_tracked(sample.key, False)   # rollback
scores["J4 theo doi + toast"] = max(0, j4)

# ---------------- Bao cao ----------------
print("=" * 70)
print("UX ROUND {} | lang={} region={} tier={} | load {:.1f}s".format(
    ROUND, LANG, REGION_PICK, TIER_PICK, load_time))
print("=" * 70)
total = 0
zero = False
for k, v in scores.items():
    total += v
    zero = zero or v == 0
    print("  {:<26} {:>3}".format(k, v))
print("-" * 70)
print("TONG: {}/100  ->  {}".format(
    total, "✨ TUYET VOI" if total >= 90 and not zero else "CHUA DAT"))
for n in notes:
    print("  !", n)
