"""Export danh sach conference ra Excel / CSV.

Header cot duoc i18n hoa: COLUMNS giu (field, i18n_key), label thuc te
lay qua confscan.i18n.t(lang, key) -> bang/export hien dung ngon ngu UI.
"""
from typing import List

import pandas as pd

from .i18n import t
from .models import Conference
from .utils import days_left

# (field trong Conference.to_dict, i18n key cua label cot)
COLUMNS = [
    ("acronym", "col_acronym"),
    ("year", "col_year"),
    ("name", "col_name"),
    ("rank_core", "col_core"),
    ("rank_ccf", "col_ccf"),
    ("region", "col_region"),
    ("country", "col_country"),
    ("city", "col_city"),
    ("paper_deadline", "col_paper_dl"),
    ("abstract_deadline", "col_abstract_dl"),
    ("days_left", "col_days_left"),
    ("date_text", "col_event_date"),
    ("topics", "col_topics"),
    ("target", "col_target"),
    ("process", "col_process"),
    ("notification", "col_notification"),
    ("fee_text", "col_fee"),
    ("reg_link", "col_reg_link"),
    ("reg_open", "col_reg_open"),
    ("predatory", "col_warn"),
    ("predatory_reason", "col_warn_reason"),
    ("link", "col_link"),
    ("source", "col_source"),
]


def to_dataframe(confs: List[Conference], lang: str = "vi") -> pd.DataFrame:
    labels = {field: t(lang, key) for field, key in COLUMNS}
    rows = []
    for c in confs:
        d = c.to_dict()
        d["days_left"] = days_left(c.best_deadline)
        rows.append({labels[field]: d.get(field, "") for field, _key in COLUMNS})
    return pd.DataFrame(rows, columns=[labels[field] for field, _key in COLUMNS])


def export_file(confs: List[Conference], path: str, lang: str = "vi") -> str:
    df = to_dataframe(confs, lang=lang)
    if path.lower().endswith(".csv"):
        df.to_csv(path, index=False, encoding="utf-8-sig")
    else:
        if not path.lower().endswith(".xlsx"):
            path += ".xlsx"
        df.to_excel(path, index=False, sheet_name="Conferences")
    return path
