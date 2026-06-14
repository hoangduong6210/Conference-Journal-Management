"""Luu tru SQLite: cache ket qua quet, trang thai theo doi (tracked) va prune.

Quy tac vong doi:
- Conf duoc THEO DOI (tracked=1): giu vinh vien cho den khi user tu xoa.
- Conf KHONG theo doi: bi 'day lui' boi cac lan quet sau - prune() xoa nhung
  conf lau khong con xuat hien trong ket qua quet / da het han qua lau.
"""
import json
import os
import sqlite3
from datetime import date
from typing import List, Optional

from .models import Conference, _norm_acronym

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(_PROJECT_ROOT, "data", "confscan.db")

_COLUMNS = [
    "key", "source", "acronym", "name", "year", "topics", "sub", "link",
    "abstract_deadline", "paper_deadline", "notification",
    "event_start", "event_end", "date_text", "city", "country", "region",
    "rank_core", "rank_ccf", "fee_text", "reg_link", "reg_open", "target", "process",
    "predatory", "predatory_reason",
    "dblp_papers", "dblp_editions", "dblp_since",
    "tracked", "tracked_at", "last_seen",
]
_INT_COLS = {"year", "tracked", "dblp_papers", "dblp_editions", "dblp_since"}
# Cac field do DB/user quan ly - scan khong duoc ghi de
_DB_MANAGED = {"tracked", "tracked_at"}


