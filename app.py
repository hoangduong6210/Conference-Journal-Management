# -*- coding: utf-8 -*-
"""ConfScan Web Dashboard v4 (Streamlit).

Bo loc faceted chuyen nghiep: dem so tren moi option, quoc gia thu hep theo
khu vuc, bucket phi, badge so bo loc + reset. 4 tab (theme dung menu : cua
Streamlit -> Settings, khong can tab cai dat rieng).

Chay: py -m confscan web
"""
import io
import json
from collections import Counter
from datetime import date

import pandas as pd
import plotly.express as px
import streamlit as st

from confscan.db import Database, DEFAULT_DB
from confscan.export import to_dataframe
from confscan.html_export import build_html
from confscan.i18n import LANGS, t
from confscan.ics_export import basket_to_ics
from confscan.journals import (APC_BUCKETS, QUARTILES, all_journals,
                               apc_category, filter_journals, journal_count,
                               set_journal_tracked)
from confscan.journal_sources import enrich_doaj, scan_scimago
from confscan.profile import (AMBITIONS, DEFAULT_PROFILE, ROLES, TRAVELS,
                              is_profile_filled, load_profile, personal_match,
                              personalized_score, save_profile)
from confscan.query import (FEE_BUCKETS, fee_category, filter_confs,
                            recommend_score, sort_confs)
try:                       # data-qa cung cap (Sprint 6) — import an toan
    from confscan.query import (journal_score, related_journals,
                                related_conferences)
except ImportError:        # ban query.py cu chua co -> no-op/[]
    def journal_score(j, profile):
        return 0

    def related_journals(conf, journals, top=5):
        return []

    def related_conferences(journal, confs, top=5):
        return []
try:                       # data-qa cung cap (Sprint 5) — import an toan
    from confscan.query import clear_score_cache
except ImportError:        # ban query.py cu chua co -> no-op
    def clear_score_cache():
        return None
from confscan.regions import REGION_ORDER
from confscan.scrapers import SCRAPERS
from confscan.service import enrich_one, find_conference, run_scan
from confscan.url_import import build_manual, probe_url
from confscan.urlstate import (DEFAULT_LANG, params_to_state,
                               state_to_params)
from confscan.utils import days_left

st.set_page_config(page_title="ConfScan", page_icon="🎓", layout="wide")

# ---------------------------------------------------------------------------
# Flat-Clean v1 (xuong mau lon 2026-06-14 — BO HAN glass card):
#   container border=True + glass CSS tren stVerticalBlockBorderWrapper auto-sinh
#   LIEN TUC gay khoi long khoi lech kich thuoc/tran noi dung (user phan nan nhieu
#   vong "khoi to hon khoi ngoai / nham nho"). => CHUYEN sang giao dien PHANG-SACH:
#   KHONG con bat ky khung-bao-cum nao; phan cap bang TYPOGRAPHY + SPACING +
#   st.divider() manh. Da bo HET border=True trong app.py (detail panel conf/
#   journal, card "Danh cho ban", item Gio conf/journal, panel Rieng tu).
# Inject MOT LAN sau set_page_config; chi dung data-testid/baseweb/role/kind/aria
#   (KHONG .css-/.st-emotion; re-verify on upgrade).
# THEME-AWARE TUYET DOI: KHONG hardcode mau sang (#fff/#e2e8f0/#0f766e/#0f172a)
#   cho nen/chu; KHONG @media prefers-color-scheme (theo OS, lech voi nut theme
#   menu : cua Streamlit -> loang lo). Moi mau dung var(--*) hoac color-mix theo
#   var. Tinh chinh GIU lai (an toan, khong gay khoi long khoi): metric KPI phang,
#   tab pill, button bo goc, dropdown/popover nen dac (readability), pill badge.
st.markdown("""
<style>
/* ===== Nen PHANG: de nguyen nen theme (var(--background-color)) + 1 tint CUC
   nhe (≤6%) cho do tro — KHONG tao cam giac co "khoi". Theme-aware qua var. ===== */
[data-testid="stAppViewContainer"] {
  background:
    radial-gradient(1200px 820px at 12% -8%,
      color-mix(in srgb, var(--primary-color) 5%, transparent),
      transparent 60%),
    var(--background-color);
  background-attachment: fixed;
}
.main, .stApp, [data-testid="stMainBlockContainer"], [data-testid="stHeader"] {
  background: transparent !important;
}

/* ===== KPI metric PHANG — KHONG vien, KHONG nen kinh. Phan tach bang cot +
   khoang trang. Value to (600), label nho uppercase nhat -> phan cap bang
   typography thay vi hop. ===== */
[data-testid="stMetric"] {
  background: transparent;
  border: none;
  box-shadow: none;
  padding: 4px 0;
}
[data-testid="stMetricValue"] {
  color: var(--text-color);
  font-size: 2rem;
  font-weight: 600;
  line-height: 1.1;
  margin-top: 0.15rem;
}
[data-testid="stMetricLabel"] {
  color: var(--text-color);
  opacity: 0.72;
  font-size: 0.74rem;
  font-weight: 500;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  margin-bottom: 0.1rem;
}
/* Khoang tho giua cac metric: gap ngang giua cac cot KPI (khong dinh nhau). */
[data-testid="stMetric"] {
  padding-right: 0.75rem;
}

/* ===== Sidebar PHANG: de nen native theme (var --secondary-background-color),
   KHONG blur/bo goc/shadow/vien noi (xuong mau: glass sidebar lam moi cum facet
   thanh "khoi"). Chi 1 duong phan tach manh ben phai. ===== */
[data-testid="stSidebar"] > div:first-child {
  background: var(--secondary-background-color);
  border-right: 1px solid color-mix(in srgb, var(--text-color) 10%, transparent);
}
/* Input/select trong sidebar: nen dac de doc ro tren nen sidebar */
[data-testid="stSidebar"] [data-baseweb="input"],
[data-testid="stSidebar"] [data-baseweb="select"] > div,
[data-testid="stSidebar"] [data-testid="stTextInput"] input {
  background: color-mix(in srgb, var(--secondary-background-color) 82%, transparent) !important;
  border-radius: 10px !important;
}
/* Nhan facet sidebar (caption nhom flt_common/flt_entity) cach widget ben duoi,
   khong dinh — them khoang tho doc. */
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {
  margin-top: 0.35rem;
  margin-bottom: 0.1rem;
}

/* ===== Tabs + Buttons (tab pill phang — nen tint nhe, KHONG blur/glass) ===== */
.stTabs [data-baseweb="tab-list"] {
  gap: 4px;
  background: color-mix(in srgb, var(--secondary-background-color) 60%, transparent);
  border-radius: 999px;
  padding: 4px;
}
.stTabs [data-baseweb="tab-list"] button[role="tab"] {
  padding: 6px 16px;
  font-weight: 500;
  border-radius: 999px;
}
.stTabs [data-baseweb="tab-list"] button[role="tab"][aria-selected="true"] {
  color: var(--primary-color);
  background: var(--secondary-background-color);
  box-shadow: 0 1px 3px -1px rgba(0,0,0,0.12);
}
button[kind="primary"] {
  border-radius: 14px;
  font-weight: 600;
}

/* ===== Chip bo loc (markup :blue-background[]) — gian cach, padding ngang du,
   line-height thoang de cac chip khong dinh nhau / dinh title "active_now". */
[data-testid="stMarkdownContainer"] span[style*="background-color"],
[data-testid="stMarkdownContainer"] mark {
  padding: 2px 10px;
  border-radius: 999px;
  margin-right: 4px;
  line-height: 2.1;
  white-space: nowrap;
}

/* ===== Readability overrides — ep SOLID (chong mat chu/bieu do) =====
   st.dataframe render NATIVE: KHONG to chrome (border-radius/overflow/background/
   box-shadow/border) len .stDataFrame. Ly do (xuong mau 2026-06-14): st.dataframe
   ve luoi bang glide-data-grid (canvas/div con rieng) -> border-radius + overflow:
   hidden dat tren .stDataFrame KHONG cat duoc luoi con -> bang rong (nhieu cot)
   tran ra ngoai goc bo. Bang native cua Streamlit von gon, co khung rieng dung
   chuan, khong tran -> de native. */
.stPlotlyChart .js-plotly-plot {
  background: transparent;
}
/* Dropdown/menu/listbox render o body -> KHONG trong suot, KHONG blur */
[data-baseweb="popover"], [data-baseweb="menu"], [role="listbox"] {
  background: var(--secondary-background-color) !important;
  backdrop-filter: none !important;
  -webkit-backdrop-filter: none !important;
  box-shadow: 0 12px 32px -6px rgba(0,0,0,0.30) !important;
}
</style>
""", unsafe_allow_html=True)

TIER_COLORS = {"A*": "#1a5f2a", "A": "#2e7d32", "B": "#f57c00",
               "C": "#757575", "unranked": "#9e9e9e"}
TIER_OPTIONS = ["A*", "A", "B", "C", "unranked"]
# Quartile journal: Q1 xanh dam (tot nhat) -> Q4 xam, khong ro -> xam nhat
QUART_COLORS = {"Q1": "#1a5f2a", "Q2": "#2e7d32", "Q3": "#689f38",
                "Q4": "#757575"}
# Thang mau teal cho ma tran (Plotly premium, chot Grok)
TEAL_SCALE = [[0, "#e0f2fe"], [1, "#0f766e"]]
# Nhan i18n cho APC bucket: liet ke TUONG MINH tung key (khong noi chuoi
# "jr_apc_" + b) de eval_ux J7c quet duoc va xac nhan du 3 ngon ngu.
_APC_LABEL_KEYS = {
    "free": "jr_apc_free", "lt1000": "jr_apc_lt1000",
    "b1000_2000": "jr_apc_b1000_2000", "gt2000": "jr_apc_gt2000",
    "unknown": "jr_apc_unknown",
}
# Chuoi sentinel tu nguon (scanner-dev) KHONG duoc lo ra UI — hien "—" thay vi.
_SENTINELS = ("(not in DOAJ)", "(DOAJ: khong ro APC)", "unranked", "n/a")


