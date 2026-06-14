"""Loi quet dung chung cho CLI va dashboard (Streamlit goi truc tiep)."""
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, List, Optional

from .db import Database
from .enrich import apply_tiers, flag_predatory
from .enrich.fees import fetch_fee_and_reg
from .models import Conference
from .scrapers import SCRAPERS

# --- Quet SONG SONG voi politeness theo host (tranh ban IP) ---------------
# Moi "host group" co 1 Semaphore gioi han so request dong thoi toi cung mot
# host. Tac vu khac host chay that su song song; tac vu cung host bi giu noi
# tuan tu (han che). Search engine (university.py: DDG/Bing/Mojeek) RAT de bi
# ban -> gioi han 1 (tuan tu). ccfddl tai 1 zip tu github -> rieng.
_HOST_LIMITS = {
    "ccfddl": 1,           # 1 zip github, khong loop trang
    "wikicfp": 2,          # nhieu trang/chu de cung www.wikicfp.com
    "conferenceindex": 2,  # nhieu trang/chu de cung conferenceindex.org
    "search": 1,           # university.py -> search engine, de ban -> tuan tu
}
# So worker tong: du de cac host khac nhau chay chong nhau, nhung khong qua
# lon (moi host da co tran rieng nen worker thua chi cho semaphore).
_MAX_WORKERS = 8

# Khoa toan cuc cho semaphore per-host (tao lazy theo ten host).
_sem_lock = threading.Lock()
_host_sems = {}


def _host_semaphore(host: str) -> threading.Semaphore:
    """Lay (hoac tao) Semaphore cho mot host, gioi han theo _HOST_LIMITS."""
    with _sem_lock:
        sem = _host_sems.get(host)
        if sem is None:
            sem = threading.Semaphore(_HOST_LIMITS.get(host, 2))
            _host_sems[host] = sem
        return sem


def run_scan(
    db: Database,
    sources: Optional[List[str]] = None,
    topic: str = "",
    pages: int = 3,
    fees: bool = False,
    core_portal: bool = False,
    prune_stale_days: int = 30,
    prune_expired_days: int = 60,
    do_prune: bool = True,
    log: Callable[[str], None] = print,
) -> dict:
    """Quet -> ghep tier -> predatory -> (phi) -> luu -> prune. Tra ve thong ke."""
    stats = {"scraped": 0, "ranked": 0, "flagged": 0, "fees": 0,
             "pruned": 0, "total": 0, "errors": []}
    # Ho tro NHIEU chu de mot lan quet: "ai, security, education"
    topics = [t.strip() for t in (topic or "").split(",") if t.strip()] \
        or ["computer science"]

    # 1) Liet ke cac DON VI QUET doc lap (moi don vi = 1 task chay 1 scraper
    #    voi 1 bo tham so). Moi task mang ten host de chia semaphore.
    #    label = chuoi log; host = khoa Semaphore per-host.
    tasks = []  # (label, host, callable -> List[Conference])
    for name in (sources or list(SCRAPERS.keys())):
        cls = SCRAPERS.get(name)
        if cls is None:
            stats["errors"].append("Khong co scraper '{}'".format(name))
            continue
        if name in ("wikicfp", "conferenceindex"):
            for tp in topics:
                label = "{} · chu de '{}'".format(name, tp)
                tasks.append((label, name,
                              (lambda c=cls, t=tp: c().scrape(topic=t, pages=pages))))
        elif name == "university":
            # university dung search engine -> host "search" (gioi han 1).
            tasks.append((name, "search",
                          (lambda c=cls: c().scrape(
                              topic=topics[0] if topic else "", pages=pages))))
        else:
            # ccfddl va cac nguon khac: 1 task khong topic.
            tasks.append((name, name, (lambda c=cls: c().scrape())))

    # 2) Chay song song. Log thread-safe: gom log moi task roi xa duoi 1 lock
    #    (tranh dong log lon xon giua cac thread). Phan tu/upsert/prune GIU
    #    TUAN TU sau khi thu thap xong. Ket qua ghep theo DUNG thu tu task de
    #    upsert dedup giong het ban tuan tu.
    log_lock = threading.Lock()
    results_by_idx = [None] * len(tasks)

    def _run_task(idx, label, host, fn):
        lines = ["-> Quet {} ...".format(label)]
        sem = _host_semaphore(host)
        with sem:  # politeness: gioi han dong thoi toi cung host
            try:
                confs = fn()
                lines.append("  + {} conference".format(len(confs)))
                results_by_idx[idx] = confs
            except Exception as e:
                msg = "Loi khi quet {}: {}".format(label, e)
                stats["errors"].append(msg)
                lines.append("  ! " + msg)
                results_by_idx[idx] = []
        with log_lock:
            for ln in lines:
                log(ln)

    if tasks:
        with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(tasks))) as ex:
            futures = [ex.submit(_run_task, i, lb, h, fn)
                       for i, (lb, h, fn) in enumerate(tasks)]
            for f in futures:
                f.result()  # cho het + tai-raise loi noi bo (khong mong doi)

    all_confs = []
    for confs in results_by_idx:
        if confs:
            all_confs.extend(confs)

    stats["scraped"] = len(all_confs)
    if all_confs:
        log("-> Ghep tier CORE/CCF ...")
        stats["ranked"] = apply_tiers(all_confs, db, use_core_portal=core_portal)
        log("-> Kiem tra dau hieu predatory ...")
        stats["flagged"] = flag_predatory(all_confs)

        if fees:
            log("-> Quet phi + link dang ky (cham, best-effort) ...")
            for c in all_confs:
                if c.link and not c.fee_text:
                    c.fee_text, c.reg_link = fetch_fee_and_reg(c.link)
                    if c.fee_text or c.reg_link:
                        stats["fees"] += 1

        db.upsert_many(all_confs)

    if do_prune:
        stats["pruned"] = db.prune(prune_stale_days, prune_expired_days)
        if stats["pruned"]:
            log("-> Prune: xoa {} conf khong theo doi da bi day lui".format(
                stats["pruned"]))

    stats["total"] = db.count()
    log("=> Tong cong trong DB: {} conference".format(stats["total"]))
    return stats


