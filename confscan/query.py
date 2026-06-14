"""Loc va sap xep danh sach conference - dung chung cho CLI va web."""
import re
from functools import lru_cache
from typing import List, Optional

from .models import Conference, tier_sort_value
from .regions import region_sort_value
from .utils import days_left

# ---------------- Cache hot-path scoring (Sprint 5) ----------------
# Cac ham scoring/parse phi la THUAN (pure) nhung nhan dataclass Conference
# (khong hashable) nen khong dung lru_cache truc tiep. Ta cache thu cong theo
# key on dinh cua conf:
#   - recommend_score: key (c.key, mode)
#   - fee_category:    key  c.key   (chi phu thuoc c.fee_text trong 1 phien)
#   - personalized_score (profile.py): key (c.key, profile_signature)
# Cache song o muc module; ui-dev goi clear_score_cache() khi DB reload / profile
# doi (luc st.cache_data.clear()). Trong 1 phien, neu conf cung key doi field
# (hiem) thi chap nhan — uu tien don gian + dung trong 1 phien (theo PM).
_RECO_CACHE = {}        # (c.key, mode) -> int
_FEE_CACHE = {}         # c.key -> str (bucket)
# Cache cho personalized_score do profile.py dung chung (tranh import vong):
PERSONAL_CACHE = {}     # (c.key, profile_signature) -> int
# Cache cho journal_score (Sprint 6): (j.key, j_signature, profile_signature)
JOURNAL_CACHE = {}      # -> float (diem chinh + epsilon tie-break SJR)


def clear_score_cache() -> None:
    """Xoa moi cache scoring/fee. Goi khi DB reload hoac profile doi
    (ui-dev goi cung luc st.cache_data.clear())."""
    _RECO_CACHE.clear()
    _FEE_CACHE.clear()
    PERSONAL_CACHE.clear()
    JOURNAL_CACHE.clear()

_FEE_FREE = re.compile(r"\b(free|mien phi|miễn phí|免費|免费|waived|no\s+(registration\s+)?fee)\b", re.I)

# Ty gia gan dung ve USD - chi de phan bucket, khong phai so chinh xac
_CURRENCY_TO_USD = {
    "$": 1.0, "usd": 1.0, "us$": 1.0, "€": 1.1, "eur": 1.1, "£": 1.3,
    "gbp": 1.3, "jpy": 1 / 150.0, "¥": 1 / 150.0, "vnd": 1 / 25000.0,
    "₫": 1 / 25000.0, "twd": 1 / 32.0, "nt$": 1 / 32.0, "krw": 1 / 1350.0,
    "sgd": 0.75, "aud": 0.65, "cny": 0.14, "rmb": 0.14, "inr": 1 / 84.0,
}
# Regex build tu _CURRENCY_TO_USD (nguon duy nhat — fees.py cung import bang nay)
# va nhan dau phan cach nghin: 50,000 / 2.000.000 / 50 000 (sua boi @scanner-dev,
# 2026-06-12, theo quyet dinh PM dong bo voi fees._MONEY)
_CUR_ALL = "|".join(re.escape(c.upper())
                    for c in sorted(_CURRENCY_TO_USD, key=len, reverse=True))
_CUR_SUFFIX = "|".join(
    re.escape(c.upper())
    for c in sorted(_CURRENCY_TO_USD, key=len, reverse=True)
    if c.isalpha() or c in ("₫", "¥"))
_FEE_NUM = r"\d{1,3}(?:[ .,]\d{3})+(?:[.,]\d{2})?|\d+(?:[.,]\d{1,2})?"
_FEE_PAIR = re.compile(
    r"(?:({cur})\s*({num}))|(?:({num})\s*({suf})(?![A-Za-z]))".format(
        cur=_CUR_ALL, num=_FEE_NUM, suf=_CUR_SUFFIX), re.I)

# Cac bucket phi (uoc luong USD): free / <300 / 300-600 / >600 / unknown
FEE_BUCKETS = ["free", "lt300", "b300_600", "gt600", "unknown"]


