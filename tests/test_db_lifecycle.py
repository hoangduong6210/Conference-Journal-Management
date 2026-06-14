# -*- coding: utf-8 -*-
"""Bat bien vong doi DB (nguyen tac so 1 cua doi data-qa):

(a) tracked=1 BAT KHA XAM PHAM: song sot prune() moi tham so va delete_untracked()
(b) upsert tu scan KHONG ghi de field _DB_MANAGED (tracked/tracked_at)
(c) upsert merge: field moi khong rong ghi de, field rong giu gia tri cu
(d) migration: DB cu thieu cot -> mo lai bang Database tu ALTER, khong vo
(e) prune xoa untracked stale/het han dung logic; GIU conf chua ro deadline
(f) dedup_fuzzy gop ban ghi gan-trung (cung nam, acronym chuan hoa giong nhau)

Chay: py -m pytest tests/ -q
"""
import os
import sqlite3
import sys
from datetime import date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database, _COLUMNS, _DB_MANAGED
from confscan.models import Conference


def _iso(days_ago):
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _conf(acronym, year=2026, **kw):
    return Conference(source="wikicfp", acronym=acronym, year=year, **kw)


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    yield d
    d.close()


# ---------- (a) tracked=1 bat kha xam pham ----------

def test_tracked_survives_prune_all_params(db):
    c = _conf("KEEP", paper_deadline=_iso(500))   # het han tu rat lau
    db.upsert(c)
    db.conn.commit()
    db.set_tracked(c.key, True)
    # stamp last_seen ve qua khu xa de chac chan dinh ca nhanh stale
    db.update_fields(c.key, last_seen=_iso(500))
    for stale, expired in [(30, 60), (0, 0), (1, 1), (365, 365)]:
        assert db.prune(stale_days=stale, expired_days=expired) == 0
        assert db.get(c.key) is not None, \
            "tracked=1 bi prune(stale={}, expired={})".format(stale, expired)


def test_tracked_survives_delete_untracked(db):
    keep = _conf("KEEP")
    drop = _conf("DROP")
    db.upsert_many([keep, drop])
    db.set_tracked(keep.key, True)
    deleted = db.delete_untracked()
    assert deleted == 1
    assert db.get(keep.key) is not None
    assert db.get(drop.key) is None


# ---------- (b) scan khong ghi de _DB_MANAGED ----------

def test_upsert_does_not_overwrite_tracked(db):
    c = _conf("TRK", name="Tracked Conf")
    db.upsert(c)
    db.conn.commit()
    db.set_tracked(c.key, True)
    tracked_at = db.get(c.key).tracked_at
    assert db.get(c.key).tracked == 1
    assert tracked_at != ""

    # lan quet sau tra ve cung conf: object scan luon co tracked=0/tracked_at=""
    rescan = _conf("TRK", name="Tracked Conf v2")
    assert rescan.tracked == 0
    db.upsert(rescan)
    db.conn.commit()

    after = db.get(c.key)
    assert after.tracked == 1, "scan ghi de tracked!"
    assert after.tracked_at == tracked_at, "scan ghi de tracked_at!"
    assert after.name == "Tracked Conf v2"  # field thuong van duoc cap nhat


def test_db_managed_set_matches_expectation():
    # canh bao som neu ai do them/bot field do DB quan ly
    assert _DB_MANAGED == {"tracked", "tracked_at"}


# ---------- (c) upsert merge khong xoa thong tin cu ----------

def test_upsert_merge_nonempty_wins_empty_keeps(db):
    old = _conf("MRG", name="Old Name", fee_text="$100", city="Hanoi",
                paper_deadline="2026-09-01")
    db.upsert(old)
    db.conn.commit()

    new = _conf("MRG", name="New Name", fee_text="", city="",
                paper_deadline="2026-10-01")
    db.upsert(new)
    db.conn.commit()

    got = db.get(old.key)
    assert got.name == "New Name"               # khong rong -> ghi de
    assert got.paper_deadline == "2026-10-01"   # khong rong -> ghi de
    assert got.fee_text == "$100"               # rong -> giu cu
    assert got.city == "Hanoi"                  # rong -> giu cu


