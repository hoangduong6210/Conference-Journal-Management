# -*- coding: utf-8 -*-
"""Guard acronym trung trong apply_tiers (Sprint 2, hop thu @scanner-dev):

Bug goc: conf "ICDT" (tourism, UK) dinh CORE A cua ICDT = Int'l Conference on
Database Theory chi vi trung acronym. Guard: truoc khi gan rank theo acronym,
neu CA HAI phia co ten day du thi so khop mem ten (token co nghia trung nhau
sau khi bo stopword, fallback SequenceMatcher >=0.5 tren ten da bo stopword);
thieu ten bat ky ben nao -> hanh vi cu (van gan).

Chay: py -m pytest tests/test_tier_guard.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.enrich.tier import (_names_compatible, apply_tiers,
                                  build_rank_map)
from confscan.models import Conference


@pytest.fixture
def db(tmp_path):
    d = Database(str(tmp_path / "tier.db"))
    yield d
    d.close()


def _ranked(acronym, name, rank_core="A", rank_ccf="B", year=2027):
    return Conference(source="ccfddl", acronym=acronym, name=name, year=year,
                      rank_core=rank_core, rank_ccf=rank_ccf)


# ---------- _names_compatible ----------

def test_names_incompatible_icdt_tourism_vs_database_theory():
    assert not _names_compatible(
        "International Conference on Database Theory",
        "International Conference on Dark Tourism")
    # ten dai hon van phai bi chan (prefix chung "International Conference on")
    assert not _names_compatible(
        "International Conference on Database Theory",
        "International Conference on Destination Tourism and Hospitality "
        "Management")


def test_names_compatible_same_or_overlapping():
    assert _names_compatible(
        "Network and Distributed System Security Symposium",
        "Network and Distributed System Security Symposium")
    # >=1 tu co nghia trung la du
    assert _names_compatible(
        "AAAI Conference on Artificial Intelligence",
        "Conference on Artificial Intelligence")


def test_names_compatible_missing_name_keeps_old_behavior():
    assert _names_compatible("", "International Conference on Dark Tourism")
    assert _names_compatible("International Conference on Database Theory", "")
    assert _names_compatible("", "")


def test_names_compatible_fuzzy_plural_variants():
    # khong co token trung TUYET DOI (so it/so nhieu) -> fallback ratio cuu
    assert _names_compatible(
        "Symposium on Computer Network",
        "Symposium on Computer Networks")


# ---------- build_rank_map ----------

def test_build_rank_map_carries_source_name():
    m = build_rank_map([_ranked("ICDT", "International Conference on "
                                        "Database Theory")])
    assert m["ICDT"] == ("A", "B", "International Conference on Database Theory")


def test_build_rank_map_prefers_entry_with_name():
    named = _ranked("XYZ", "Some Real Name")
    unnamed = _ranked("XYZ", "", year=2026)
    # ban co ten khong bi ghi de boi ban khong ten (moi thu tu)
    assert build_rank_map([named, unnamed])["XYZ"][2] == "Some Real Name"
    assert build_rank_map([unnamed, named])["XYZ"][2] == "Some Real Name"


# ---------- apply_tiers voi guard ----------

def test_icdt_tourism_does_not_inherit_cs_rank(db):
    db.upsert(_ranked("ICDT", "International Conference on Database Theory"))
    db.conn.commit()
    tourism = Conference(
        source="conferenceindex", acronym="ICDT", year=2026,
        name="International Conference on Destination Tourism and "
             "Hospitality Management")
    assert apply_tiers([tourism], db) == 0
    assert tourism.rank_core == ""
    assert tourism.rank_ccf == ""


def test_same_conference_still_matches(db):
    db.upsert(_ranked("NDSS", "Network and Distributed System Security "
                              "Symposium", rank_core="A*", rank_ccf="A"))
    db.upsert(_ranked("AAAI", "AAAI Conference on Artificial Intelligence",
                      rank_core="A*", rank_ccf="A"))
    db.conn.commit()
    ndss = Conference(source="wikicfp", acronym="NDSS", year=2026,
                      name="Network and Distributed System Security Symposium")
    aaai = Conference(source="wikicfp", acronym="AAAI", year=2026,
                      name="AAAI Conference on Artificial Intelligence")
    assert apply_tiers([ndss, aaai], db) == 2
    assert (ndss.rank_core, ndss.rank_ccf) == ("A*", "A")
    assert (aaai.rank_core, aaai.rank_ccf) == ("A*", "A")


def test_target_without_name_keeps_old_behavior(db):
    db.upsert(_ranked("SPM", "Symposium on Solid and Physical Modeling",
                      rank_core="C", rank_ccf="B"))
    db.conn.commit()
    bare = Conference(source="wikicfp", acronym="SPM", year=2026, name="")
    assert apply_tiers([bare], db) == 1
    assert (bare.rank_core, bare.rank_ccf) == ("C", "B")


def test_already_ranked_conf_untouched(db):
    keep = Conference(source="wikicfp", acronym="ICDT", year=2026,
                      name="International Conference on Dark Tourism",
                      rank_core="B")
    db.upsert(_ranked("ICDT", "International Conference on Database Theory"))
    db.conn.commit()
    assert apply_tiers([keep], db) == 0
    assert keep.rank_core == "B"  # da co rank -> khong dung den