def _fee_usd(txt: str):
    m = _FEE_PAIR.search(txt)
    if not m:
        return None
    cur = (m.group(1) or m.group(4) or "").lower()
    num = (m.group(2) or m.group(3) or "").replace(" ", "")
    # "2.000.000" = dau cham phan cach nghin (kieu VN/EU) -> bo het dau cham;
    # con lai dau phay luon la phan cach nghin ("50,000" / "50,000.00")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num):
        num = num.replace(".", "")
    num = num.replace(",", "")
    try:
        val = float(num)
    except ValueError:
        return None
    return val * _CURRENCY_TO_USD.get(cur, 1.0)


def fee_category(c: Conference) -> str:
    """Bucket phi tu fee_text tu do (uoc luong USD, chi de loc).
    Memoize theo fee_text — fee_category CHI phu thuoc fee_text nen day la
    key chinh xac tuyet doi (khong va cham du conf cung key doi field)."""
    k = c.fee_text or ""
    cached = _FEE_CACHE.get(k)
    if cached is not None:
        return cached
    cached = _fee_category_compute(c)
    _FEE_CACHE[k] = cached
    return cached


def _fee_category_compute(c: Conference) -> str:
    txt = (c.fee_text or "").strip()
    if not txt:
        return "unknown"
    if _FEE_FREE.search(txt):
        return "free"
    usd = _fee_usd(txt)
    if usd is None:
        return "unknown"
    if usd < 1:
        return "free"
    if usd < 300:
        return "lt300"
    if usd <= 600:
        return "b300_600"
    return "gt600"


def filter_confs(
    confs: List[Conference],
    regions: Optional[List[str]] = None,
    countries: Optional[List[str]] = None,
    tiers: Optional[List[str]] = None,
    sources: Optional[List[str]] = None,
    years: Optional[List[int]] = None,
    fee_cats: Optional[List[str]] = None,
    topic: str = "",
    max_days_left: Optional[int] = None,
    min_days_left: Optional[int] = 0,
    hide_predatory: bool = False,
    only_ranked: bool = False,
    tracked_only: bool = False,
    student_friendly: bool = False,
) -> List[Conference]:
    out = []
    regions_l = [r.lower() for r in regions] if regions else None
    countries_l = [r.lower() for r in countries] if countries else None
    tiers_u = [t.upper() for t in tiers] if tiers else None
    sources_l = [s.lower() for s in sources] if sources else None
    topic_l = topic.lower().strip()
    # _topic_terms(topic_l) khong doi giua cac vong -> tinh 1 lan.
    topic_terms = _topic_terms(topic_l) if topic_l else None
    # days_left chi can khi co loc deadline (min co default 0 -> luon co mat,
    # nhung neu min=None va max=None thi khoi tinh).
    need_dl = min_days_left is not None or max_days_left is not None

    for c in confs:
        if regions_l and c.region.lower() not in regions_l:
            continue
        if countries_l and (c.country or "").lower() not in countries_l:
            continue
        if sources_l and c.source.lower() not in sources_l:
            continue
        if years and c.year not in years:
            continue
        # Tinh fee_category toi da 1 lan / conf (memoize cung bao ve, day la
        # vi mo tranh tra cache lap; chi tinh khi co nhanh dung den).
        fcat = None
        if fee_cats is not None or student_friendly:
            fcat = fee_category(c)
        if fee_cats and fcat not in fee_cats:
            continue
        if tracked_only and not c.tracked:
            continue
        if student_friendly and not (
                student_support(c)
                or fcat in ("free", "lt300")
                # Su kien do truong dai hoc to chuc / them tay: mac dinh
                # coi la SV tiep can duoc (thuong free/re) du chua ro phi
                or c.source in ("university", "manual")):
            continue
        rank = (c.rank_core or c.rank_ccf or "").upper()
        if tiers_u:
            # "UNRANKED" trong danh sach tier = chap nhan conf chua co rank
            if rank not in tiers_u and not ("UNRANKED" in tiers_u and not rank):
                continue
        if only_ranked and not rank:
            continue
        if topic_terms is not None:
            haystack = " ".join([c.acronym, c.name, c.topics, c.sub]).lower()
            if not any(term in haystack for term in topic_terms):
                continue
        if need_dl:
            dl = days_left(c.best_deadline)
            if min_days_left is not None:
                # Bo conf da het han nop bai (giu conf chua ro deadline)
                if dl is not None and dl < min_days_left:
                    continue
            # Gioi han deadline chi ap cho conf DA BIET deadline; conf chua ro
            # van giu (loai bang checkbox 'chi hien co deadline' neu muon)
            if max_days_left is not None and dl is not None and dl > max_days_left:
                continue
        if hide_predatory and c.predatory == "high":
            continue
        out.append(c)
    return out