# TLD quoc gia de doan vi tri khi tim toan web (impact.org.tw -> Taiwan)
_TLD_COUNTRY = {
    "tw": "Taiwan", "vn": "Vietnam", "jp": "Japan", "kr": "South Korea",
    "cn": "China", "hk": "Hong Kong", "sg": "Singapore", "th": "Thailand",
    "my": "Malaysia", "id": "Indonesia", "in": "India", "uk": "United Kingdom",
    "de": "Germany", "fr": "France", "it": "Italy", "es": "Spain",
    "nl": "Netherlands", "au": "Australia", "ca": "Canada", "tr": "Turkey",
}
_SKIP_DOMAINS = ("wikicfp.com", "conferenceindex.org", "youtube.com",
                 "facebook.com", "linkedin.com", "wikipedia.org", "x.com")


def find_conference(db: Database, query: str,
                    log: Callable[[str], None] = print) -> List[Conference]:
    """Tim DICH DANH 1 hoi nghi theo ten/acronym: WikiCFP search + DuckDuckGo
    toan web (khong gioi han domain dai hoc). Luu ket qua vao DB."""
    from urllib.parse import urlparse

    from .scrapers.university import _ddg_search, _derive_acronym
    from .scrapers.wikicfp import WikiCfpScraper
    from .url_import import probe_url
    from .regions import country_to_region
    from .utils import extract_year, iso

    results = []
    log("-> Tim '{}' tren WikiCFP ...".format(query))
    results.extend(WikiCfpScraper().search(query))
    log("  + {} ket qua WikiCFP".format(len(results)))

    log("-> Tim '{}' tren web (DuckDuckGo) ...".format(query))
    try:
        hits = _ddg_search('{} conference "call for papers" OR registration'
                           .format(query), max_results=8)
    except Exception as e:
        hits = []
        log("  ! Loi tim web: {}".format(e))
    seen = {c.link for c in results}
    for url, title in hits:
        host = urlparse(url).netloc.lower()
        if any(d in host for d in _SKIP_DOMAINS) or url in seen:
            continue
        hay = (title + " " + url).lower()
        # Loai tin tuyen dung / bai blog tong hop - khong phai hoi nghi
        if re.search(r"position|vacanc|hiring|recruit|job|訂閱|tuyển\s*dụng"
                     r"|hướng\s*dẫn|guide|handbook", hay):
            continue
        words = [w for w in query.lower().split() if len(w) > 1]
        present = sum(1 for w in words if w in hay)
        # Chap nhan khi khop >= nua so tu khoa VA co tin hieu hoi nghi
        # (loai ket qua nhieu nhu tu dien/thuong hieu trung ten)
        conf_signal = re.search(
            r"(conference|symposium|workshop|congress|研討會|学术|hội thảo|20\d{2})",
            hay)
        if present < max(1, (len(words) + 1) // 2) or not conf_signal:
            continue
        seen.add(url)
        info = probe_url(url)
        year = info.get("year") or extract_year(title)
        tld = host.rsplit(".", 1)[-1]
        # Trang truong dai hoc (ke ca Google Sites cua truong) -> quoc gia
        from .scrapers.university import _university_country
        country = _university_country(url) or _TLD_COUNTRY.get(tld, "")
        results.append(Conference(
            source="search",
            acronym=_derive_acronym(title, url, year) or query.upper(),
            name=(info.get("name") or title).strip()[:200],
            year=year,
            link=url,
            paper_deadline=iso(info.get("deadline", "")),
            fee_text=info.get("fee", ""),
            country=country,
            region=country_to_region(country),
            topics=query,
            target="Researcher / PhD student",
        ))
    log("  + tong {} ket qua".format(len(results)))

    if results:
        apply_tiers(results, db)
        flag_predatory(results)
        db.upsert_many(results)
    return results


def refresh_tracked(db: Database,
                    log: Callable[[str], None] = print) -> int:
    """Re-enrich MOI conference trong gio theo doi (tracked=1).

    Goi tu weekly_scan de deadline/phi/reg link cua conf user quan tam nhat
    tu cap nhat hang tuan (truoc day chi cap nhat khi bam tay tren dashboard).
    Chay song song toi da 3 conf cung luc (moi conf truy cap host KHAC nhau ->
    an toan), van giu politeness: enrich_one tu sleep noi bo qua deep_scrape;
    gioi han 3 worker chong qua tai. DB ghi (update_fields trong enrich_one)
    duoc noi tiep hoa boi 1 lock vi sqlite khong chiu ghi da luong.
    """
    tracked = [c for c in db.all() if c.tracked]
    log("-> Re-enrich {} conference dang theo doi (gio sao, song song <=3) ..."
        .format(len(tracked)))
    if not tracked:
        log("=> Da lam moi 0/0 conf theo doi")
        return 0

    log_lock = threading.Lock()
    db_lock = threading.Lock()
    done = [0]

    def _refresh_one(i, c):
        lines = ["[{}/{}] {} ({})".format(i, len(tracked), c.acronym,
                                          c.year or "?")]
        try:
            # enrich_one ghi DB cuoi ham -> bao ve bang db_lock (sqlite 1 writer).
            enrich_one(db, c, log=lambda m: lines.append(m), _db_lock=db_lock)
            done[0] += 1
        except Exception as e:  # best-effort: 1 conf loi khong chan ca gio
            lines.append("  ! loi enrich {}: {}".format(c.acronym, e))
        with log_lock:
            for ln in lines:
                log(ln)

    with ThreadPoolExecutor(max_workers=min(3, len(tracked))) as ex:
        futures = [ex.submit(_refresh_one, i, c)
                   for i, c in enumerate(tracked, 1)]
        for f in futures:
            f.result()
    log("=> Da lam moi {}/{} conf theo doi".format(done[0], len(tracked)))
    return done[0]


def enrich_one(db: Database, conf: Conference,
               log: Callable[[str], None] = lambda m: None,
               _db_lock: Optional["threading.Lock"] = None) -> Conference:
    """Lam giau du lieu 1 conference tu web, luu vao DB.

    Quy trinh: (1) neu link la WikiCFP -> parse trang chi tiet (bang ngay
    chuan + link website chinh thuc), (2) deep-scrape website chinh thuc:
    JSON-LD + trang con Important Dates/Registration/CFP/Fees.
    """
    from .enrich.deepscrape import deep_scrape
    from .scrapers.wikicfp import WikiCfpScraper
    from .regions import country_to_region, split_place

    data = {}
    official = conf.link
    if "wikicfp.com" in (conf.link or ""):
        log("-> Doc trang chi tiet WikiCFP ...")
        wk = WikiCfpScraper.fetch_detail(conf.link)
        data.update(wk)
        if wk.get("official_link"):
            official = wk["official_link"]
            data["link"] = official
            log("  + website chinh thuc: " + official)

    if official and "wikicfp.com" not in official:
        log("-> Deep-scrape {} ...".format(official))
        data.update({k: v for k, v in deep_scrape(official).items()
                     if not data.get(k)})

    # Map vao model (chi ghi de khi co gia tri moi)
    simple = ["abstract_deadline", "paper_deadline", "notification",
              "event_start", "event_end", "date_text", "fee_text",
              "reg_link", "reg_open", "topics", "link"]
    for f in simple:
        if data.get(f):
            setattr(conf, f, data[f])
    if data.get("place"):
        city, country = split_place(data["place"])
        conf.city = city or conf.city
        conf.country = country or conf.country
        conf.region = country_to_region(conf.country) or conf.region
    if data.get("city"):
        conf.city = data["city"]
    if data.get("country"):
        conf.country = data["country"]
        conf.region = country_to_region(conf.country) or conf.region

    extra = []
    if data.get("camera_ready"):
        extra.append("camera-ready: " + data["camera_ready"])
    if data.get("early_bird"):
        extra.append("early-bird: " + data["early_bird"])
    if data.get("process"):
        extra.append(data["process"])
    for note in extra:
        if note not in (conf.process or ""):
            conf.process = ((conf.process + " · ") if conf.process else "") + note

    # SQLite chi 1 writer: khi goi tu refresh_tracked song song, db_lock noi
    # tiep hoa ghi. Khi goi don le (CLI/UI) _db_lock=None -> ghi truc tiep.
    if _db_lock is not None:
        _db_lock.acquire()
    try:
        db.update_fields(
            conf.key,
            abstract_deadline=conf.abstract_deadline,
            paper_deadline=conf.paper_deadline,
            notification=conf.notification,
            event_start=conf.event_start, event_end=conf.event_end,
            date_text=conf.date_text, city=conf.city, country=conf.country,
            region=conf.region, fee_text=conf.fee_text, reg_link=conf.reg_link,
            reg_open=conf.reg_open, topics=conf.topics, link=conf.link,
            process=conf.process)
    finally:
        if _db_lock is not None:
            _db_lock.release()
    log("  + cap nhat: " + (", ".join(sorted(data.keys())) or "khong co gi moi"))
    return conf
