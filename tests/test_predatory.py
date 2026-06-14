# -*- coding: utf-8 -*-
"""Test heuristic predatory: blacklist phai khop word-boundary, khong substring tran.

Bug goc: marker "ited" khop "United"/"Accredited", "iser " phu thuoc dau cach.
Chay: py -m pytest tests/ -q
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.enrich.predatory import flag_predatory, _check
from confscan.models import Conference


def _conf(acronym="TEST", name="", link="", **kw):
    return Conference(source="wikicfp", acronym=acronym, name=name,
                      year=2026, link=link, **kw)


def _level(conf):
    flag_predatory([conf])
    return conf.predatory


# ---------------- duong tinh: phai bat ----------------

def test_waset_in_name_is_high():
    c = _conf("ICXYZ", name="World Academy of Science, Engineering and Technology")
    assert _level(c) == "high"


def test_waset_in_link_is_high():
    c = _conf("ICABC", name="International Conference on ABC",
              link="https://waset.org/abc-conference")
    assert _level(c) == "high"


def test_omics_is_high():
    c = _conf("OMICSCONF", name="OMICS International Conference on Health")
    assert _level(c) == "high"


def test_omicsonline_link_is_high():
    c = _conf("HC", name="Health Congress",
              link="https://omicsonline.org/health-congress")
    assert _level(c) == "high"


def test_conference_series_llc_is_high():
    c = _conf("CS1", name="Annual Summit by Conference Series LLC")
    assert _level(c) == "high"


def test_iraj_standalone_word_is_high():
    c = _conf("IC1", name="IRAJ International Conference")
    assert _level(c) == "high"


def test_multiword_marker_flexible_whitespace():
    level, _ = _check(_conf("X", name="world  academy of science forum"))
    assert level == "high"


# ---------------- am tinh: KHONG duoc bat (false positive cu) ----------------

def test_united_nations_not_flagged():
    c = _conf("UNCTAD", name="United Nations Conference on Trade and Development")
    assert _level(c) != "high"


def test_accredited_not_flagged():
    c = _conf("AIC", name="Accredited Institution Conference on Policy")
    assert _level(c) != "high"


def test_advertiser_not_flagged():
    # "iser" la marker — khong duoc khop ben trong "Advertiser"
    c = _conf("ADS", name="Advertiser Analytics Summit")
    assert _level(c) != "high"


def test_genomics_not_flagged():
    # "omics" khong duoc khop ben trong "genomics"/"proteomics"
    c = _conf("GEN", name="International Workshop on Genomics and Proteomics")
    assert _level(c) != "high"


def test_ited_inside_word_not_flagged():
    c = _conf("UC", name="United Kingdom Computing Colloquium",
              link="https://accredited-events.example.com")
    assert _level(c) != "high"


# ---------------- hanh vi khung ----------------

def test_ranked_conf_immune():
    c = _conf("WASETX", name="WASET Mega Conference", rank_core="A")
    flag_predatory([c])
    assert c.predatory == ""


def test_mass_series_caution():
    confs = [_conf("MASS", name="Mass Conf", city="City%d" % i,
                   event_start="2026-0%d-01" % (i + 1)) for i in range(5)]
    flagged = flag_predatory(confs)
    assert flagged == 5
    assert all(c.predatory == "caution" for c in confs)


def test_multi_field_name_caution():
    c = _conf("OMNI", name="International Conference on Engineering, Science, "
                           "Management, Business and Education")
    assert _level(c) == "caution"