# Tu dong nghia khi tim theo chu de - user go 'machine learning' phai khop
# duoc conf ghi 'AI'/'artificial intelligence' va nguoc lai
_TOPIC_SYNONYMS = {
    "machine learning": ["artificial intelligence", "ai", "deep learning",
                         "neural", "data mining"],
    "ai": ["artificial intelligence", "machine learning", "deep learning",
           "neural", "intelligent"],
    "artificial intelligence": ["ai", "machine learning", "deep learning"],
    "security": ["privacy", "cryptography", "crypto", "cyber", "forensics"],
    "software": ["software engineering", "programming", "se",
                 "ASE", "icse", "fse"],
    "education": ["teaching", "learning", "edtech", "pedagogy", "e-learning",
                  "教育", "giáo dục"],
    "data": ["database", "data mining", "big data", "data science",
             "analytics"],
    "network": ["networking", "communication", "wireless", "internet"],
    "engineering": ["mechanical", "electrical", "civil", "industrial",
                    "manufacturing", "mechatronics", "materials"],
    "tourism": ["hospitality", "travel", "tourism management", "hotel",
                "leisure", "du lịch", "觀光", "旅游"],
    "hospitality": ["tourism", "hotel", "hospitality management",
                    "service management"],
}


@lru_cache(maxsize=256)
def _topic_terms(topic: str) -> tuple:
    # Input la chuoi ngan, hashable -> lru_cache an toan (goi rat nhieu trong
    # filter_confs/_field_overlap). Tra tuple (immutable, an toan voi cache);
    # caller chi iterate nen tuple/list tuong duong.
    t = topic.lower().strip()
    return (t,) + tuple(_TOPIC_SYNONYMS.get(t, []))


_STUDENT_SUPPORT = re.compile(
    r"student|scholarship|travel grant|fee waiver|free|mien phi|miễn phí|"
    r"hoc bong|học bổng|獎學金|奖学金|学生|早鳥|早鸟", re.I)


_STUDENT_IN_NAME = re.compile(
    r"\b(student|undergraduate|postgraduate)\b|sinh\s*viên|学生|學生", re.I)


def student_support(c: Conference) -> bool:
    """Co bang chung ve ho tro SV/hoc bong/mien phi: tu du lieu phi/ghi chu
    lay tu web, hoac ten hoi nghi la su kien danh cho sinh vien."""
    if _STUDENT_SUPPORT.search(" ".join([c.fee_text or "", c.process or ""])):
        return True
    return bool(_STUDENT_IN_NAME.search(c.name or ""))


def _deadline_points(c: Conference) -> int:
    dl = days_left(c.best_deadline)
    if dl is None:
        return 5            # chua ro deadline: trung tinh
    if dl < 0:
        return 0            # da het han
    if dl < 7:
        return 2            # qua gap, kho kip viet bai
    if dl < 21:
        return 10
    if dl <= 120:
        return 25           # vung kha thi nhat: 3 tuan - 4 thang
    if dl <= 240:
        return 15
    return 8                # con qua xa


def recommend_score(c: Conference, mode: str = "top") -> int:
    """Diem 'de xuat hieu qua'.

    mode='top':  cho researcher san venue tot - tier cao quyet dinh.
    mode='easy': cho SV/nguoi san hoc bong - phi re/mien phi + ho tro SV
                 quyet dinh, tier chi la diem cong nho.

    Memoize theo (c.key, mode, signature) — ham thuan, goi hang nghin lan moi
    rerun. signature = cac field anh huong diem (tier/predatory/region/deadline
    + voi mode easy: fee_text/process/name cho fee+student_support) nen cache
    KHONG bao gio tra ket qua cu du conf cung key doi field trong 1 phien.
    """
    ck = (c.key, mode, _reco_signature(c, mode))
    cached = _RECO_CACHE.get(ck)
    if cached is not None:
        return cached
    cached = _recommend_score_compute(c, mode)
    _RECO_CACHE[ck] = cached
    return cached


