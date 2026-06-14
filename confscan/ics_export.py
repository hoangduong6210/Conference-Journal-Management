# -*- coding: utf-8 -*-
"""Export gio theo doi ra lich iCalendar (.ics) — thuan text, khong thu vien.

Moi conference co paper_deadline -> 1 VEVENT ca-ngay "[Deadline] ACRO 2026",
kem VALARM nhac truoc 7 ngay; co abstract_deadline -> them VEVENT "[Abstract]".
Add vao Google/Outlook Calendar la co nhac deadline.
"""
import re
from datetime import datetime, timezone
from typing import List, Optional

from .models import Conference

_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")


def _ics_date(iso: str) -> Optional[str]:
    """'2026-09-15' (hoac co duoi gio) -> '20260915'; None neu khong parse duoc."""
    m = _DATE_RE.match((iso or "").strip())
    return "".join(m.groups()) if m else None


def _next_day(yyyymmdd: str) -> str:
    from datetime import date, timedelta
    d = date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))
    return (d + timedelta(days=1)).strftime("%Y%m%d")


def _esc(text: str) -> str:
    """Escape ky tu dac biet theo RFC 5545 (TEXT)."""
    return (str(text or "").replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))


def _vevent(uid: str, day: str, summary: str, description: str,
            dtstamp: str) -> List[str]:
    return [
        "BEGIN:VEVENT",
        "UID:" + uid,
        "DTSTAMP:" + dtstamp,
        "DTSTART;VALUE=DATE:" + day,
        "DTEND;VALUE=DATE:" + _next_day(day),
        "SUMMARY:" + _esc(summary),
        "DESCRIPTION:" + _esc(description),
        "TRANSP:TRANSPARENT",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "DESCRIPTION:" + _esc(summary),
        "TRIGGER:-P7D",
        "END:VALARM",
        "END:VEVENT",
    ]


def basket_to_ics(confs: List[Conference]) -> str:
    """Sinh noi dung file .ics tu danh sach conference (gio theo doi)."""
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ConfScan//Deadline Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:ConfScan deadlines",
    ]
    for c in confs:
        title = "{} {}".format(c.acronym, c.year or "").strip()
        desc_parts = [p for p in [c.name, c.link] if p]
        desc = "\n".join(desc_parts)
        paper_day = _ics_date(c.paper_deadline)
        if paper_day:
            lines += _vevent(
                uid="{}-paper@confscan".format(c.key),
                day=paper_day,
                summary="[Deadline] {}".format(title),
                description=desc, dtstamp=dtstamp)
        abs_day = _ics_date(c.abstract_deadline)
        if abs_day:
            lines += _vevent(
                uid="{}-abstract@confscan".format(c.key),
                day=abs_day,
                summary="[Abstract] {}".format(title),
                description=desc, dtstamp=dtstamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
