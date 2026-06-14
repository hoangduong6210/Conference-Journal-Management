"""CLI: py -m confscan <scan|list|export|web>"""
import argparse
import os
import subprocess
import sys

from .db import Database, DEFAULT_DB
from .export import export_file
from .query import filter_confs, sort_confs
from .scrapers import SCRAPERS
from .service import run_scan
from .utils import days_left

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _add_filter_args(p):
    p.add_argument("--region", nargs="*", help="vd: Europe Asia (mac dinh: tat ca)")
    p.add_argument("--tier", nargs="*", help="vd: A* A B")
    p.add_argument("--topic", default="", help="loc theo tu khoa trong ten/chu de")
    p.add_argument("--days-left", type=int, dest="max_days",
                   help="chi giu conf co deadline trong N ngay toi")
    p.add_argument("--include-expired", action="store_true",
                   help="giu ca conf da het han nop bai")
    p.add_argument("--only-ranked", action="store_true",
                   help="chi giu conf co rank CORE/CCF")
    p.add_argument("--hide-predatory", action="store_true",
                   help="an conf bi canh bao predatory muc cao")
    p.add_argument("--sort", choices=["region", "recommend"], default="region",
                   help="region: Au->A->tier->deadline | recommend: diem de xuat")


def _load_filtered(db, args):
    confs = db.all()
    return sort_confs(mode=getattr(args, "sort", "region"), confs=filter_confs(
        confs,
        regions=args.region,
        tiers=args.tier,
        topic=args.topic,
        max_days_left=args.max_days,
        min_days_left=None if args.include_expired else 0,
        hide_predatory=args.hide_predatory,
        only_ranked=args.only_ranked,
    ))


def cmd_scan(args):
    db = Database(args.db)
    run_scan(
        db, sources=args.sources, topic=args.topic, pages=args.pages,
        fees=args.fees, core_portal=args.core_portal,
        do_prune=not args.no_prune,
    )


def cmd_refresh_tracked(args):
    from .service import refresh_tracked
    db = Database(args.db)
    refresh_tracked(db)


def cmd_scan_journals(args):
    from .journal_sources import enrich_doaj, scan_scimago
    db = Database(args.db)
    cats = [c.strip() for c in (args.categories or "").split(",")
            if c.strip()] or None
    scan_scimago(db, categories=cats, year=args.year)
    if args.doaj_limit > 0:
        enrich_doaj(db, limit=args.doaj_limit)


def cmd_enrich_journals_openalex(args):
    from .journal_sources import enrich_openalex
    db = Database(args.db)
    enrich_openalex(db, limit=args.limit)


def cmd_enrich_dblp(args):
    from .dblp import enrich_dblp
    db = Database(args.db)
    enrich_dblp(db, limit=args.limit)


def cmd_list(args):
    db = Database(args.db)
    confs = _load_filtered(db, args)
    if not confs:
        print("Khong co conference nao khop bo loc. Da chay 'scan' chua?")
        return

    fmt = "{:<14} {:<5} {:<5} {:<14} {:<20} {:<12} {:>8}  {}"
    print(fmt.format("ACRONYM", "CORE", "CCF", "REGION", "COUNTRY",
                     "DEADLINE", "CON LAI", "CANH BAO"))
    print("-" * 100)
    group_by_region = getattr(args, "sort", "region") == "region"
    current_region = None
    for c in confs[: args.limit]:
        if group_by_region and c.region != current_region:
            current_region = c.region
            print("\n=== {} ===".format(current_region.upper()))
        dl = days_left(c.best_deadline)
        warn = {"high": "!! PREDATORY", "caution": "? can kiem tra"}.get(c.predatory, "")
        print(fmt.format(
            (c.acronym or "")[:14],
            c.rank_core or "-",
            c.rank_ccf or "-",
            c.region[:14],
            (c.country or "?")[:20],
            c.best_deadline or "TBD",
            "" if dl is None else "{}d".format(dl),
            warn,
        ))
    print("\nTong: {} conference (hien thi toi da {}).".format(len(confs), args.limit))