def _reco_signature(c: Conference, mode: str) -> tuple:
    sig = (c.rank_core, c.rank_ccf, c.predatory, c.region, c.best_deadline)
    if mode == "easy":
        # mode easy con dung fee_category + student_support
        sig += (c.fee_text, c.process, c.name)
    return sig


def _recommend_score_compute(c: Conference, mode: str) -> int:
    tier = (c.rank_core or c.rank_ccf or "").strip().upper()
    if mode == "easy":
        score = {"A*": 8, "A": 10, "B": 12, "C": 12}.get(tier, 8)
        score += {"free": 30, "lt300": 20, "b300_600": 5,
                  "gt600": 0, "unknown": 3}[fee_category(c)]
        if student_support(c):
            score += 20
        score += _deadline_points(c)
        if c.predatory == "high":
            score -= 100
        elif c.predatory == "caution":
            score -= 15     # SV san hoc bong chap nhan rui ro cao hon chut
    else:
        score = {"A*": 50, "A": 40, "B": 25, "C": 15}.get(tier, 5)
        score += _deadline_points(c)
        if c.predatory == "high":
            score -= 100
        elif c.predatory == "caution":
            score -= 25

    if c.region in ("Europe", "Asia"):
        score += 5
    return score


def sort_confs(confs: List[Conference], mode: str = "region") -> List[Conference]:
    """mode='region': khu vuc (Au -> A) -> tier -> deadline gan nhat.
    mode='recommend': diem de xuat (top-tier) | mode='easy': diem de tham gia."""
    if mode == "recommend":
        return sorted(confs, key=lambda c: -recommend_score(c))
    if mode == "easy":
        return sorted(confs, key=lambda c: -recommend_score(c, mode="easy"))

    def sort_key(c: Conference):
        dl = days_left(c.best_deadline)
        return (
            region_sort_value(c.region),
            tier_sort_value(c),
            dl if dl is not None else 99999,
        )
    return sorted(confs, key=sort_key)


# ==================== Journal scoring + Lo trinh cong bo (Sprint 6) ====================
# Cac ham nhan Journal DUCK-TYPED (j.quartile, j.categories, j.apc_usd/apc_text,
# j.region, j.h_index, j.key, j.sjr) — KHONG import journals.py (circular:
# journals.py -> query.py). Khop linh vuc tai dung _topic_terms + map category
# Scimago -> topic key de "Artificial Intelligence" category khop "ai".

_QUARTILE_WEIGHT = {"Q1": 1.0, "Q2": 0.7, "Q3": 0.45, "Q4": 0.25, "": 0.4}
# Chia ti-le SJR de chuan hoa thanh epsilon tie-break trong [0, 0.99]: SJR
# journal thuc te ~0.1..25; chia 30 -> top journal ~0.8, KHONG cham 1.0.
_SJR_TIEBREAK_SCALE = 30.0
_QUARTILE_ORDER = {"Q1": 0, "Q2": 1, "Q3": 2, "Q4": 3, "": 4}

# Map ten category Scimago (chuan hoa lower) chua cac tu nay -> topic key cua
# _TOPIC_SYNONYMS, de category dai cua journal khop voi field/topic ngan gon.
# Giu NHE — chi cac nganh pho bien, tranh overfit.
_CATEGORY_TO_TOPIC = {
    "artificial intelligence": "ai",
    "machine learning": "machine learning",
    "computer vision": "ai",
    "natural language": "ai",
    "software": "software",
    "programming languages": "software",
    "information security": "security",
    "cryptography": "security",
    "computer networks": "network",
    "communication": "network",
    "database": "data",
    "information systems": "data",
    "education": "education",
    "tourism": "tourism",
    "hospitality": "hospitality",
    "leisure": "tourism",
}


def _category_terms(categories: str) -> set:
    """Tap tu khop linh vuc cho 1 chuoi categories journal: gom token tho
    (lower) + topic-key suy ra tu map Scimago -> topic. Dung de giao voi
    _topic_terms cua field/conf-topic."""
    cl = (categories or "").lower()
    terms = set()
    if not cl:
        return terms
    # token tho de khop truc tiep voi tu khoa field/topic (vd "tourism")
    for tok in re.split(r"[;,/]| and | - ", cl):
        tok = tok.strip()
        if tok:
            terms.add(tok)
    # them topic-key suy ra (vd "Artificial Intelligence" -> "ai")
    for needle, topic_key in _CATEGORY_TO_TOPIC.items():
        if needle in cl:
            terms.add(topic_key)
            # mo rong synonym cua topic-key de bat conf.topics ghi kieu khac
            terms.update(_topic_terms(topic_key))
    return terms