def test_upsert_stamps_last_seen(db):
    c = _conf("SEEN")
    db.upsert(c)
    db.conn.commit()
    assert db.get(c.key).last_seen == date.today().isoformat()
    c2 = _conf("NOSTAMP")
    db.upsert(c2, stamp_seen=False)
    db.conn.commit()
    assert db.get(c2.key).last_seen == ""


# ---------- (d) migration ALTER tu dong ----------

def test_migration_adds_missing_columns(tmp_path):
    path = str(tmp_path / "old.db")
    conn = sqlite3.connect(path)
    # DB "doi cu": chi co vai cot dau, thieu phan lon cot hien tai
    conn.execute(
        "CREATE TABLE conferences (key TEXT PRIMARY KEY, source TEXT, "
        "acronym TEXT, name TEXT, year INTEGER)")
    conn.execute(
        "INSERT INTO conferences VALUES ('OLD::2024', 'wikicfp', 'OLD', "
        "'Legacy Conf', 2024)")
    conn.commit()
    conn.close()

    db = Database(path)   # phai tu ALTER them cot moi, khong raise
    try:
        existing = {r["name"] for r in
                    db.conn.execute("PRAGMA table_info(conferences)")}
        assert set(_COLUMNS) <= existing, "migration thieu cot"
        # ban ghi cu van doc duoc, cot moi co default hop le
        old = db.get("OLD::2024")
        assert old is not None
        assert old.name == "Legacy Conf"
        assert old.tracked == 0
        assert old.fee_text == ""
        # va van upsert/track binh thuong sau migration
        db.upsert(_conf("NEW"))
        db.conn.commit()
        db.set_tracked("OLD::2024", True)
        assert db.get("OLD::2024").tracked == 1
        assert db.count() == 2
    finally:
        db.close()


def test_reopen_existing_db_is_stable(tmp_path):
    path = str(tmp_path / "stable.db")
    db1 = Database(path)
    db1.upsert(_conf("STAY"))
    db1.conn.commit()
    db1.close()
    db2 = Database(path)   # mo lai: schema da du -> khong ALTER, khong vo
    try:
        assert db2.count() == 1
        assert db2.get("STAY::2026") is not None
    finally:
        db2.close()


# ---------- (e) prune dung logic ----------

def test_prune_deletes_stale_untracked(db):
    stale = _conf("STALE")
    fresh = _conf("FRESH")
    db.upsert_many([stale, fresh])
    db.update_fields(stale.key, last_seen=_iso(40))   # > 30 ngay khong thay
    assert db.prune(stale_days=30, expired_days=60) == 1
    assert db.get(stale.key) is None
    assert db.get(fresh.key) is not None


def test_prune_deletes_expired_untracked(db):
    expired = _conf("EXPIRED", paper_deadline=_iso(90))   # qua han > 60 ngay
    recent = _conf("RECENT", paper_deadline=_iso(10))     # moi qua han 10 ngay
    db.upsert_many([expired, recent])
    assert db.prune(stale_days=30, expired_days=60) == 1
    assert db.get(expired.key) is None
    assert db.get(recent.key) is not None


def test_prune_keeps_unknown_deadline(db):
    # Conf chua ro deadline (paper_deadline rong) va van duoc thay gan day:
    # KHONG bi prune — dung nguyen tac "khong trung phat thieu du lieu"
    unknown = _conf("NODL")
    db.upsert(unknown)   # last_seen = hom nay
    db.conn.commit()
    assert db.prune(stale_days=30, expired_days=60) == 0
    assert db.get(unknown.key) is not None