class Database:
    def __init__(self, path: str = DEFAULT_DB):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        cols = ", ".join(
            "{} {}".format(c, "INTEGER" if c in _INT_COLS else "TEXT")
            for c in _COLUMNS
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS conferences ({}, PRIMARY KEY (key))".format(cols)
        )
        # Migration: them cot moi neu DB cu chua co
        existing = {r["name"] for r in
                    self.conn.execute("PRAGMA table_info(conferences)")}
        for c in _COLUMNS:
            if c not in existing:
                ctype = "INTEGER DEFAULT 0" if c in _INT_COLS else "TEXT DEFAULT ''"
                self.conn.execute(
                    "ALTER TABLE conferences ADD COLUMN {} {}".format(c, ctype))
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS core_cache (acronym TEXT PRIMARY KEY, payload TEXT)"
        )
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)"
        )
        self.conn.commit()

    # ---------------- conferences ----------------
    def upsert(self, conf: Conference, stamp_seen: bool = True) -> None:
        """Ghi de nhung khong xoa thong tin cu: chi cap nhat field khong rong.
        Field do user quan ly (tracked...) khong bi scan ghi de."""
        existing = self.conn.execute(
            "SELECT * FROM conferences WHERE key = ?", (conf.key,)
        ).fetchone()
        new = conf.to_dict()
        if stamp_seen:
            new["last_seen"] = date.today().isoformat()
        if existing:
            merged = dict(existing)
            for k, v in new.items():
                if k in _DB_MANAGED:
                    continue
                if v not in ("", None):
                    merged[k] = v
            new = merged
        values = [new.get(c, 0 if c in _INT_COLS else "") for c in _COLUMNS]
        placeholders = ", ".join("?" for _ in _COLUMNS)
        self.conn.execute(
            "INSERT OR REPLACE INTO conferences ({}) VALUES ({})".format(
                ", ".join(_COLUMNS), placeholders
            ),
            values,
        )

    def upsert_many(self, confs: List[Conference]) -> None:
        for c in confs:
            self.upsert(c)
        self.conn.commit()

    def all(self) -> List[Conference]:
        rows = self.conn.execute("SELECT * FROM conferences").fetchall()
        return [Conference.from_dict(dict(r)) for r in rows]

    def tracked(self) -> List[Conference]:
        rows = self.conn.execute(
            "SELECT * FROM conferences WHERE tracked = 1").fetchall()
        return [Conference.from_dict(dict(r)) for r in rows]

    def count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM conferences").fetchone()[0]

    def get(self, key: str) -> Optional[Conference]:
        row = self.conn.execute(
            "SELECT * FROM conferences WHERE key = ?", (key,)).fetchone()
        return Conference.from_dict(dict(row)) if row else None

    # ---------------- theo doi / giỏ ----------------
    def set_tracked(self, key: str, tracked: bool) -> None:
        self.conn.execute(
            "UPDATE conferences SET tracked = ?, tracked_at = ? WHERE key = ?",
            (1 if tracked else 0,
             date.today().isoformat() if tracked else "", key))
        self.conn.commit()

    def delete(self, key: str) -> None:
        self.conn.execute("DELETE FROM conferences WHERE key = ?", (key,))
        self.conn.commit()

    def update_fields(self, key: str, **fields) -> None:
        sets = ", ".join("{} = ?".format(k) for k in fields)
        self.conn.execute(
            "UPDATE conferences SET {} WHERE key = ?".format(sets),
            list(fields.values()) + [key])
        self.conn.commit()

    def prune(self, stale_days: int = 30, expired_days: int = 60) -> int:
        """Xoa conf KHONG theo doi da 'bi day lui':
        - khong con xuat hien trong cac lan quet >= stale_days, HOAC
        - deadline da qua > expired_days.
        Conf tracked=1 khong bao gio bi xoa o day."""
        cur = self.conn.execute(
            """DELETE FROM conferences WHERE tracked = 0 AND (
                 (last_seen != '' AND last_seen < date('now', ?)) OR
                 (paper_deadline != '' AND paper_deadline < date('now', ?))
               )""",
            ("-{} days".format(stale_days), "-{} days".format(expired_days)))
        self.conn.commit()
        return cur.rowcount

    def dedup_fuzzy(self) -> int:
        """Gop cac ban ghi gan-trung: cung nam + acronym CHUAN HOA giong nhau
        (strip dau cau nhu models._norm_acronym) — vd key cu "ICMIT-::2026"
        (truoc khi scanner-dev chuan hoa tu nguon) vs "ICMIT::2026".

        Quy tac merge (ton trong nguyen tac tracked bat kha xam pham):
        - Ban giu lai = ban co key dung chuan; neu khong co thi uu tien ban
          tracked=1, roi ban dau tien.
        - Moi field khong rong tu cac ban du duoc dien vao cho field rong cua
          ban giu (field khong rong cua ban giu thang).
        - Chi can MOT ban tracked=1 thi ban giu lai tracked=1 (tracked_at lay
          gia tri khong rong dau tien).
        Tra ve so ban ghi du da xoa (so ban bi gop).
        """
        rows = [dict(r) for r in
                self.conn.execute("SELECT * FROM conferences").fetchall()]
        groups = {}
        for r in rows:
            canon = "{}::{}".format(
                _norm_acronym(r.get("acronym") or "").upper(),
                r.get("year") or "")
            groups.setdefault(canon, []).append(r)
        merged_total = 0
        for canon, members in groups.items():
            if len(members) < 2:
                continue
            keeper = next((m for m in members if m["key"] == canon), None)
            if keeper is None:
                keeper = next((m for m in members if m.get("tracked")),
                              members[0])
            merged = dict(keeper)
            for m in members:
                if m is keeper:
                    continue
                for k, v in m.items():
                    if k in ("key", "tracked", "tracked_at"):
                        continue
                    if v not in ("", None) and merged.get(k) in ("", None):
                        merged[k] = v
            merged["key"] = canon
            merged["acronym"] = _norm_acronym(merged.get("acronym") or "")
            merged["tracked"] = max(int(m.get("tracked") or 0)
                                    for m in members)
            if not merged.get("tracked_at"):
                merged["tracked_at"] = next(
                    (m.get("tracked_at") for m in members
                     if m.get("tracked_at")), "")
            for m in members:
                self.conn.execute("DELETE FROM conferences WHERE key = ?",
                                  (m["key"],))
            values = [merged.get(c, 0 if c in _INT_COLS else "")
                      for c in _COLUMNS]
            self.conn.execute(
                "INSERT OR REPLACE INTO conferences ({}) VALUES ({})".format(
                    ", ".join(_COLUMNS), ", ".join("?" * len(_COLUMNS))),
                values)
            merged_total += len(members) - 1
        self.conn.commit()
        return merged_total

    # ---------------- quan ly du lieu (user toan quyen) ----------------
    def clear_core_cache(self) -> int:
        cur = self.conn.execute("DELETE FROM core_cache")
        self.conn.commit()
        return cur.rowcount

    def delete_untracked(self) -> int:
        """Xoa SACH moi conf khong theo doi (gio ⭐ giu nguyen)."""
        cur = self.conn.execute("DELETE FROM conferences WHERE tracked = 0")
        self.conn.commit()
        return cur.rowcount

    def backup_bytes(self) -> bytes:
        """Snapshot .db an toan de download - khoi phuc bang cach chep de
        nguoc vao data/confscan.db."""
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            dest = sqlite3.connect(tmp)
            self.conn.backup(dest)
            dest.close()
            with open(tmp, "rb") as f:
                return f.read()
        finally:
            os.remove(tmp)

    def file_size(self) -> int:
        try:
            return os.path.getsize(self.path)
        except OSError:
            return 0

    # ---------------- settings ----------------
    def setting_get(self, key: str, default=None):
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def setting_set(self, key: str, value) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, json.dumps(value)))
        self.conn.commit()

    # ---------------- cache tra cuu CORE portal ----------------
    def core_cache_get(self, acronym: str) -> Optional[dict]:
        row = self.conn.execute(
            "SELECT payload FROM core_cache WHERE acronym = ?", (acronym.upper(),)
        ).fetchone()
        return json.loads(row["payload"]) if row else None

    def core_cache_set(self, acronym: str, payload: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO core_cache (acronym, payload) VALUES (?, ?)",
            (acronym.upper(), json.dumps(payload)),
        )
        self.conn.commit()

    def close(self):
        self.conn.close()