def _journal_field_overlap(j, fields) -> float:
    """Do khop linh vuc journal (categories) vs danh sach fields user (0..1).
    fields rong -> 0.5 trung tinh (giong _field_overlap conf)."""
    if not fields:
        return 0.5
    cats = (getattr(j, "categories", "") or "").lower()
    if not cats:
        return 0.0
    matched = 0
    for f in fields:
        if any(term in cats for term in _topic_terms(f)):
            matched += 1
    return matched / float(len(fields))


def _journal_apc_fit(j, budget: float) -> float:
    """APC-fit: journal re/free diem cao (tot cho SV). Tai dung apc_usd /
    apc_text duck-typed."""
    apc = getattr(j, "apc_usd", None)
    if apc is None:
        txt = (getattr(j, "apc_text", "") or "").lower()
        if re.search(r"\b(no apc|free|0 usd)\b", txt):
            return 1.0
        return 0.5              # chua ro APC -> trung tinh
    if apc <= 0:
        return 1.0
    if apc <= budget:
        return 1.0
    if apc <= budget * 1.5:
        return 0.4
    return 0.1


def _profile_sig_local(profile: dict) -> tuple:
    """Chu ky profile cho cache journal_score (chi field journal dung den:
    fields + budget). Dinh nghia LOCAL trong query.py de tranh import vong
    profile.py."""
    return (tuple(profile.get("fields") or []),
            float(profile.get("budget_usd", 800)))


def _journal_signature(j) -> tuple:
    """Field journal anh huong journal_score -> cache khong stale."""
    return (getattr(j, "quartile", ""), getattr(j, "categories", ""),
            getattr(j, "apc_usd", None), getattr(j, "apc_text", ""),
            getattr(j, "region", ""), getattr(j, "h_index", 0),
            getattr(j, "sjr", 0))


def journal_score(j, profile: dict) -> float:
    """Diem ca nhan hoa cho journal (0..100) — tuong tu personalized_score cua
    conference, de journal vao "✨ Danh cho ban".

    Blend = quartile-weight (Q1 cao nhat) + khop linh vuc (categories vs
    profile['fields']) + APC-fit (apc_usd vs budget_usd; journal re/free diem
    cao cho SV). Journal khong co dia diem du -> travel bo qua.

    Tra ve FLOAT trong [0, 100]: phan nguyen = diem chinh (band chat luong);
    phan thap phan (0..0.99) = TIE-BREAK theo SJR (journal SJR cao xep truoc
    trong CUNG diem chinh). Epsilon < 1.0 nen KHONG BAO GIO vuot band/diem
    chinh cua journal khac -> journal khac band van xep dung theo diem chinh
    truoc. Hien thi: caller lam tron/int (vd app.py chi dung lam sort key).

    Nhan Journal DUCK-TYPED (j.quartile/categories/apc_usd/apc_text/h_index/
    sjr/key) — KHONG import journals.py. Memoize theo (j.key, j_signature,
    profile_signature); clear_score_cache() xoa luon JOURNAL_CACHE.
    """
    ck = (getattr(j, "key", None), _journal_signature(j),
          _profile_sig_local(profile))
    cached = JOURNAL_CACHE.get(ck)
    if cached is not None:
        return cached
    cached = _journal_score_compute(j, profile)
    JOURNAL_CACHE[ck] = cached
    return cached


