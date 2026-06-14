"""Tien ich parse ngay thang."""
import re
from datetime import date, datetime
from typing import Optional

_DATE_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d %b %Y",
    "%d %B %Y",
]


def parse_date(text: str) -> Optional[date]:
    """Parse nhieu dinh dang ngay; tra ve None neu khong parse duoc / TBD."""
    if not text:
        return None
    text = str(text).strip()
    if not text or text.upper() in ("TBD", "TBA", "N/A", "NONE"):
        return None
    # Bo phan timezone kieu 'AoE' / '(AoE)' neu co
    text = re.sub(r"\s*\(?(AoE|UTC[+-]?\d{0,2})\)?\s*$", "", text, flags=re.I).strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # Thu lay rieng phan yyyy-mm-dd o dau chuoi
    m = re.match(r"(\d{4}-\d{2}-\d{2})", text)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            pass
    return None


def iso(text: str) -> str:
    """Chuan hoa chuoi ngay ve ISO yyyy-mm-dd, hoac '' neu khong parse duoc."""
    d = parse_date(text)
    return d.isoformat() if d else ""


def days_left(iso_date: str) -> Optional[int]:
    d = parse_date(iso_date)
    if d is None:
        return None
    return (d - date.today()).days


def extract_year(text: str) -> Optional[int]:
    m = re.search(r"\b(20\d{2})\b", text or "")
    return int(m.group(1)) if m else None
