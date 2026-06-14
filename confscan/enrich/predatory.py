"""Phat hien dau hieu hoi nghi 'san moi' (predatory conference).

Hai muc canh bao:
- "high": ten/to chuc khop danh sach cac don vi predatory da biet
- "caution": dau hieu kha nghi (ten om dom qua nhieu nganh khong lien quan...)

Luu y: day la heuristic ho tro, KHONG phai ket luan cuoi cung -
nguoi dung van nen tu kiem tra (thinkchecksubmit.org).
"""
import re
from typing import List

from ..models import Conference

# Cac to chuc / chuoi hoi nghi bi cong dong hoc thuat canh bao rong rai.
# Moi marker duoc compile thanh regex word-boundary (\b...\b) - KHONG match
# substring tran: "ited" tung khop ca "United"/"Accredited" (bom no cham).
KNOWN_PREDATORY = [
    "waset", "world academy of science",
    "omics", "omicsonline", "omics international", "omics group",
    "conferenceseries", "conference series llc",
    "scirp", "scientific research publishing",
    "iferp", "researchfora", "research fora",
    "iastem", "academicsworld", "academics world",
    "sciencefather", "science father",
    "isfter", "iraj", "ited", "the ired",
    "bit congress", "bit group",
    "eurasia research", "ssrn conference",  # chuoi to chuc hang loat
    "iier", "iser", "worldresearchsociety", "world research society",
    "academicconf", "wrfconference",
]


def _compile_marker(marker: str):
    """Marker -> regex \\b...\\b; marker nhieu tu cho phep khoang trang linh hoat."""
    return re.compile(
        r"\b" + r"\s+".join(re.escape(w) for w in marker.split()) + r"\b")


_PREDATORY_PATTERNS = [(m, _compile_marker(m)) for m in KNOWN_PREDATORY]

# Dau hieu kha nghi trong ten hoi nghi
SUSPICIOUS_PATTERNS = [
    # Om dom >= 3 nganh khong lien quan trong ten
    re.compile(
        r"(engineering|science|technology|management|business|humanities|"
        r"social|education|medicine|agriculture)"
    ),
]
MULTI_FIELD_THRESHOLD = 4  # >= 4 nganh khac nhau trong ten -> caution


def _check(conf: Conference):
    text = " ".join([conf.acronym, conf.name, conf.link]).lower()

    for marker, pattern in _PREDATORY_PATTERNS:
        if pattern.search(text):
            return "high", "Khop danh sach predatory: '{}'".format(marker)

    fields_found = set(SUSPICIOUS_PATTERNS[0].findall(conf.name.lower()))
    if len(fields_found) >= MULTI_FIELD_THRESHOLD:
        return "caution", "Ten om dom qua nhieu nganh: {}".format(
            ", ".join(sorted(fields_found)))

    # Co rank CORE/CCF thi gan nhu chac chan khong predatory
    return "", ""


MASS_SERIES_THRESHOLD = 5  # cung acronym xuat hien >= 5 dia diem trong 1 batch


def _mass_series_acronyms(confs: List[Conference]) -> dict:
    """Acronym to chuc hang loat nhieu thanh pho - dac trung predatory series."""
    cities = {}
    for c in confs:
        cities.setdefault(c.acronym.upper(), set()).add(
            (c.city or "?", c.event_start or c.date_text))
    return {a: len(s) for a, s in cities.items() if len(s) >= MASS_SERIES_THRESHOLD}


def flag_predatory(confs: List[Conference]) -> int:
    mass = _mass_series_acronyms(confs)
    flagged = 0
    for c in confs:
        if c.rank_core or c.rank_ccf:
            c.predatory, c.predatory_reason = "", ""
            continue
        level, reason = _check(c)
        if not level and c.acronym.upper() in mass:
            level = "caution"
            reason = "To chuc hang loat: {} dia diem/dot trong 1 lan quet".format(
                mass[c.acronym.upper()])
        c.predatory, c.predatory_reason = level, reason
        if level:
            flagged += 1
    return flagged