def _journal_score_compute(j, profile: dict) -> float:
    q_w = _QUARTILE_WEIGHT.get(getattr(j, "quartile", "") or "", 0.4)
    field = _journal_field_overlap(j, profile.get("fields") or [])
    apc = _journal_apc_fit(j, float(profile.get("budget_usd", 800)))
    # Trong so: chat luong (quartile) nang nhat, khop nganh quan trong,
    # APC-fit nhe hon (chu yeu loi cho SV ngan sach thap).
    score = 0.45 * q_w + 0.35 * field + 0.20 * apc
    main = float(int(round(min(max(score, 0.0), 1.0) * 100)))   # diem chinh 0..100
    # Tie-break SJR: epsilon trong [0, 0.99] cong vao phan thap phan -> on dinh
    # thu tu journal CUNG diem chinh (SJR cao len truoc) ma KHONG vuot band khac.
    try:
        sjr = float(getattr(j, "sjr", 0) or 0)
    except (TypeError, ValueError):
        sjr = 0.0
    eps = min(0.99, max(0.0, sjr / _SJR_TIEBREAK_SCALE))
    # Tong KHONG vuot 100: journal khac band van xep theo diem chinh truoc (eps<1
    # khong dong vao band lien ke). Truong hop hi huu main==100 (Q1 + khop nganh
    # tuyet doi + APC fit) -> eps bi cat de khong vuot 100; day la dinh thang,
    # cac journal duoi 100 deu duoc tach SJR binh thuong.
    return min(100.0, main + eps)


def _conf_topic_terms(conf) -> set:
    """Tap tu khop linh vuc cua 1 conference: topics/sub/name -> token + synonym
    + topic-key suy ra tu cum nhieu tu (vd "artificial intelligence" -> "ai").
    Dung de giao voi _category_terms cua journal (cung he quy chieu)."""
    terms = set()
    blob = " ".join([(getattr(conf, "topics", "") or ""),
                     (getattr(conf, "sub", "") or ""),
                     (getattr(conf, "name", "") or "")]).lower()
    for tok in re.split(r"[;,/]|\s+", blob):
        tok = tok.strip()
        if len(tok) >= 3:
            terms.add(tok)
            terms.update(_topic_terms(tok))
    # Cum nhieu tu trong text -> topic-key Scimago (vd "artificial intelligence"
    # -> "ai") de khop voi _category_terms journal (cung lay topic-key).
    for needle, topic_key in _CATEGORY_TO_TOPIC.items():
        if needle in blob:
            terms.add(topic_key)
            terms.update(_topic_terms(topic_key))
    return terms


def _share_field(conf_terms: set, journal_categories: str) -> bool:
    """Conf va journal cung linh vuc? Giao tap tu conf voi category-terms
    journal (token tho + topic-key Scimago)."""
    return bool(conf_terms & _category_terms(journal_categories))


def related_journals(conf, journals, top: int = 5):
    """Lo trinh cong bo: journal cung linh vuc voi 1 conference (de "gui ban mo
    rong toi tap chi Q1 cung nganh"). Khop conf.topics/sub/name <-> journal
    .categories qua _topic_terms/synonyms; uu tien Q1->Q4 roi SJR cao.

    conf + journals DUCK-TYPED. Tra toi da `top` journal."""
    cterms = _conf_topic_terms(conf)
    if not cterms:
        return []
    matched = [j for j in journals
               if _share_field(cterms, getattr(j, "categories", "") or "")]
    matched.sort(key=lambda j: (_QUARTILE_ORDER.get(getattr(j, "quartile", "")
                                                     or "", 4),
                                -(getattr(j, "sjr", 0) or 0)))
    return matched[:top]


def related_conferences(journal, confs, top: int = 5):
    """Lo trinh nguoc: hoi nghi cung linh vuc voi 1 journal. Khop journal
    .categories <-> conf.topics qua _topic_terms/synonyms; uu tien tier cao +
    deadline con han.

    journal + confs DUCK-TYPED. Tra toi da `top` conf."""
    jterms = _category_terms(getattr(journal, "categories", "") or "")
    if not jterms:
        return []
    matched = [c for c in confs if jterms & _conf_topic_terms(c)]

    def _key(c):
        tier = (getattr(c, "rank_core", "") or getattr(c, "rank_ccf", "")
                or "").strip().upper()
        tier_rank = {"A*": 0, "A": 1, "B": 2, "C": 3}.get(tier, 4)
        dl = days_left(getattr(c, "best_deadline", "") or "")
        # deadline con han (>=0) uu tien hon het han/khong ro; gan han len truoc
        if dl is None:
            dl_key = (1, 99999)         # khong ro -> sau con-han
        elif dl < 0:
            dl_key = (2, -dl)           # het han -> cuoi
        else:
            dl_key = (0, dl)
        return (tier_rank, dl_key)

    matched.sort(key=_key)
    return matched[:top]