def cmd_export(args):
    db = Database(args.db)
    confs = _load_filtered(db, args)
    if not confs:
        print("Khong co du lieu de export.")
        return
    if args.output.lower().endswith(".html"):
        from .html_export import export_html
        path = export_html(confs, args.output)
    else:
        path = export_file(confs, args.output)
    print("=> Da export {} conference ra: {}".format(len(confs), path))


def cmd_web(args):
    app = os.path.join(_PROJECT_ROOT, "app.py")
    subprocess.call([sys.executable, "-m", "streamlit", "run", app])


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="confscan",
        description="ConfScan - quet & xep hang hoi nghi khoa hoc (Chau Au -> Chau A)")
    parser.add_argument("--db", default=DEFAULT_DB, help="duong dan file SQLite")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("scan", help="quet du lieu tu cac nguon")
    p.add_argument("--sources", nargs="*",
                   help="nguon: {} (mac dinh: tat ca)".format(", ".join(SCRAPERS)))
    p.add_argument("--topic", default="",
                   help="chu de cho wikicfp, vd: 'machine learning'")
    p.add_argument("--pages", type=int, default=3, help="so trang wikicfp moi chu de")
    p.add_argument("--fees", action="store_true",
                   help="quet phi dang ky tu website conf (cham)")
    p.add_argument("--core-portal", action="store_true",
                   help="tra cuu them CORE portal cho conf chua co rank (cham)")
    p.add_argument("--no-prune", action="store_true",
                   help="khong xoa conf cu khong theo doi sau khi quet")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("refresh-tracked",
                       help="re-enrich moi conference trong gio theo doi "
                            "(deadline/phi/reg link) - dung trong weekly scan")
    p.set_defaults(func=cmd_refresh_tracked)

    p = sub.add_parser("scan-journals",
                       help="quet journal tu Scimago SJR (quartile/h-index) "
                            "+ lam giau APC/open-access tu DOAJ")
    p.add_argument("--categories", default="",
                   help="loc theo keyword cot Categories/Areas, cach nhau dau "
                        "phay, vd: \"Computer Science,Tourism\" "
                        "(de trong = lay tat ca ~30k journal, DB se nang)")
    p.add_argument("--year", type=int, default=None,
                   help="nam xep hang Scimago (mac dinh: moi nhat)")
    p.add_argument("--doaj-limit", type=int, default=200, dest="doaj_limit",
                   help="so journal toi da hoi DOAJ sau khi ingest (0 = bo qua)")
    p.set_defaults(func=cmd_scan_journals)

    p = sub.add_parser("enrich-journals-openalex",
                       help="lam giau journal tu OpenAlex (APC/h-index/"
                            "works/citations) theo ISSN - va lo hong APC DOAJ")
    p.add_argument("--limit", type=int, default=400,
                   help="so journal toi da hoi OpenAlex (mac dinh 400)")
    p.set_defaults(func=cmd_enrich_journals_openalex)

    p = sub.add_parser("enrich-dblp",
                       help="lam giau conference CS tu DBLP "
                            "(so bai/ky · so ky · nam dau)")
    p.add_argument("--limit", type=int, default=200,
                   help="so acronym toi da hoi DBLP (mac dinh 200)")
    p.set_defaults(func=cmd_enrich_dblp)

    p = sub.add_parser("list", help="liet ke conference theo bo loc")
    _add_filter_args(p)
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("export", help="export ra Excel/CSV/HTML dashboard")
    _add_filter_args(p)
    p.add_argument("-o", "--output", default="conferences.xlsx",
                   help=".xlsx / .csv / .html (dashboard tuong tac doc lap)")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("web", help="mo web dashboard (Streamlit)")
    p.set_defaults(func=cmd_web)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