def test_prune_rowcount_and_combined(db):
    confs = [
        _conf("GONE1"),                              # stale (last_seen cu)
        _conf("GONE2", paper_deadline=_iso(100)),    # expired
        _conf("LIVE", paper_deadline=_iso(-30)),     # deadline tuong lai
    ]
    db.upsert_many(confs)
    db.update_fields("GONE1::2026", last_seen=_iso(45))
    assert db.prune() == 2
    assert {c.acronym for c in db.all()} == {"LIVE"}


# ---------- (f) dedup_fuzzy ----------

def _insert_raw(db, key, acronym, year=2026, **fields):
    """Chen ban ghi THO (bypass Conference.__post_init__ chuan hoa acronym)
    — mo phong ban ghi cu trong DB truoc khi scanner-dev chuan hoa tu nguon."""
    row = {"key": key, "source": "university", "acronym": acronym,
           "year": year}
    row.update(fields)
    cols = list(row)
    db.conn.execute(
        "INSERT INTO conferences ({}) VALUES ({})".format(
            ", ".join(cols), ", ".join("?" * len(cols))),
        [row[c] for c in cols])
    db.conn.commit()


def test_dedup_fuzzy_merges_punctuation_variant(db):
    # ban ghi cu key "ICMIT-::2026" (acronym chua chuan hoa) co fee_text
    _insert_raw(db, "ICMIT-::2026", "ICMIT-", fee_text="$300",
                city="Singapore", tracked=0)
    # ban ghi moi key chuan, co name nhung thieu fee/city
    db.upsert(_conf("ICMIT", name="Int Conf on Management of Innovation"))
    db.conn.commit()
    assert db.count() == 2

    assert db.dedup_fuzzy() == 1
    assert db.count() == 1
    kept = db.get("ICMIT::2026")
    assert kept is not None
    assert db.get("ICMIT-::2026") is None
    # union field khong rong tu ca hai ban
    assert kept.name == "Int Conf on Management of Innovation"  # ban giu thang
    assert kept.fee_text == "$300"        # dien tu ban du
    assert kept.city == "Singapore"


def test_dedup_fuzzy_tracked_wins(db):
    # ban du tracked=1 — ban giu lai PHAI tracked=1 (bat kha xam pham)
    _insert_raw(db, "TRKD.::2026", "TRKD.", tracked=1,
                tracked_at="2026-06-01")
    db.upsert(_conf("TRKD", name="Tracked Dup Conf"))
    db.conn.commit()
    assert db.dedup_fuzzy() == 1
    kept = db.get("TRKD::2026")
    assert kept.tracked == 1, "dedup lam mat tracked!"
    assert kept.tracked_at == "2026-06-01"
    assert kept.name == "Tracked Dup Conf"


def test_dedup_fuzzy_keeper_field_wins_nonempty(db):
    _insert_raw(db, "DUPX_::2026", "DUPX_", name="Old Name", country="UK")
    db.upsert(_conf("DUPX", name="New Name"))
    db.conn.commit()
    db.dedup_fuzzy()
    kept = db.get("DUPX::2026")
    assert kept.name == "New Name"     # field khong rong cua ban giu thang
    assert kept.country == "UK"        # field rong duoc dien tu ban du


def test_dedup_fuzzy_no_canonical_key_normalizes(db):
    # ca hai ban deu key "ban" — ban tracked duoc giu va key chuan hoa lai
    _insert_raw(db, "ABC-::2026", "ABC-", name="A Conf")
    _insert_raw(db, "ABC.::2026", "ABC.", tracked=1, fee_text="$10")
    assert db.dedup_fuzzy() == 1
    kept = db.get("ABC::2026")
    assert kept is not None
    assert kept.tracked == 1
    assert kept.acronym == "ABC"
    assert kept.name == "A Conf"
    assert kept.fee_text == "$10"


def test_dedup_fuzzy_no_duplicates_noop(db):
    db.upsert_many([_conf("AAA"), _conf("BBB"), _conf("AAA", year=2027)])
    assert db.dedup_fuzzy() == 0      # khac nam / khac acronym: khong gop
    assert db.count() == 3