def _premium_layout(fig):
    """Ap style Plotly cao cap (Sprint 4) cho moi chart — THEME-AWARE.
    Nen paper+plot TRONG SUOT (an theo nen mesh, khong ep trang lop o dark
    -> het 'cho trang' loang lo); font/grid mau trung tinh doc duoc ca 2 theme.
    KHONG dat template='simple_white' (template do ep paper trang)."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="system-ui, -apple-system, sans-serif",
                  size=11, color="#64748b"),
        margin=dict(l=48, r=16, t=6, b=22),
        hoverlabel=dict(bgcolor="#0f172a", font_color="#f8fafc",
                        bordercolor="#0f766e"),
    )
    fig.update_xaxes(gridcolor="rgba(128,128,128,0.15)", zeroline=False)
    fig.update_yaxes(gridcolor="rgba(128,128,128,0.15)", zeroline=False)
    return fig


def _df_height(n_rows):
    """Chieu cao bang KHIT theo so dong (35px/dong + ~38px header) — tranh
    KHOANG TRONG RONG khi it ket qua (xuong mau 2026-06-13: height=460 co dinh
    tao card lon rong duoi bang). Tran o 12 dong (~458px) de bang dai van cuon
    trong khung, KHONG keo trang vo han."""
    return min(12, max(1, n_rows)) * 35 + 38


def _clean(val):
    """Hien thi sach: field rong/sentinel -> '—' (de-xuat data-qa #1).
    CHI sua lop hien thi, KHONG dong DB. Tra ve chuoi."""
    s = "" if val is None else str(val).strip()
    if not s or s.lower() in _SENTINELS:
        return "—"
    return s

# Khoi tao session_state cho cac widget bo loc (pattern key-only)
_FILTER_DEFAULTS = {
    "f_search": "", "f_regions": [], "f_tiers": [], "f_countries": [],
    "f_fees": [], "f_sources": [], "f_years": [],
    "f_max_days": 365, "f_tracked": False, "f_has_dl": False,
    "f_expired": False, "f_hidepred": True, "f_student": False,
}
# Doc query params DUY NHAT mot lan (quyet dinh PM Sprint 3): chi de mồi
# gia tri ban dau khi key chua ton tai trong session_state (F5/tab moi/
# share link). Cac luot rerun sau key da co -> params khong bao gio ghi
# de thao tac dang lam cua user. Logic decode nam o confscan/urlstate.py
# (module thuan — data-qa unit-test khong can AppTest).
_qp_init = params_to_state(st.query_params)
for k, v in _FILTER_DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = _qp_init.get(k, v)
# Lua chon ngon ngu cung persist qua URL (?lang=en) — muc tieu so 1 cua PM.
# Trong URL/urlstate key la "lang"; trong session_state la "lang_choice"
# (tranh dung do voi bien cuc bo `lang` va la key cua widget radio).
if "lang_choice" not in st.session_state:
    st.session_state["lang_choice"] = _qp_init.get("lang", DEFAULT_LANG)

# Bo loc tab Journal — RIENG voi bo loc conference (journal la thuc the khac).
# Cac widget label tinh dung key= binh thuong; 2 multiselect co so dem dong
# trong nhan option thi theo mirror pattern (khong key) nhu sidebar.
# Sprint 4: facet RIENG journal (search/regions/countries/tracked/hidepred
# nay la facet CHUNG -> dung ss.f_*). Chi quartile/APC/OA la rieng.
_JFILTER_DEFAULTS = {
    "jf_quart": [], "jf_apc": [], "jf_oa": False,
}
for k, v in _JFILTER_DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v

# Entity hop nhat (Sprint 4): "conf" | "journal". segmented_control voi
# label TINH dat dau MAIN AREA dieu khien ket "entity_toggle" -> ss.entity.
# Khoi tao truoc widget; doc tu ?entity= neu co (tuy chon, khong bat buoc).
if "entity" not in st.session_state:
    _qp_ent = st.query_params.get("entity")
    st.session_state["entity"] = (
        _qp_ent if _qp_ent in ("conf", "journal") else "conf")


# Cac ham nay duoc goi qua on_click (chay TRUOC khi widget render lai),
# vi ghi session_state cua widget sau khi no da ve trong cung luot se bi cam.
def reset_filters():
    # Reset CA facet conf lan journal (facet chung f_search/f_regions/
    # f_countries nam trong _FILTER_DEFAULTS; them facet rieng journal).
    for k, v in _FILTER_DEFAULTS.items():
        st.session_state[k] = v
    for k, v in _JFILTER_DEFAULTS.items():
        st.session_state[k] = v


def show_hidden_matches():
    keep = st.session_state.f_search
    reset_filters()
    st.session_state.f_search = keep
    st.session_state.f_expired = True


def set_max_days(n):
    st.session_state.f_max_days = n


def get_db():
    return Database(DEFAULT_DB)


@st.cache_data(ttl=300)
def load_confs():
    db = get_db()
    confs = db.all()
    db.close()
    return confs


@st.cache_data(ttl=300)
def load_journals():
    db = get_db()
    try:
        return all_journals(db)
    finally:
        db.close()


def refresh():
    st.cache_data.clear()
    clear_score_cache()   # diem scoring khong cu sau khi DB/profile doi
    # scope="app": refresh() co the duoc goi TU TRONG @st.fragment (panel chi
    # tiet — Sprint 7). st.rerun() mac dinh trong fragment chi rerun FRAGMENT ->
    # badge ⭐ bang/Gio/sidebar count (NGOAI fragment) se KHONG dong bo sau
    # track/untrack/enrich. Ep scope="app" -> rerun TOAN APP (ngoai fragment
    # van la hanh vi mac dinh, an toan). Dong bo tracked/gio khong vo.
    st.rerun(scope="app")


def notify(msg):
    """Toast hien o dau luot chay KE TIEP (goi truoc refresh/rerun)."""
    st.session_state["_toast"] = msg


def tier_of(c):
    tier = c.rank_core or c.rank_ccf or "unranked"
    return tier if tier in TIER_COLORS else "unranked"


# ---- He pill/badge CHUNG (Sprint UI mach lac) -----------------------------
# 1 helper duy nhat cho tier pill / quartile pill / badge mau. Bo goc + co chu
# + padding NHAT QUAN. `color` la mau nen DAC tu chinh (badge tu chua doc duoc
# ca light/dark — pill mau dac + chu trang la ngoai le da duyet tu truoc, KHONG
# phai chrome panel nen khong can var theme). Dung cho moi cho render pill roi.
def pill(label, color):
    return ('<span style="background:{};color:#fff;border-radius:999px;'
            'padding:2px 10px;font-weight:600;font-size:12px;'
            'white-space:nowrap">{}</span>'.format(color, label))


def chip(text):
    """Chip bo loc CHUNG: dung markup Streamlit :blue-background[] (theme-aware
    san) — gom ve 1 cho de chinh dong bo. Escape [] de khong vo markup."""
    return ":blue-background[{}]".format(
        text.replace("[", "(").replace("]", ")"))


def tier_pill(c):
    tr = tier_of(c)
    return pill(tr, TIER_COLORS[tr])


def quartile_pill(j):
    q = j.quartile if j.quartile in QUART_COLORS else ""
    return pill(q or "—", QUART_COLORS.get(q, "#9e9e9e"))


def _japc_disp(j):
    """Text hien thi APC cua journal (dung o tab Gio + che do Journal).
    An sentinel "(not in DOAJ)"/"(DOAJ: khong ro APC)" -> "—" (data-qa #1)."""
    if j.apc_text and j.apc_text.strip().lower() not in _SENTINELS:
        return j.apc_text
    if j.apc_usd is not None:
        return "${:,.0f}".format(j.apc_usd)
    return "—"


def _dblp_caption(c):
    """Chuoi tin cay DBLP cho conference: '📚 {papers} bai · {editions} ky ·
    tu {since}'. CHI hien phan CO du lieu (papers>0 / editions>0 / since
    not None); gia tri -1/0/None nghia la chua ro -> BO QUA (khong hien so am).
    Tra '' khi khong co phan nao -> caller an section."""
    parts = []
    papers = getattr(c, "dblp_papers", None)
    editions = getattr(c, "dblp_editions", None)
    since = getattr(c, "dblp_since", None)
    if papers and papers > 0:
        parts.append(_("dblp_papers").format(papers))
    if editions and editions > 0:
        parts.append(_("dblp_editions").format(editions))
    if since is not None and since > 0:
        parts.append(_("dblp_since").format(since))
    if not parts:
        return ""
    return "📚 " + " · ".join(parts)


if "_toast" in st.session_state:
    st.toast(st.session_state.pop("_toast"))

# Spinner quanh lan load DAU (confs + 2350 journal) hoac sau khi cache bi xoa —
# de khong "do" man trang. Cac rerun sau: load_* hit @st.cache_data -> tuc thi,
# spinner chi nhap nhay khong dang ke. lang da co o ss.lang_choice (init tu URL
# o tren, TRUOC khi widget render) nen tra string dung ngon ngu duoc.
_boot_lang = st.session_state.get("lang_choice") or DEFAULT_LANG
if _boot_lang not in LANGS:
    _boot_lang = DEFAULT_LANG
with st.spinner(t(_boot_lang, "loading_data")):
    confs = load_confs()
db = get_db()


# ---- LAZY-LOAD journal (Sprint 7 — mượt) ----------------------------------
# load_journals() doc + dung 2350 journal — TRUOC day goi MOI rerun ke ca o
# che do conf (lang phi). Gio CHI load khi THUC SU can: che do journal, panel
# chi tiet conf (related_journals 1 dong), tab Gio dem journal tracked. Van
# @st.cache_data nen chi lan dau (hoac sau clear) moi ton; getter memo theo
# luot rerun de nhieu lan goi trong 1 rerun khong lap ca chi phi hit-cache.
# O che do conf binh thuong: KHONG mot ai goi -> KHONG load 2350 journal.
_JOURNALS_CACHE = []


def get_journals():
    """Tra danh sach journal, lazy: chi goi load_journals() khi can.
    Memo per-rerun (reset cung _memo_reset) -> goi nhieu lan trong 1 rerun
    chi tinh 1 lan. Lan dau van qua @st.cache_data (cache TTL=300)."""
    if not _JOURNALS_CACHE:
        _JOURNALS_CACHE.append(load_journals())
    return _JOURNALS_CACHE[0]
prune_stale = db.setting_get("prune_stale_days", 30)
prune_expired = db.setting_get("prune_expired_days", 60)
tracked_confs = [c for c in confs if c.tracked]
profile = load_profile(db)
profile_filled = is_profile_filled(profile)

# ---------------- Doc trang thai bo loc hien tai (truoc khi ve widget) -------
ss = st.session_state


# ---------------- Memo loc THEO LUOT RERUN (Sprint 5 — toi uu mượt) ----------
# Moi rerun, sidebar goi filter_confs/filter_journals ~10 lan (6 facet + count +
# 2 hidden + for-you). Nhieu lan trung HET params (vd filtered_now bi tinh lai;
# 2 hidden-pred goi hide_predatory=False lap o ca sidebar lan tab Tong quan).
# Memo theo CHU KY params (hashable) trong 1 luot rerun -> moi to hop params chi
# quet confs/journals DUNG 1 lan. confs/journals on dinh trong 1 rerun (cache_data
# ttl=300) nen an toan. Dict song muc module -> reset dau moi rerun bang token
# (Streamlit chay lai script tu dau moi luot; ta xoa khi token doi).
_FILTER_MEMO = {}
_FILTER_MEMO_TOKEN = [None]
# Memo dung DataFrame per-rerun (Sprint 7): to_dataframe(filtered, lang) bi goi
# nhieu lan/rerun (bang + export sidebar) tren CUNG filtered -> cache theo chu
# ky (id+len list + lang). Reset dau moi rerun cung _FILTER_MEMO.
_DF_MEMO = {}


def _memo_reset():
    """Xoa memo loc khi vao 1 luot rerun moi (goi 1 lan dau script)."""
    tok = object()
    _FILTER_MEMO_TOKEN[0] = tok
    _FILTER_MEMO.clear()
    del _JOURNALS_CACHE[:]   # lazy journal: reset memo per-rerun (khong giu cross-rerun)
    _DF_MEMO.clear()         # memo dung DataFrame per-rerun (Sprint 7)


def _sig(params):
    """Chu ky hashable tu dict params (list -> tuple) de lam khoa memo."""
    return tuple(sorted(
        (k, tuple(v) if isinstance(v, list) else v) for k, v in params.items()))


def filter_confs_memo(params):
    """filter_confs co memo theo chu ky params trong 1 luot rerun."""
    key = ("c", _sig(params))
    hit = _FILTER_MEMO.get(key)
    if hit is None:
        hit = filter_confs(confs, **params)
        _FILTER_MEMO[key] = hit
    return hit


def filter_journals_memo(params):
    """filter_journals co memo theo chu ky params trong 1 luot rerun."""
    key = ("j", _sig(params))
    hit = _FILTER_MEMO.get(key)
    if hit is None:
        hit = filter_journals(get_journals(), **params)
        _FILTER_MEMO[key] = hit
    return hit


def to_dataframe_memo(rows, lang):
    """to_dataframe co memo theo chu ky (id+len rows + lang) trong 1 luot rerun.
    rows on dinh trong 1 rerun (list filtered/jfiltered re-bind, khong mutate)
    -> (id, len) du phan biet. Tra DataFrame; consumer chi DOC/copy -> an toan.
    Neu cung filtered duoc to_dataframe nhieu noi (bang + export sidebar) thi
    chi dung 1 lan. KHONG doi noi dung hien thi (cung to_dataframe goc)."""
    key = (id(rows), len(rows), lang)
    hit = _DF_MEMO.get(key)
    if hit is None:
        hit = to_dataframe(rows, lang=lang)
        _DF_MEMO[key] = hit
    return hit


_memo_reset()


def _params(**override):
    """Bo tham so filter_confs tu session_state, co the loai tru 1 facet."""
    p = dict(
        regions=ss.f_regions or None,
        countries=ss.f_countries or None,
        tiers=ss.f_tiers or None,
        sources=ss.f_sources or None,
        years=ss.f_years or None,
        fee_cats=ss.f_fees or None,
        topic=ss.f_search,
        max_days_left=ss.f_max_days if ss.f_max_days < 365 else None,
        min_days_left=None if ss.f_expired else 0,
        hide_predatory=ss.f_hidepred,
        tracked_only=ss.f_tracked,
        student_friendly=ss.f_student,
    )
    p.update(override)
    return p


def facet_counts(extractor, exclude_facet):
    """Dem option cho 1 facet, tinh tren tap loc boi MOI facet khac (chuan
    faceted search: khong tu loai minh)."""
    subset = filter_confs_memo(_params(**{exclude_facet: None}))
    return Counter(extractor(c) for c in subset)


# --- Journal: bo loc dung CHUNG facet shared (search/regions/countries) +
# facet rieng quartile/apc/oa. filter_journals da co tham so regions (PM them).
def _jparams(**override):
    p = dict(
        quartiles=ss.jf_quart or None,
        apc_cats=ss.jf_apc or None,
        oa_only=ss.jf_oa,
        regions=ss.f_regions or None,
        countries=ss.f_countries or None,
        search=ss.f_search,
        hide_predatory=ss.f_hidepred,
    )
    p.update(override)
    return p


def jfacet_counts(journals, extractor, exclude_facet):
    """Faceted count cho journal mode (loai tru facet dang dem)."""
    subset = filter_journals_memo(_jparams(**{exclude_facet: None}))
    return Counter(extractor(j) for j in subset)


# ---------------- Sidebar: faceted filter panel ----------------
# QUAN TRONG: khong dung key= cho widget bo loc. Nhan option chua so dem
# thay doi theo bo loc khac -> Streamlit coi la widget MOI va xoa lua chon.
# Pattern: state song o ss.f_* (cua rieng ta), widget duoc moi lai bang
# default=/value= moi luot -> widget co bi tao lai thi lua chon van con.
with st.sidebar:
    # Radio ngon ngu: label/option TINH (khong co so dem dong) nen dung
    # key= truc tiep la an toan VA can thiet — mirror voi index= tu ss
    # lam element id doi theo index (index nam trong hash id cua
    # Streamlit), khien lan doi ngon ngu lien tiep thu 2 bi nuot (da
    # kiem chung AppTest). State ss["lang_choice"] duoc moi tu query
    # params (?lang=...) o khoi init phia tren, TRUOC khi widget render
    # -> hop le va persist qua F5/tab moi. index=None de khong sinh
    # default canh tranh voi session state.
    if ss.lang_choice not in LANGS:
        ss.lang_choice = DEFAULT_LANG
    st.radio("🌐", options=list(LANGS.keys()), index=None,
             key="lang_choice", format_func=lambda k: LANGS[k],
             horizontal=True, label_visibility="collapsed")
    lang = ss.lang_choice or DEFAULT_LANG
    _ = lambda key: t(lang, key)

    ss.f_search = st.text_input(_("search"), value=ss.f_search,
                                placeholder=_("search"),
                                label_visibility="collapsed")

    summary_box = st.container()  # dien ket qua sau khi co du state moi
    is_journal = ss.entity == "journal"

    # ==== NHOM FACET CHUNG (search/khu vuc/quoc gia) — dung cho CA 2 entity,
    # GIU gia tri khi doi entity. Mirror pattern (KHONG key=) vi option label
    # co so dem dong. So dem tinh theo entity dang chon.
    # LUU Y THU TU WIDGET (luoi hoi quy J2/J3 doc theo VI TRI):
    #   conf mode: multiselect[0]=khu vuc, multiselect[1]=tier — KHONG chen
    #   widget khac vao giua. Vi vay o conf mode quoc gia ve NHOM RIENG ben
    #   duoi tier (van la facet chung ve ban chat, chi xep vi tri sau de giu
    #   tier=ms1). Journal mode khong bi rang buoc vi tri -> quoc gia o nhom
    #   chung dung nghia.

    def _region_ms():
        if is_journal:
            region_n = jfacet_counts(get_journals(), lambda j: j.region,
                                     "regions")
        else:
            region_n = facet_counts(lambda c: c.region, "regions")
        ss.f_regions = st.multiselect(
            _("region"), REGION_ORDER,
            default=[r for r in ss.f_regions if r in REGION_ORDER],
            format_func=lambda r: "{} ({})".format(r, region_n.get(r, 0)))

    def _country_ms():
        if is_journal:
            country_n = jfacet_counts(get_journals(),
                                      lambda j: j.country or "?", "countries")
        else:
            country_n = facet_counts(lambda c: c.country or "?", "countries")
        country_opts = [c for c, _n in country_n.most_common()
                        if c and c != "?"]
        for sel in ss.f_countries:       # giu lua chon cu du option bien mat
            if sel not in country_opts:
                country_opts.append(sel)
        ss.f_countries = st.multiselect(
            _("country"), country_opts,
            default=[c for c in ss.f_countries if c in country_opts],
            format_func=lambda x: "{} ({})".format(x, country_n.get(x, 0)))

    st.caption(_("flt_common"))
    _region_ms()
    if is_journal:
        # Journal: quoc gia thuoc nhom chung (khong rang buoc vi tri widget).
        _country_ms()

    st.divider()
    # ==== NHOM FACET RIENG theo entity dang chon ====
    st.caption(_("flt_entity").format(
        _("entity_journal") if is_journal else _("entity_conf")))

    # --- FACET RIENG conference: tier/quoc gia/fee/deadline/student/... ---
    if not is_journal:
        tier_n = facet_counts(tier_of, "tiers")
        ss.f_tiers = st.multiselect(
            _("tier"), TIER_OPTIONS,
            default=[x for x in ss.f_tiers if x in TIER_OPTIONS],
            format_func=lambda x: "{} ({})".format(
                _("unranked") if x == "unranked" else x, tier_n.get(x, 0)))
        # Quoc gia (chung) — o conf mode xep SAU tier de giu tier=ms1 cho
        # luoi J2/J3 doc theo vi tri (mirror pattern giu nguyen).
        _country_ms()

        fee_n = facet_counts(fee_category, "fee_cats")
        ss.f_fees = st.multiselect(
            _("fee_filter"), FEE_BUCKETS,
            default=[b for b in ss.f_fees if b in FEE_BUCKETS],
            format_func=lambda b: "{} ({})".format(
                _("fee_" + b), fee_n.get(b, 0)))
        if ss.f_fees:
            st.caption(_("fee_note"))

        st.write(_("deadline_within"))
        pcols = st.columns(4)
        for col, n in zip(pcols, [30, 60, 90, 180]):
            col.button("{}d".format(n), use_container_width=True,
                       on_click=set_max_days, args=(n,))
        ss.f_max_days = st.slider(_("days_lbl"), 7, 365, value=ss.f_max_days)

        ss.f_student = st.checkbox(_("student_friendly"), value=ss.f_student,
                                   help=_("student_friendly_help"))
        ss.f_tracked = st.checkbox(_("tracked_only"), value=ss.f_tracked)
        ss.f_has_dl = st.checkbox(_("has_deadline"), value=ss.f_has_dl)
        ss.f_expired = st.checkbox(_("show_expired"), value=ss.f_expired)
        ss.f_hidepred = st.checkbox(_("hide_predatory"), value=ss.f_hidepred)

        with st.expander(_("more_filters")):
            src_n = facet_counts(lambda c: c.source, "sources")
            src_opts = sorted(set(SCRAPERS.keys()) | {"manual", "search"})
            ss.f_sources = st.multiselect(
                _("source_facet"), src_opts,
                default=[s for s in ss.f_sources if s in src_opts],
                format_func=lambda s: "{} ({})".format(s, src_n.get(s, 0)))
            year_n = facet_counts(lambda c: c.year, "years")
            year_opts = sorted([y for y in year_n if y], reverse=True)
            for sel in ss.f_years:
                if sel not in year_opts:
                    year_opts.append(sel)
            ss.f_years = st.multiselect(
                _("year_facet"), year_opts,
                default=[y for y in ss.f_years if y in year_opts],
                format_func=lambda y: "{} ({})".format(y, year_n.get(y, 0)))
    else:
        # --- FACET RIENG journal: quartile + APC + OA + tracked + hide pred ---
        quart_n = jfacet_counts(get_journals(), lambda j: j.quartile,
                                "quartiles")
        ss.jf_quart = st.multiselect(
            _("jr_quartile"), QUARTILES,
            default=[q for q in ss.jf_quart if q in QUARTILES],
            format_func=lambda q: "{} ({})".format(q, quart_n.get(q, 0)))
        apc_n = jfacet_counts(get_journals(), apc_category, "apc_cats")
        ss.jf_apc = st.multiselect(
            _("jr_apc"), APC_BUCKETS,
            default=[b for b in ss.jf_apc if b in APC_BUCKETS],
            format_func=lambda b: "{} ({})".format(
                _(_APC_LABEL_KEYS[b]), apc_n.get(b, 0)))
        ss.jf_oa = st.checkbox(_("jr_oa_only"), value=ss.jf_oa)
        ss.f_tracked = st.checkbox(_("tracked_only"), value=ss.f_tracked)
        ss.f_hidepred = st.checkbox(_("jr_hide_pred"), value=ss.f_hidepred)

    # Gio moi state da fresh -> tinh ket qua va dien vao summary_box o tren.
    # filtered_now LUON la conference list; journal mode dung jfiltered_now.
    filtered_now = filter_confs_memo(_params())
    if ss.f_has_dl:
        filtered_now = [c for c in filtered_now if c.best_deadline]
    if is_journal:
        jfiltered_now = filter_journals_memo(_jparams(
            tracked_only=ss.f_tracked))
    else:
        jfiltered_now = []

    # --- So conf/journal bi AN DO MAC DINH (du user chua bat facet nao):
    # het han nop (min_days_left=0 mac dinh) + nghi predatory (hide_predatory
    # mac dinh True). Tinh = (count khi GO rang buoc mac dinh) - (count hien
    # tai), CHI dem phan thuc su bi che boi mac dinh do (giu cac facet khac).
    # Minh bach hoa: user thay 653/1081 ma "0 bo loc" -> caption giai thich.
    # Tra ve list (text, hint|None): hint = goi y bat checkbox de xem lai.
    hidden_notes = []
    if is_journal:
        if ss.f_hidepred:
            base = filter_journals_memo(_jparams(
                tracked_only=ss.f_tracked, hide_predatory=False))
            n = len(base) - len(jfiltered_now)
            if n > 0:
                hidden_notes.append((_("hidden_pred_note").format(n), None))
    else:
        if not ss.f_expired:
            base = filter_confs_memo(_params(min_days_left=None))
            if ss.f_has_dl:
                base = [c for c in base if c.best_deadline]
            n = len(base) - len(filtered_now)
            if n > 0:
                hidden_notes.append((_("hidden_expired").format(n),
                                     _("show_expired")))
        if ss.f_hidepred:
            base = filter_confs_memo(_params(hide_predatory=False))
            if ss.f_has_dl:
                base = [c for c in base if c.best_deadline]
            n = len(base) - len(filtered_now)
            if n > 0:
                hidden_notes.append((_("hidden_pred_note").format(n), None))

    def _render_hidden_notes(target=st):
        """Caption so-an + goi y bat checkbox. target=st (control bar) hoac
        cot sidebar. Chi 1 hint (uu tien checkbox 'Hien het han') de gon."""
        if not hidden_notes:
            return
        target.caption(" · ".join(n[0] for n in hidden_notes))
        for _txt, _hint in hidden_notes:
            if _hint:
                target.caption(_("hidden_hint").format(_hint))
                break

    if is_journal:
        n_active = sum([
            bool(ss.f_search.strip()), bool(ss.f_regions),
            bool(ss.f_countries), bool(ss.jf_quart), bool(ss.jf_apc),
            ss.jf_oa, ss.f_tracked, not ss.f_hidepred,
        ])
        with summary_box:
            # Khoi tom tat PHANG (khong card/cot) — vua chieu rong sidebar:
            # dong count dam -> caption so loc -> caption so-an -> nut full-width
            # xuong dong (KHONG dat trong cot canh count -> nut tran ra ngoai).
            st.markdown(_("jr_results").format(
                len(jfiltered_now), len(get_journals())))
            st.caption(_("active_filters").format(n_active))
            _render_hidden_notes(st)
            st.button(_("reset_all"), use_container_width=True,
                      on_click=reset_filters)
    else:
        n_active = sum([
            bool(ss.f_search.strip()), bool(ss.f_regions), bool(ss.f_tiers),
            bool(ss.f_countries), bool(ss.f_fees), bool(ss.f_sources),
            bool(ss.f_years), ss.f_max_days < 365, ss.f_tracked, ss.f_has_dl,
            ss.f_expired, not ss.f_hidepred, ss.f_student,
        ])
        with summary_box:
            # Khoi tom tat PHANG (khong card/cot) — vua chieu rong sidebar:
            # dong count dam -> caption so loc -> caption so-an -> nut full-width
            # xuong dong (KHONG dat trong cot canh count -> nut tran ra ngoai).
            st.markdown(_("results_count").format(
                len(filtered_now), len(confs)))
            st.caption(_("active_filters").format(n_active))
            _render_hidden_notes(st)
            st.button(_("reset_all"), use_container_width=True,
                      on_click=reset_filters)

    # Ghi nguoc query params (bookmark/persist lang + bo loc). State da
    # fresh sau khi moi widget sidebar gan nguoc o tren. from_dict thay
    # toan bo params -> key ve default tu bien khoi URL; CHI ghi khi gia
    # tri thuc su doi de khong gay vong lap rerun.
    _qp_want = state_to_params({
        "lang": lang, "f_search": ss.f_search, "f_regions": ss.f_regions,
        "f_tiers": ss.f_tiers, "f_countries": ss.f_countries,
        "f_max_days": ss.f_max_days, "f_student": ss.f_student,
    })
    if st.query_params.to_dict() != _qp_want:
        st.query_params.from_dict(_qp_want)

    st.divider()
    if "f_sort" not in ss:
        ss.f_sort = "region"
    sort_mode = ss.f_sort

    def apply_sort(items):
        # sort_confs khong biet mode "for_you" -> sort truc tiep theo diem
        # ca nhan hoa (giam dan); cac mode khac giu nguyen logic query.py.
        # MEMO per-rerun theo (id items + sort_mode): apply_sort(filtered_now)
        # bi goi 2 cho (export sidebar + bang chinh) tren CUNG filtered_now ->
        # tra CUNG list object -> to_dataframe_memo (key id) dedupe duoc; tranh
        # sort lai + tao list moi 2 lan. Tra list moi (sorted), khong mutate.
        key = ("sort", id(items), sort_mode)
        hit = _FILTER_MEMO.get(key)
        if hit is None:
            if sort_mode == "for_you":
                hit = sorted(items,
                             key=lambda c: -personalized_score(c, profile))
            else:
                hit = sort_confs(items, mode=sort_mode)
            _FILTER_MEMO[key] = hit
        return hit

    # Sort + export CHI cho conference mode (scoring/columns la cua conf).
    if not is_journal:
        sort_opts = ["region", "recommend", "easy", "for_you"]
        sort_labels = {"region": "sort_region", "recommend": "sort_recommend",
                       "easy": "sort_easy", "for_you": "sort_for_you"}
        ss.f_sort = st.selectbox(
            _("sort_mode"), sort_opts, index=sort_opts.index(ss.f_sort),
            format_func=lambda m: _(sort_labels[m]))
        sort_mode = ss.f_sort

        with st.expander(_("export_title")):
            flt = apply_sort(filtered_now)
            df_exp = to_dataframe_memo(flt, lang)
            st.download_button(_("dl_csv"),
                               df_exp.to_csv(index=False, encoding="utf-8-sig")
                               .encode("utf-8-sig"),
                               "conferences.csv", "text/csv",
                               use_container_width=True)
            xlsx_buf = io.BytesIO()
            with pd.ExcelWriter(xlsx_buf, engine="openpyxl") as writer:
                df_exp.to_excel(writer, index=False, sheet_name="Conferences")
            st.download_button(_("dl_excel"), xlsx_buf.getvalue(),
                               "conferences.xlsx",
                               "application/vnd.openxmlformats-officedocument."
                               "spreadsheetml.sheet", use_container_width=True)
            st.download_button(_("dl_html"),
                               build_html(flt, lang=lang).encode("utf-8"),
                               "confscan_dashboard.html", "text/html",
                               use_container_width=True)
    else:
        # Journal mode: sort mac dinh = quartile->SJR (filter_journals da lo).
        # Khi profile da dien -> them lua chon "✨ Danh cho ban" (journal_score).
        if "jf_sort" not in ss:
            ss.jf_sort = "default"
        if profile_filled >= 1:
            jsort_opts = ["default", "for_you"]
            ss.jf_sort = st.selectbox(
                _("sort_mode"), jsort_opts,
                index=jsort_opts.index(ss.jf_sort)
                if ss.jf_sort in jsort_opts else 0,
                format_func=lambda m: _("sort_jr_for_you")
                if m == "for_you" else _("sort_recommend"))
        else:
            ss.jf_sort = "default"

    with st.expander(_("profile_summary")):
        prof_bits = [_("role_" + profile["role"])
                     if profile["role"] in ROLES else profile["role"]]
        if profile["fields"]:
            prof_bits.append(", ".join(profile["fields"][:3]))
        prof_bits.append("≤${}".format(profile["budget_usd"]))
        if profile["country"]:
            prof_bits.append(profile["country"])
        st.caption(" · ".join(prof_bits))
        if profile_filled < 7:
            st.caption(_("profile_progress").format(profile_filled))
        if profile_filled == 0:
            st.caption(_("profile_hint"))

    if st.button(_("reload"), use_container_width=True):
        refresh()

st.title(_("title"))
st.caption(_("caption"))
last_seen = max((c.last_seen for c in confs if c.last_seen), default="")

if not confs:
    st.info(_("no_data"))
    if st.button(_("scan_now"), type="primary"):
        ph_db = get_db()
        with st.status(_("scan_running"), expanded=True) as status:
            run_scan(ph_db, sources=["ccfddl"], log=st.write)
            status.update(label=_("scan_done"), state="complete")
        refresh()
    st.stop()

# ===== CONTROL BAR: dai header ngang PHANG (KHONG vien/khung) ngay duoi
# title. Gom (a) cong tac danh tinh 🎓/📚 (trai), (b) so dem ket qua theo
# entity (phai), (c) dai chip bo loc xuong dong duoi — phan tach voi noi dung
# ben duoi bang 1 st.divider() manh, KHONG phai khung kinh. User thay NGAY:
# "dang xem gi · bao nhieu · loc gi" ma KHONG bi hop long hop (xuong mau
# 2026-06-13: boc control bar = them 1 lop hop thua). Sidebar VAN giu summary
# rieng — luoi J2/J10 doc so X/Y o sidebar.
#
# XUONG MAU (Sprint 4): contract goi st.segmented_control, NHUNG AppTest
# 1.44 (luoi an toan hoi quy — rule #4) mo hinh segmented_control thanh
# button_group voi value LA LIST; sau luot dau widget luu gia tri SCALAR
# ("conf") vao session_state, moi at.run() ke tiep co tuong tac widget khac
# se cho get_widget_states lap qua chuoi tung ky tu ('c','o','n','f') ->
# ValueError, lam SAP toan bo eval_ux (da tai hien). => Dung st.radio
# horizontal (AppTest ho tro day du). Label TINH nen key= an toan.
if True:
    cb_l, cb_r = st.columns([3, 2])
    with cb_l:
        _ent_labels = {"conf": _("entity_conf"), "journal": _("entity_journal")}
        _ent_opts = ["conf", "journal"]
        if ss.entity not in _ent_opts:
            ss.entity = "conf"
        _ent_pick = st.radio(
            "entity_toggle", options=_ent_opts,
            index=_ent_opts.index(ss.entity), key="entity_toggle",
            horizontal=True,
            format_func=lambda e: _ent_labels.get(e, str(e)),
            label_visibility="collapsed")
        if _ent_pick and _ent_pick != ss.entity:
            ss.entity = _ent_pick
            st.rerun()
        is_journal = ss.entity == "journal"
    with cb_r:
        # So dem ket qua theo entity dang chon — dat thang hang voi toggle.
        if is_journal:
            st.markdown(_("jr_results").format(
                len(jfiltered_now), len(get_journals())))
        else:
            st.markdown(_("results_count").format(
                len(filtered_now), len(confs)))
        # Caption minh bach so bi AN DO MAC DINH (het han/predatory) + goi y.
        _render_hidden_notes()
        if last_seen:
            st.caption(_("data_as_of").format(last_seen, len(confs)))

    # --- Dai chip bo loc dang bat (dung he chip() CHUNG) ---
    # Facet chung (search/khu vuc/quoc gia/tracked) hien o ca 2 entity; facet
    # rieng hien theo ss.entity.
    chips = []
    if ss.f_search.strip():
        chips.append('🔎 "{}"'.format(ss.f_search.strip()))
    if ss.f_regions:
        chips.append("{}: {}".format(_("region"), ", ".join(ss.f_regions)))
    if ss.f_countries:
        chips.append("{}: {}".format(_("country"), ", ".join(ss.f_countries)))
    if not is_journal:
        if ss.f_tiers:
            chips.append("{}: {}".format(_("tier"), ", ".join(
                _("unranked") if x == "unranked" else x for x in ss.f_tiers)))
        if ss.f_fees:
            chips.append("{}: {}".format(_("fee"), ", ".join(
                _("fee_" + b) for b in ss.f_fees)))
        if ss.f_sources:
            chips.append("{}: {}".format(_("source_facet"),
                                         ", ".join(ss.f_sources)))
        if ss.f_years:
            chips.append("{}: {}".format(_("year_facet"), ", ".join(
                str(y) for y in ss.f_years)))
        if ss.f_max_days < 365:
            chips.append("⏳ ≤ {} {}".format(ss.f_max_days, _("days_unit")))
        if ss.f_student:
            chips.append(_("student_friendly"))
        if ss.f_has_dl:
            chips.append(_("has_deadline"))
        if ss.f_expired:
            chips.append(_("show_expired"))
    else:
        if ss.jf_quart:
            chips.append("{}: {}".format(_("jr_quartile"),
                                         ", ".join(ss.jf_quart)))
        if ss.jf_apc:
            chips.append("{}: {}".format(_("jr_apc"), ", ".join(
                _(_APC_LABEL_KEYS[b]) for b in ss.jf_apc)))
        if ss.jf_oa:
            chips.append(_("jr_oa_only"))
    if ss.f_tracked:
        chips.append(_("tracked_only"))
    if chips:
        st.markdown("**{}** ".format(_("active_now"))
                    + " ".join(chip(c) for c in chips))

# Divider manh phan tach control bar voi noi dung tab — thay cho khung kinh.
st.divider()

filtered = apply_sort(filtered_now)
jfiltered = jfiltered_now  # journal mode: da loc + sap o filter_journals
# Sort ca nhan hoa journal khi user chon "✨ Danh cho ban" (journal_score).
if is_journal and ss.get("jf_sort") == "for_you" and profile_filled >= 1:
    jfiltered = sorted(jfiltered, key=lambda j: -journal_score(j, profile))

# Hop nhat: 5 tab (tab Journal rieng cu DA GO BO — noi dung gio la
# Danh sach o che do journal). Tong quan/Danh sach/Quet doc theo ss.entity.
(tab_overview, tab_table, tab_basket, tab_scan, tab_profile) = st.tabs(
    [_("tab_overview"), _("tab_table"), _("tab_basket"), _("tab_scan"),
     _("tab_profile")])


# ============ DETAIL PANEL ============
# @st.fragment (Sprint 7 — mượt): khi user bam nut BEN TRONG panel chi tiet
# (⭐ theo doi/bo, 🔄 lay du lieu day du, ⭐ theo doi journal cung nganh),
# Streamlit chi rerun PHAN panel thay vi ca trang nang (bang + chart + sidebar)
# -> muot hon nhieu. AN TOAN cho dong bo: 3 nut deu doi DB roi goi refresh(),
# ma refresh() da ep st.rerun(scope="app") -> rerun TOAN APP de badge ⭐ bang /
# Gio / sidebar count cap nhat dung. Nut enrich (🔄) khong doi tracked -> huong
# loi nhieu nhat tu fragment (spinner + re-render chi trong panel). Panel KHONG
# dieu khien sidebar/filter -> bao fragment khong pha data-flow loc->ket qua.
@st.fragment
def detail_panel(c, key_prefix):
    # Flat-clean: vung chi tiet PHANG — phan tach bang divider manh phia tren +
    # tieu de dam, KHONG khung bao (xuong mau: container border=True = khoi long
    # khoi lech kich thuoc tran noi dung).
    st.divider()
    if True:
        head, btns = st.columns([3, 2])
        with head:
            st.markdown("### {} {} {}".format(
                c.acronym, c.year or "", tier_pill(c)), unsafe_allow_html=True)
            st.markdown(c.name or "")
        with btns:
            b1, b2 = st.columns(2)
            if c.tracked:
                st.success(_("tracked_badge") + (" · {} {}".format(
                    _("added_on"), c.tracked_at) if c.tracked_at else ""))
                if b1.button(_("untrack_one"), key=key_prefix + "_untrack"):
                    db.set_tracked(c.key, False)
                    notify(_("toast_untracked").format(c.acronym))
                    refresh()
            else:
                if b1.button(_("track_one"), key=key_prefix + "_track",
                             type="primary"):
                    db.set_tracked(c.key, True)
                    notify(_("toast_tracked").format(c.acronym))
                    refresh()
            if b2.button(_("fetch_fee_btn"), key=key_prefix + "_fee"):
                with st.spinner(_("fetching")):
                    enrich_one(db, c)
                notify(_("toast_enriched").format(c.acronym))
                refresh()

        if c.predatory == "high":
            st.error(_("pred_high").format(c.predatory_reason))
        elif c.predatory == "caution":
            st.warning(_("pred_caution").format(c.predatory_reason))

        left, right = st.columns(2)
        with left:
            st.markdown("**{}:** {}".format(_("topics"), c.topics or "—"))
            st.markdown("**{}:** {} — {} {}".format(
                _("region"), c.region, c.city, c.country).strip())
            st.markdown("**{}:** {}".format(
                _("event_date"), c.date_text or c.event_start or "—"))
            st.markdown("**{}:** {}".format(_("audience"), c.target or "—"))
            st.markdown("**CORE:** {} · **CCF:** {}".format(
                c.rank_core or "—", c.rank_ccf or "—"))
        with right:
            st.markdown("**{}:** {}".format(_("paper_dl"), c.paper_deadline or "TBD"))
            st.markdown("**{}:** {}".format(_("abstract_dl"),
                                            c.abstract_deadline or "—"))
            dl = days_left(c.best_deadline)
            if dl is not None:
                txt = "**{}:** {} {}".format(_("remaining"), dl, _("days_unit"))
                st.markdown(":red[{}]".format(txt) if dl <= 30 else txt)
            st.markdown("**{}:** {}".format(_("notif_lbl"), c.notification or "—"))
            st.markdown("**{}:** {}".format(
                _("reg_open_lbl"), c.reg_open or _("unknown")))
            fee_disp = c.fee_text or _("unknown")
            if not c.fee_text and c.source in ("university", "manual"):
                fee_disp = _("uni_fee_hint")
            st.markdown("**{}:** {}".format(_("fee"), fee_disp))
            st.markdown("**{}:** {}".format(
                _("reg_link_lbl"), c.reg_link or _("unknown")))
            st.markdown("**{}:** {}".format(_("score"), recommend_score(c)))
        if c.process:
            st.markdown("**{}:** {}".format(_("process"), c.process))

        lb1, lb2, _sp = st.columns([1, 1, 2])
        if c.link:
            lb1.link_button(_("open_site"), c.link)
        if c.reg_link:
            lb2.link_button(_("open_reg"), c.reg_link)
        _dblp = _dblp_caption(c)
        if _dblp:
            st.caption(_dblp)
        st.caption("{}: {}".format(_("source"), c.source))

        # --- Lo trinh cong bo: tap chi cung nganh de gui ban mo rong (Sprint 6).
        # related_journals goi CHI khi panel chi tiet 1 dong mo (khong o vong
        # chinh) -> khong anh huong J8 load time. get_journals() lazy + cache:
        # day la cho DUY NHAT load journal o che do conf (mo 1 dong chi tiet).
        rel_js = related_journals(c, get_journals(), top=5)
        if rel_js:
            st.divider()
            st.markdown("**{}**".format(_("pathway_journal_title")))
            st.caption(_("pathway_journal_note"))
            for rj in rel_js:
                pcol, btn = st.columns([5, 1])
                with pcol:
                    sjr_txt = (" · SJR {:.2f}".format(rj.sjr)
                               if getattr(rj, "sjr", None) else "")
                    st.markdown("{} {}{}".format(
                        quartile_pill(rj), rj.title, sjr_txt),
                        unsafe_allow_html=True)
                with btn:
                    if rj.tracked:
                        st.caption("⭐")
                    elif st.button("⭐", key="pwj_" + key_prefix + "_" + rj.key,
                                   help=_("track_one")):
                        set_journal_tracked(db, rj.key, True)
                        notify(_("toast_tracked").format(rj.title))
                        refresh()


def empty_state(key):
    st.info(_("no_results"))
    # Goi y khi tu khoa CO khop nhung bi an boi bo loc (vd NeurIPS het han)
    if ss.f_search.strip():
        q = ss.f_search.lower()
        matches = [c for c in confs
                   if q in " ".join([c.acronym, c.name, c.topics]).lower()]
        if matches:
            st.warning(_("hidden_matches").format(len(matches)))
            st.button(_("show_matches"), key=key + "_show", type="primary",
                      on_click=show_hidden_matches)
    st.button(_("clear_filters"), key=key + "_clear", on_click=reset_filters)


@st.fragment   # Sprint 7: rerun chi panel khi bam nut trong; nut doi DB ->
               # refresh() (scope="app") dong bo tracked/gio. Xem ghi chu o
               # detail_panel.
def journal_detail_panel(j):
    """Panel chi tiet journal (tai dung tu tab Journal cu Sprint 2).
    Field rong/sentinel hien '—' qua _clean (data-qa #1).
    Flat-clean: vung chi tiet PHANG — divider manh + tieu de, KHONG khung bao."""
    st.divider()
    if True:
        jh, jb = st.columns([3, 1])
        with jh:
            st.markdown("### {} {}".format(
                j.title, quartile_pill(j)), unsafe_allow_html=True)
            st.caption("{} · {}".format(
                _clean(j.publisher), _clean(j.country)))
        with jb:
            if j.tracked:
                st.success(_("tracked_badge"))
                if st.button(_("untrack_one"), key="juntrack_" + j.key):
                    set_journal_tracked(db, j.key, False)
                    notify(_("toast_untracked").format(j.title))
                    refresh()
            elif st.button(_("track_one"), type="primary",
                           key="jtrack_" + j.key):
                set_journal_tracked(db, j.key, True)
                notify(_("toast_tracked").format(j.title))
                refresh()
        if j.predatory == "high":
            st.error(_("jr_pred"))
        elif j.predatory:
            st.warning(_("jr_pred_caution"))
        jd1, jd2 = st.columns(2)
        with jd1:
            st.markdown("**ISSN:** {}".format(_clean(j.issn)))
            st.markdown("**{}:** {}".format(
                _("jr_col_publisher"), _clean(j.publisher)))
            st.markdown("**{}:** {} — {}".format(
                _("col_region"), _clean(j.region), _clean(j.country)))
            st.markdown("**{}:** {}".format(
                _("jr_col_categories"), _clean(j.categories)))
            st.markdown("**{}:** {}".format(
                _("jr_col_year"), j.rank_year or "—"))
        with jd2:
            st.markdown("**SJR:** {} ({})".format(
                j.sjr or "—", j.quartile or _("unknown")))
            st.markdown("**H-index:** {}".format(j.h_index or "—"))
            # OpenAlex: works_count/cited_by_count — sentinel -1/0 = chua ro,
            # CHI hien khi >0 (khong hien so am/zero).
            _wc = getattr(j, "works_count", None)
            if _wc and _wc > 0:
                st.markdown("**{}**".format(_("oa_works").format(_wc)))
            _cc = getattr(j, "cited_by_count", None)
            if _cc and _cc > 0:
                st.markdown("**{}**".format(_("oa_cited").format(_cc)))
            st.markdown("**APC:** {} ({})".format(
                _japc_disp(j), _(_APC_LABEL_KEYS[apc_category(j)])))
            st.markdown("**Open Access:** {}".format(
                "✓" if j.open_access else "—"))
            st.markdown("**{}:** {}".format(_("source"), _clean(j.source)))
        if j.link:
            st.link_button(_("jr_open_site"), j.link)

        # --- Lo trinh cong bo nguoc: hoi nghi cung nganh (Sprint 6). Goi CHI
        # khi panel chi tiet mo -> khong cham J8 load. load_confs() da cache.
        rel_cs = related_conferences(j, load_confs(), top=5)
        if rel_cs:
            st.divider()
            st.markdown("**{}**".format(_("pathway_conf_title")))
            st.caption(_("pathway_conf_note"))
            for rc in rel_cs:
                rcol, rbtn = st.columns([5, 1])
                with rcol:
                    rdl = days_left(rc.best_deadline)
                    if rdl is None:
                        dl_txt = "⏳ TBD"
                    elif rdl < 0:
                        dl_txt = "⏳ —"
                    else:
                        dl_txt = (":red[⏳ {}d]".format(rdl) if rdl <= 30
                                  else "⏳ {}d".format(rdl))
                    st.markdown("{} **{} {}** · {}".format(
                        tier_pill(rc), rc.acronym, rc.year or "", dl_txt),
                        unsafe_allow_html=True)
                with rbtn:
                    if rc.link:
                        st.link_button("🔗", rc.link)


# ============ TAB 1: TONG QUAN ============
with tab_overview:
    # ✨ Danh cho ban: BOOST hien thi theo ho so — KHONG an ket qua khac
    # (catalog nho, tranh echo chamber — nguyen tac PM_BOARD). Ca nhan hoa
    # dung tren conference -> chi hien o conference mode.
    if not is_journal and profile_filled >= 1:
        st.subheader(_("for_you_title"))
        st.caption(_("for_you_note"))
        fy_pool = filtered if filtered else confs
        fy_top = sorted(fy_pool,
                        key=lambda c: -personalized_score(c, profile))[:12]
        for fy_start in range(0, len(fy_top), 3):
            fy_cols = st.columns(3)
            for fy_col, c in zip(fy_cols, fy_top[fy_start:fy_start + 3]):
                # Flat-clean: card "Danh cho ban" PHANG trong cot, KHONG vien bao.
                with fy_col:
                    fy_dl = days_left(c.best_deadline)
                    fy_dl_txt = ("TBD" if fy_dl is None
                                 else ":red[**{}d**]".format(fy_dl)
                                 if fy_dl <= 30 else "**{}d**".format(fy_dl))
                    st.markdown("{} **{} {}** · ⏳ {}".format(
                        tier_pill(c), c.acronym, c.year or "", fy_dl_txt),
                        unsafe_allow_html=True)
                    st.caption((c.name or "")[:60])
                    _fy_m, fy_reasons = personal_match(c, profile)
                    for fy_r in fy_reasons[:3]:
                        st.caption(_(fy_r[0]).format(*fy_r[1:]))
                    if c.tracked:
                        st.caption(_("tracked_badge"))
                    elif st.button(_("track_one"), key="fy_" + c.key):
                        db.set_tracked(c.key, True)
                        notify(_("toast_tracked").format(c.acronym))
                        refresh()
        st.divider()

    # KPI row PHANG — KHONG khung bao ca hang (bo "card-trong-card"). 4 metric
    # phang khong vien (CSS): value to 600, label nho uppercase nhat, phan tach
    # bang cot + khoang trang. Thich ung theo entity.
    if is_journal:
        # ✨ Danh cho ban (journal): top journal theo journal_score(j, profile).
        # Tai dung layout card PHANG cua conference. Chi khi profile da dien.
        if profile_filled >= 1 and jfiltered:
            st.subheader(_("jr_for_you_title"))
            st.caption(_("jr_for_you_note"))
            jfy_top = sorted(jfiltered,
                             key=lambda j: -journal_score(j, profile))[:9]
            for jfy_start in range(0, len(jfy_top), 3):
                jfy_cols = st.columns(3)
                for jfy_col, j in zip(jfy_cols,
                                      jfy_top[jfy_start:jfy_start + 3]):
                    with jfy_col:
                        jfy_sjr = (" · SJR {:.2f}".format(j.sjr)
                                   if getattr(j, "sjr", None) else "")
                        st.markdown("{} **{}**".format(
                            quartile_pill(j), j.title[:50]),
                            unsafe_allow_html=True)
                        st.caption("APC {}{}".format(_japc_disp(j), jfy_sjr))
                        if j.tracked:
                            st.caption(_("tracked_badge"))
                        elif st.button(_("track_one"), key="jfy_" + j.key):
                            set_journal_tracked(db, j.key, True)
                            notify(_("toast_tracked").format(j.title))
                            refresh()
            st.divider()

        if True:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric(_("jr_total"), len(jfiltered))
            c2.metric(_("jr_q1_metric"),
                      sum(1 for j in jfiltered if j.quartile == "Q1"))
            c3.metric(_("basket_count"),
                      sum(1 for j in get_journals() if j.tracked))
            c4.metric(_("jr_oa_metric"),
                      sum(1 for j in jfiltered if j.open_access))

        if journal_count(db) == 0:
            st.info(_("jr_empty"))
            st.code('py -m confscan scan-journals '
                    '--categories "Computer Science,Tourism"')
        elif not jfiltered:
            st.info(_("jr_no_results"))
        else:
            # Ma tran Quartile x Khu vuc (journal khong co deadline -> KHONG
            # ve timeline). Thang mau teal (chot Grok) + Plotly premium.
            mat = {}
            for j in jfiltered:
                q = j.quartile if j.quartile in QUARTILES else "—"
                reg = j.region or "—"
                mat.setdefault(q, {}).setdefault(reg, 0)
                mat[q][reg] += 1
            q_order = [q for q in QUARTILES + ["—"] if q in mat]
            reg_order = [r for r in REGION_ORDER + ["—"]
                         if any(r in mat[q] for q in q_order)]
            z = [[mat[q].get(r, 0) for r in reg_order] for q in q_order]
            if z:
                heat = px.imshow(z, x=reg_order, y=q_order, text_auto=True,
                                 color_continuous_scale=TEAL_SCALE,
                                 aspect="auto")
                heat.update_layout(coloraxis_showscale=False, height=320)
                _premium_layout(heat)
                st.markdown("**{}**".format(_("jr_matrix_title")))
                st.plotly_chart(heat, use_container_width=True,
                                config={"displayModeBar": False})
    else:
        if True:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric(_("match_filter"), len(filtered))
            c2.metric(_("basket_count"), len(tracked_confs))
            urgent = [c for c in filtered
                      if c.best_deadline
                      and days_left(c.best_deadline) is not None
                      and 0 <= days_left(c.best_deadline) <= 30]
            c3.metric(_("urgent30"), len(urgent))
            hidden_pred = \
                len(filter_confs_memo(_params(hide_predatory=False))) \
                - len(filter_confs_memo(_params(hide_predatory=True)))
            c4.metric(_("hidden_pred"), hidden_pred if ss.f_hidepred else 0)

        if not filtered:
            empty_state("ov")
        else:
            rows = []
            for c in filtered:
                dl = days_left(c.best_deadline)
                if dl is None:
                    continue
                rows.append({
                    "Acronym": c.acronym, "Deadline": c.best_deadline,
                    "Tier": tier_of(c),
                    "Region": c.region
                    if c.region in ("Europe", "Asia") else "Other",
                    "left": dl, "name": (c.name or "")[:70],
                    "where": ", ".join(p for p in [c.city, c.country] if p),
                    "warn": c.predatory or "ok",
                })
            if rows:
                hero_df = pd.DataFrame(rows)
                hero_df["Deadline"] = pd.to_datetime(hero_df["Deadline"])
                fig = px.scatter(
                    hero_df, x="Deadline", y="Tier", color="Tier",
                    symbol="warn", facet_row="Region",
                    category_orders={"Tier": TIER_OPTIONS,
                                     "Region": ["Europe", "Asia", "Other"]},
                    color_discrete_map=TIER_COLORS,
                    symbol_map={"ok": "circle", "caution": "diamond",
                                "high": "x"},
                    hover_name="Acronym",
                    hover_data={"name": True, "where": True, "left": True,
                                "Tier": False, "warn": False, "Region": False},
                    height=170 * hero_df["Region"].nunique() + 120,
                )
                fig.update_traces(marker=dict(
                    size=11, line=dict(width=1, color="white")))
                fig.add_vline(x=date.today(), line_dash="dash",
                              line_color="#0f766e")
                fig.for_each_annotation(
                    lambda a: a.update(text=a.text.split("=")[-1]))
                _premium_layout(fig)
                st.markdown("**{}**".format(_("hero_title")))
                st.plotly_chart(fig, use_container_width=True,
                                config={"displayModeBar": False})
            else:
                st.info(_("no_deadline_data"))

            col_a, col_b = st.columns([3, 2])
            with col_a:
                mat = {}
                for c in filtered:
                    tr = tier_of(c)
                    mat.setdefault(tr, {}).setdefault(c.region, 0)
                    mat[tr][c.region] += 1
                tiers_order = [x for x in TIER_OPTIONS if x in mat]
                regions_order = [r for r in REGION_ORDER
                                 if any(r in mat[x] for x in tiers_order)]
                z = [[mat[x].get(r, 0) for r in regions_order]
                     for x in tiers_order]
                if z:
                    heat = px.imshow(z, x=regions_order, y=tiers_order,
                                     text_auto=True,
                                     color_continuous_scale=TEAL_SCALE,
                                     aspect="auto")
                    heat.update_layout(coloraxis_showscale=False, height=320)
                    _premium_layout(heat)
                    st.markdown("**{}**".format(_("matrix_title")))
                    st.plotly_chart(heat, use_container_width=True,
                                    config={"displayModeBar": False})
            with col_b:
                st.markdown("**{}**".format(_("urgent_title")))
                for c in urgent[:8]:
                    st.markdown(":red[**{}d**] · **{}** ({}) · {}".format(
                        days_left(c.best_deadline), c.acronym,
                        tier_of(c), c.country or "?"))
                if not urgent:
                    st.caption(_("none_30d"))

# ============ TAB 2: DANH SACH (thich ung entity) ============
with tab_table:
  if is_journal:
    # --- Che do JOURNAL: bang journal (tai dung Sprint 2) ---
    if journal_count(db) == 0:
        st.info(_("jr_empty"))
        st.code('py -m confscan scan-journals '
                '--categories "Computer Science,Tourism"')
    elif not jfiltered:
        st.info(_("jr_no_results"))
        st.button(_("clear_filters"), key="jbtn_clear",
                  on_click=reset_filters)
    else:
        jdf = pd.DataFrame([{
            "⭐": "⭐" if j.tracked else "",
            _("jr_col_title"): j.title,
            _("jr_col_quartile"): j.quartile or "—",
            _("jr_col_sjr"): j.sjr or None,
            _("jr_col_hindex"): j.h_index or None,
            _("jr_col_categories"): _clean((j.categories or "")[:60]),
            _("jr_col_apc"): _japc_disp(j),
            _("jr_col_oa"): "✓" if j.open_access else "—",
            _("jr_col_publisher"): _clean(j.publisher),
            _("col_country"): _clean(j.country),
            _("col_link"): j.link,
        } for j in jfiltered])
        jevent = st.dataframe(
            jdf, use_container_width=True, height=_df_height(len(jfiltered)),
            hide_index=True,
            on_select="rerun", selection_mode="single-row",
            column_config={_("col_link"):
                           st.column_config.LinkColumn(_("col_link"))})
        st.caption(_("jr_select_hint"))
        jexp = pd.DataFrame([{
            _("jr_col_title"): j.title,
            "ISSN": j.issn,
            _("jr_col_quartile"): j.quartile,
            _("jr_col_sjr"): j.sjr,
            _("jr_col_hindex"): j.h_index,
            _("jr_col_categories"): j.categories,
            _("jr_col_apc"): _japc_disp(j),
            _("jr_col_oa"): "OA" if j.open_access else "",
            _("jr_col_publisher"): j.publisher,
            _("col_country"): j.country,
            _("col_region"): j.region,
            _("jr_col_year"): j.rank_year,
            _("col_link"): j.link,
        } for j in jfiltered])
        st.download_button(
            _("jr_export_csv"),
            jexp.to_csv(index=False, encoding="utf-8-sig")
            .encode("utf-8-sig"),
            "confscan_journals.csv", "text/csv", key="jr_export_btn")
        jsel = (jevent.selection.rows
                if jevent and jevent.selection else [])
        if len(jsel) == 1:
            journal_detail_panel(jfiltered[jsel[0]])
  elif not filtered:
        empty_state("tb")
  else:
        # .copy() vi df se bi df.insert/df[...]= (mutate) ben duoi; memo tra
        # CUNG DataFrame object voi export sidebar -> copy de khong dinh cache.
        df = to_dataframe_memo(filtered, lang).copy()
        df.insert(0, "⭐", ["⭐" if c.tracked else "" for c in filtered])
        if sort_mode in ("recommend", "easy", "for_you"):
            if sort_mode == "for_you":
                score_vals = [personalized_score(c, profile) for c in filtered]
            else:
                score_mode = "easy" if sort_mode == "easy" else "top"
                score_vals = [recommend_score(c, mode=score_mode)
                              for c in filtered]
            df.insert(3, _("score"), score_vals)
        # Chi hien cot quan trong (column_order an cot con lai);
        # thong tin day du nam o panel chi tiet khi chon dong.
        # Label cot lay tu CUNG i18n key voi to_dataframe — khong hardcode.
        key_cols = ["⭐", _("col_acronym"), _("col_year")]
        if _("score") in df.columns:
            key_cols.append(_("score"))
        key_cols += [_("col_core"), _("col_ccf"), _("col_region"),
                     _("col_country"), _("col_paper_dl"), _("col_days_left"),
                     _("col_fee"), _("col_name"), _("col_warn"), _("col_link")]
        event = st.dataframe(
            df, use_container_width=True, height=_df_height(len(filtered)),
            hide_index=True,
            on_select="rerun", selection_mode="multi-row",
            column_order=[c for c in key_cols if c in df.columns],
            column_config={_("col_link"):
                           st.column_config.LinkColumn(_("col_link"))},
        )
        sel = event.selection.rows if event and event.selection else []
        st.caption(_("select_hint"))

        if sel:
            bc1, bc2, _sp = st.columns([1, 1, 3])
            if bc1.button(_("track_selected").format(len(sel)), type="primary"):
                for i in sel:
                    db.set_tracked(filtered[i].key, True)
                notify(_("toast_tracked").format(len(sel)))
                refresh()
            if bc2.button(_("untrack_selected").format(len(sel))):
                for i in sel:
                    db.set_tracked(filtered[i].key, False)
                notify(_("toast_untracked").format(len(sel)))
                refresh()

        if len(sel) == 1:
            detail_panel(filtered[sel[0]], "browse")

# ============ TAB 3: GIO CONFERENCE ============
with tab_basket:
    st.caption(_("basket_note").format(prune_stale, prune_expired))
    if not tracked_confs:
        st.info(_("basket_empty"))
    else:
        basket = sort_confs(tracked_confs, mode="region")
        m1, m2, m3 = st.columns(3)
        m1.metric(_("basket_count"), len(basket))
        soon = [c for c in basket
                if days_left(c.best_deadline) is not None
                and 0 <= days_left(c.best_deadline) <= 14]
        m2.metric(_("basket_urgent"), len(soon))
        m3.download_button(
            _("export_basket"),
            to_dataframe(basket, lang=lang)
            .to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
            "confscan_basket.csv", "text/csv", use_container_width=True)
        m3.download_button(
            _("export_ics"), basket_to_ics(basket).encode("utf-8"),
            "confscan_deadlines.ics", "text/calendar",
            use_container_width=True, help=_("ics_note"))
        m3.caption(_("ics_note"))

        if st.button(_("enrich_basket")):
            prog = st.progress(0.0)
            for i, c in enumerate(basket):
                prog.progress((i + 1) / len(basket),
                              text=_("enriching").format(i + 1, len(basket),
                                                         c.acronym))
                enrich_one(db, c)
            refresh()

        seg = st.radio("seg", [_("basket_all"), _("basket_soon"),
                               _("basket_later")],
                       horizontal=True, label_visibility="collapsed")
        if seg == _("basket_soon"):
            show = soon
        elif seg == _("basket_later"):
            show = [c for c in basket if c not in soon]
        else:
            show = basket

        for c in show:
            # Flat-clean: moi dong Gio conf PHANG, phan tach bang divider manh.
            st.divider()
            if True:
                col1, col2, col3, col4 = st.columns([4, 2, 2, 2])
                with col1:
                    dl = days_left(c.best_deadline)
                    dl_txt = (":red[**{}d**]".format(dl)
                              if dl is not None and dl <= 14
                              else "**{}d**".format(dl) if dl is not None
                              else "TBD")
                    st.markdown("{} **{}** {} · {}".format(
                        tier_pill(c), c.acronym, c.year or "", dl_txt),
                        unsafe_allow_html=True)
                    st.caption((c.name or "")[:90])
                with col2:
                    st.markdown("{} · {}".format(c.region, c.country or "?"))
                    st.caption("{}: {}".format(_("fee"),
                                               c.fee_text or _("unknown")))
                with col3:
                    st.caption("{}: {}".format(_("paper_dl"),
                                               c.best_deadline or "TBD"))
                    st.caption("{}: {}".format(_("added_on"),
                                               c.tracked_at or "—"))
                with col4:
                    if st.button(_("untrack_one"), key="bk_un_" + c.key):
                        db.set_tracked(c.key, False)
                        notify(_("toast_untracked").format(c.acronym))
                        refresh()
                    # Xoa hang: 2 buoc. Lan 1 bat trang thai cho xac nhan
                    # (key rieng theo conf, KHONG phai key cua widget nao),
                    # lan 2 moi xoa that. Co nut huy de thoat.
                    pend = "del_pending_" + c.key
                    if not ss.get(pend):
                        if st.button(_("delete_one"), key="bk_del_" + c.key):
                            ss[pend] = True
                            st.rerun()
                    else:
                        if st.button(_("confirm_delete"),
                                     key="bk_delok_" + c.key, type="primary"):
                            ss.pop(pend, None)
                            db.delete(c.key)
                            notify(_("toast_deleted").format(c.acronym))
                            refresh()
                        if st.button(_("cancel_delete"),
                                     key="bk_delno_" + c.key):
                            ss.pop(pend, None)
                            st.rerun()
                with st.expander(_("detail_title")):
                    detail_panel(c, "basket_" + c.key)

    # ---- Journal dang theo doi (quyet dinh PM Sprint 3) ----
    # Journal la thuc the KHAC conference: khong co deadline -> KHONG vao
    # file .ics (chi ghi chu, khong che deadline gia). Khong co journal
    # tracked thi KHONG hien section (khong chiem cho).
    tracked_journals = [j for j in get_journals() if j.tracked]
    if tracked_journals:
        order_q = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3}
        tracked_journals.sort(
            key=lambda j: (order_q.get(j.quartile, 4), -(j.sjr or 0)))
        st.divider()
        st.subheader(_("jr_basket_title"))
        st.caption(_("jr_basket_note_no_ics"))
        jb_csv = pd.DataFrame([{
            _("jr_col_title"): j.title,
            "ISSN": j.issn,
            _("jr_col_quartile"): j.quartile,
            _("jr_col_sjr"): j.sjr,
            _("jr_col_hindex"): j.h_index,
            _("jr_col_categories"): j.categories,
            _("jr_col_apc"): _japc_disp(j),
            _("jr_col_oa"): "OA" if j.open_access else "",
            _("jr_col_publisher"): j.publisher,
            _("col_country"): j.country,
            _("col_link"): j.link,
        } for j in tracked_journals])
        st.download_button(
            _("jr_export_csv"),
            jb_csv.to_csv(index=False, encoding="utf-8-sig")
            .encode("utf-8-sig"),
            "confscan_journals_basket.csv", "text/csv", key="bkj_csv")
        for j in tracked_journals:
            # Flat-clean: moi dong Gio journal PHANG, phan tach bang divider.
            st.divider()
            if True:
                jb1, jb2, jb3 = st.columns([5, 3, 2])
                with jb1:
                    st.markdown("{} **{}**".format(
                        quartile_pill(j), j.title), unsafe_allow_html=True)
                    st.caption("{} · {}".format(
                        j.publisher or "—", j.country or "—"))
                with jb2:
                    st.caption("SJR: {}".format(j.sjr or "—"))
                    st.caption("APC: {}".format(_japc_disp(j)))
                with jb3:
                    if st.button(_("untrack_one"), key="bkj_un_" + j.key,
                                 use_container_width=True):
                        set_journal_tracked(db, j.key, False)
                        notify(_("toast_untracked").format(j.title))
                        refresh()
                    if j.link:
                        st.link_button(_("jr_open_site"), j.link,
                                       use_container_width=True)

# ============ TAB 4: QUET DU LIEU ============
with tab_scan:
    # Loai quet: Conference (run_scan) hoac Journal (Scimago + DOAJ).
    # radio label TINH -> key= an toan; mac dinh theo entity dang chon.
    scan_kind = st.radio(
        _("scan_type"), ["conf", "journal"], horizontal=True,
        index=1 if is_journal else 0, key="scan_kind",
        format_func=lambda k: _("scan_type_conf") if k == "conf"
        else _("scan_type_journal"))

    if scan_kind == "conf":
        with st.form("scan_form"):
            sc1, sc2, sc3 = st.columns([2, 2, 1])
            sources = sc1.multiselect(_("scan_sources"),
                                      list(SCRAPERS.keys()),
                                      default=list(SCRAPERS.keys()))
            scan_topic = sc2.text_input(
                _("scan_topic"),
                db.setting_get("default_topic", "computer science"),
                help=_("scan_topics_hint"))
            scan_pages = sc3.number_input(_("scan_pages"), 1, 20, 2,
                                          help=_("scan_pages_hint"))
            scan_fees = st.checkbox(_("scan_fees"), value=False)
            scan_core = st.checkbox(_("core_portal_opt"), value=False)
            submitted = st.form_submit_button(_("scan_now"), type="primary")
        if submitted:
            with st.status(_("scan_running"), expanded=True) as status:
                stats = run_scan(
                    db, sources=sources, topic=scan_topic,
                    pages=int(scan_pages), fees=scan_fees,
                    core_portal=scan_core, prune_stale_days=prune_stale,
                    prune_expired_days=prune_expired, log=st.write)
                status.update(label=_("scan_done"), state="complete")
            st.success(_("scan_stats").format(**stats))
            for err in stats["errors"]:
                st.error(err)
            st.cache_data.clear()
            clear_score_cache()   # conf moi/doi sau scan -> diem khong cu
    else:
        # Quet Journal: Scimago SJR + lam giau DOAJ (tai dung CLI scanner-dev).
        with st.form("jscan_form"):
            jsc1, jsc2 = st.columns([3, 1])
            j_cats = jsc1.text_input(_("jr_scan_cats"),
                                     "Computer Science, Tourism",
                                     placeholder=_("jr_scan_cats_ph"))
            j_doaj = jsc2.number_input(_("jr_scan_doaj"), 0, 1000, 200)
            jsubmit = st.form_submit_button(_("scan_now"), type="primary")
        if jsubmit:
            cats = [c.strip() for c in j_cats.split(",") if c.strip()] or None
            with st.status(_("jr_scan_running"), expanded=True) as status:
                sstats = scan_scimago(db, log=st.write, categories=cats)
                dstats = enrich_doaj(db, log=st.write, limit=int(j_doaj))
                status.update(label=_("scan_done"), state="complete")
            st.success(_("jr_scan_scimago_stats").format(**sstats))
            st.success(_("jr_scan_doaj_stats").format(**dstats))
            st.cache_data.clear()
            clear_score_cache()

    with st.expander(_("data_mgmt")):
        st.caption(_("db_info").format(
            db.path, db.file_size() / 1024.0, len(confs), len(tracked_confs)))
        d1, d2, d3 = st.columns(3)
        d1.download_button(_("backup_db"), db.backup_bytes(),
                           "confscan_backup.db",
                           "application/octet-stream",
                           use_container_width=True)
        if d2.button(_("clear_core_cache"), use_container_width=True):
            n = db.clear_core_cache()
            notify(_("cleared_n").format(n))
            refresh()
        ok_wipe = d3.checkbox(_("wipe_confirm"))
        if d3.button(_("delete_untracked"), disabled=not ok_wipe,
                     use_container_width=True):
            n = db.delete_untracked()
            notify(_("cleared_n").format(n))
            refresh()

    with st.expander(_("prune_title")):
        p1, p2 = st.columns(2)
        new_stale = p1.number_input(_("prune_stale"), 7, 365, prune_stale)
        new_expired = p2.number_input(_("prune_expired"), 7, 365, prune_expired)
        s1, s2 = st.columns(2)
        if s1.button(_("save_settings")):
            db.setting_set("prune_stale_days", int(new_stale))
            db.setting_set("prune_expired_days", int(new_expired))
            db.setting_set("default_topic", scan_topic)
            st.success(_("settings_saved"))
        if s2.button(_("prune_now")):
            n = db.prune(int(new_stale), int(new_expired))
            st.success(_("pruned_n").format(n))
            refresh()
        st.caption(_("db_stats").format(len(confs), len(tracked_confs)))

    st.divider()
    st.subheader(_("find_specific"))
    st.caption(_("find_hint"))
    fq1, fq2 = st.columns([3, 1])
    find_q = fq1.text_input("find_q", key="find_query",
                            label_visibility="collapsed",
                            placeholder="IMPACT, NeurIPS, ICONIP …")
    if fq2.button(_("find_btn"), use_container_width=True) and find_q.strip():
        with st.status(_("scan_running"), expanded=True) as status:
            found = find_conference(db, find_q.strip(), log=st.write)
            status.update(label=_("scan_done"), state="complete")
        if found:
            st.success(_("found_n").format(len(found)))
            st.dataframe(pd.DataFrame([{
                "Acronym": c.acronym, "Year": c.year, "Name": (c.name or "")[:80],
                "Country": c.country, "Deadline": c.paper_deadline or "TBD",
                "Link": c.link,
            } for c in found]), use_container_width=True, hide_index=True,
                column_config={"Link": st.column_config.LinkColumn("Link")})
            st.cache_data.clear()
            clear_score_cache()
        else:
            st.info(_("found_none"))

    st.divider()
    st.subheader(_("add_url_title"))
    st.caption(_("add_url_hint"))
    url = st.text_input("URL", key="manual_url",
                        placeholder="https://sites.google.com/...")
    if st.button(_("probe_btn")) and url:
        with st.spinner(_("fetching")):
            st.session_state.probe = probe_url(url)
            st.session_state.probe_url_val = url
    probe = st.session_state.get("probe", {})
    if probe.get("note"):
        st.warning(probe["note"])
    with st.form("manual_form"):
        f1, f2, f3 = st.columns(3)
        m_acro = f1.text_input("Acronym *", "")
        m_name = f2.text_input(_("name"), probe.get("name", ""))
        m_year = f3.number_input("Year", 2020, 2040,
                                 probe.get("year") or date.today().year)
        f4, f5, f6 = st.columns(3)
        m_deadline = f4.text_input(_("paper_dl") + " (yyyy-mm-dd)",
                                   probe.get("deadline", ""))
        m_country = f5.text_input(_("country"), "")
        m_fee = f6.text_input(_("fee"), probe.get("fee", ""))
        f7, f8 = st.columns(2)
        m_topics = f7.text_input(_("topics"), "")
        m_reg = f8.text_input(_("reg_link_lbl"), "")
        if st.form_submit_button(_("save_manual"), type="primary"):
            if not m_acro.strip():
                st.error(_("acronym_required"))
            else:
                conf = build_manual(
                    acronym=m_acro, name=m_name,
                    link=st.session_state.get("probe_url_val", url),
                    year=int(m_year), paper_deadline=m_deadline,
                    country=m_country, fee_text=m_fee, topics=m_topics,
                    reg_link=m_reg, target="Researcher / PhD student")
                db.upsert(conf)
                db.conn.commit()
                db.set_tracked(conf.key, True)
                st.session_state.pop("probe", None)
                st.success(_("manual_saved"))
                refresh()

# ============ TAB 5: HO SO CA NHAN ============
with tab_profile:
    if profile_filled < 7:
        st.caption(_("profile_progress").format(profile_filled)
                   + (" · " + _("profile_hint") if profile_filled == 0 else ""))

    # Widget trong st.form: label TINH theo ngon ngu, khong co so dem dong
    # -> dung binh thuong (khong can mirror pattern nhu widget bo loc).
    with st.form("profile_form"):
        pf1, pf2 = st.columns(2)
        p_role = pf1.selectbox(
            _("profile_role"), ROLES,
            index=ROLES.index(profile["role"])
            if profile["role"] in ROLES else ROLES.index("phd"),
            format_func=lambda r: _("role_" + r))
        p_fields = pf2.text_input(
            _("profile_fields"), value=", ".join(profile["fields"] or []),
            placeholder=_("profile_fields_ph"))

        country_pool = sorted({c.country for c in confs if c.country})
        if profile["country"] and profile["country"] not in country_pool:
            country_pool.append(profile["country"])
        country_pool = [""] + country_pool
        pf3, pf4 = st.columns(2)
        p_country = pf3.selectbox(
            _("profile_country"), country_pool,
            index=country_pool.index(profile["country"])
            if profile["country"] in country_pool else 0,
            format_func=lambda x: x if x else _("profile_country_any"))
        p_travel = pf4.radio(
            _("profile_travel"), TRAVELS,
            index=TRAVELS.index(profile["travel"])
            if profile["travel"] in TRAVELS else TRAVELS.index("international"),
            format_func=lambda v: _("travel_" + v))

        p_budget = st.slider(_("profile_budget"), 0, 2000,
                             value=int(profile["budget_usd"]), step=50)

        pf5, pf6 = st.columns(2)
        p_ambition = pf5.selectbox(
            _("profile_ambition"), AMBITIONS,
            index=AMBITIONS.index(profile["ambition"])
            if profile["ambition"] in AMBITIONS else AMBITIONS.index("B"),
            format_func=lambda a: _("profile_ambition_any") if a == "any" else a)
        lead_opts = [30, 45, 60, 90]
        p_lead = pf6.selectbox(
            _("profile_lead"), lead_opts,
            index=lead_opts.index(profile["lead_days"])
            if profile["lead_days"] in lead_opts else 1,
            format_func=lambda d: "{} {}".format(d, _("days_unit")))

        if st.form_submit_button(_("save_profile"), type="primary"):
            save_profile(db, {
                "version": DEFAULT_PROFILE["version"],
                "role": p_role,
                "fields": [f.strip().lower() for f in p_fields.split(",")
                           if f.strip()],
                "country": p_country,
                "travel": p_travel,
                "budget_usd": int(p_budget),
                "ambition": p_ambition,
                "lead_days": int(p_lead),
            })
            notify(_("profile_saved"))
            refresh()

    # ---- Khoi rieng tu: du lieu local, export/import/reset ho so ----
    # Flat-clean: panel Rieng tu PHANG — divider manh + tieu de dam, KHONG khung.
    st.divider()
    if True:
        st.markdown("**{}**".format(_("privacy_title")))
        st.caption(_("privacy_note").format(db.path))
        pv1, pv2, pv3 = st.columns(3)
        pv1.download_button(
            _("export_profile"),
            json.dumps(profile, ensure_ascii=False, indent=2).encode("utf-8"),
            "confscan_profile.json", "application/json",
            use_container_width=True)
        with pv2:
            up = st.file_uploader(_("import_profile"), type=["json"],
                                  key="profile_upload")
            if up is not None and st.button(_("import_apply"),
                                            key="profile_import_apply",
                                            use_container_width=True):
                try:
                    raw = json.loads(up.getvalue().decode("utf-8"))
                    if not isinstance(raw, dict):
                        raise ValueError("not a JSON object")
                    imp = {k: raw.get(k, v) for k, v in DEFAULT_PROFILE.items()}
                    if imp["role"] not in ROLES:
                        imp["role"] = DEFAULT_PROFILE["role"]
                    if imp["travel"] not in TRAVELS:
                        imp["travel"] = DEFAULT_PROFILE["travel"]
                    if imp["ambition"] not in AMBITIONS:
                        imp["ambition"] = DEFAULT_PROFILE["ambition"]
                    imp["fields"] = [str(f).strip().lower()
                                     for f in (imp["fields"] or [])
                                     if str(f).strip()]
                    imp["country"] = str(imp["country"] or "")
                    imp["budget_usd"] = min(2000, max(0, int(imp["budget_usd"])))
                    imp["lead_days"] = (int(imp["lead_days"])
                                        if imp["lead_days"] in (30, 45, 60, 90)
                                        else DEFAULT_PROFILE["lead_days"])
                    save_profile(db, imp)
                    notify(_("profile_imported"))
                    refresh()
                except (ValueError, TypeError, UnicodeDecodeError):
                    st.error(_("import_invalid"))
        if pv3.button(_("reset_profile"), key="profile_reset",
                      use_container_width=True):
            save_profile(db, dict(DEFAULT_PROFILE))
            notify(_("profile_reset_done"))
            refresh()

st.caption(_("footer"))
