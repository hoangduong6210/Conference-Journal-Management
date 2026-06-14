# -*- coding: utf-8 -*-
"""Script chay 1 lan (Sprint 2): go rank_core/rank_ccf bi gan nham do acronym
trung nganh khac (vd ICDT Dark Tourism dinh CORE A cua ICDT Database Theory).

Cach lam: chay lai logic apply_tiers tren TOAN DB voi guard ten moi
(_names_compatible trong confscan/enrich/tier.py):
- Nguon tin cay = conf ccfddl da co rank (rank den truc tiep tu nguon).
- Voi moi conf KHAC ccfddl dang mang rank: neu acronym co trong rank map
  ccfddl nhung ten 2 phia KHONG tuong thich -> rank nay la san pham cua
  matcher cu khop acronym tran -> reset rank_core/rank_ccf = "".
- Thieu ten bat ky ben nao, hoac acronym khong co trong map (rank den tu
  CORE portal / nguon khac, khong du du kien ket toi) -> giu nguyen.

Mac dinh chay THAT (co ghi DB). Them --dry-run de chi in, khong ghi.
Chay: py scripts/fix_tiers.py [--dry-run]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from confscan.db import Database
from confscan.enrich.tier import _names_compatible, build_rank_map

DRY = "--dry-run" in sys.argv


def main():
    db = Database()
    confs = db.all()
    authority = [c for c in confs
                 if (c.rank_core or c.rank_ccf) and c.source == "ccfddl"]
    rank_map = build_rank_map(authority)
    suspects = [c for c in confs
                if (c.rank_core or c.rank_ccf) and c.source != "ccfddl"]

    removed = []
    for c in suspects:
        hit = rank_map.get(c.acronym.upper())
        if not hit:
            continue  # rank khong den tu map ccfddl -> khong du du kien
        if _names_compatible(hit[2], c.name):
            continue  # ten tuong thich -> rank hop le, giu
        removed.append((c.key, c.name, c.rank_core, c.rank_ccf, hit[2]))
        if not DRY:
            db.update_fields(c.key, rank_core="", rank_ccf="")

    print("fix_tiers ({}): quet {} conf, {} conf co rank ({} ccfddl / "
          "{} nguon khac)".format("DRY-RUN" if DRY else "GHI THAT",
                                  len(confs), len(authority) + len(suspects),
                                  len(authority), len(suspects)))
    print("=> GO RANK {} conf bi nghi acronym trung:".format(len(removed)))
    for key, name, rc, rccf, src_name in removed:
        print("  - {} [{} / CCF {}] '{}'  (rank muon tu: '{}')".format(
            key, rc or "-", rccf or "-", name, src_name))
    db.close()
    return len(removed)


if __name__ == "__main__":
    main()
