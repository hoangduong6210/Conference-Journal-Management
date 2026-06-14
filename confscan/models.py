"""Data model chuan hoa cho mot conference."""
from dataclasses import dataclass, asdict, fields
from typing import Optional


def _norm_acronym(acro: str) -> str:
    """Bo dau cau dau/duoi khoi acronym ('ICMIT-' -> 'ICMIT', ' .AI_' -> 'AI')."""
    return (acro or "").strip().strip("-._ \t")


@dataclass
class Conference:
    source: str                       # nguon du lieu: ccfddl / wikicfp / manual
    acronym: str                      # viet tat: ICML, NeurIPS...
    name: str = ""                    # ten day du
    year: Optional[int] = None
    topics: str = ""                  # noi dung / chu de
    sub: str = ""                     # nhanh CS: AI, SE, NW, SC...
    link: str = ""
    abstract_deadline: str = ""       # ISO yyyy-mm-dd
    paper_deadline: str = ""          # ISO yyyy-mm-dd (deadline nop bai)
    notification: str = ""            # ngay thong bao ket qua
    event_start: str = ""             # ngay dien ra
    event_end: str = ""
    date_text: str = ""               # text goc neu khong parse duoc
    city: str = ""
    country: str = ""
    region: str = "Unknown"           # Europe / Asia / ...
    rank_core: str = ""               # A*, A, B, C
    rank_ccf: str = ""                # A, B, C (CCF - Trung Quoc)
    fee_text: str = ""                # phi dang ky (best-effort)
    reg_link: str = ""                # link trang dang ky (best-effort)
    reg_open: str = ""                # ngay mo dang ky (best-effort)
    target: str = ""                  # doi tuong: researcher / PhD student / industry
    process: str = ""                 # quy trinh review / proceedings
    predatory: str = ""               # "" | "caution" | "high"
    predatory_reason: str = ""
    # Lam giau tu DBLP (Sprint 6): so bai trung binh/ky, ky thu N, nam dau tien
    dblp_papers: int = 0              # so bai gan nhat (1 ky) tu DBLP
    dblp_editions: int = 0           # so ky da to chuc (uoc luong tu DBLP)
    dblp_since: Optional[int] = None  # nam to chuc lan dau (tu DBLP)
    tracked: int = 0                  # 1 = user theo doi (khong bi prune)
    tracked_at: str = ""              # ngay bat dau theo doi
    last_seen: str = ""               # lan quet gan nhat con thay conf nay

    def __post_init__(self):
        # Chuan hoa acronym tu nguon (quyet dinh PM 2026-06-12): strip dau cau
        # dau/duoi (- . _ va khoang trang) de "ICMIT-" va "ICMIT" khong sinh
        # 2 key gan-trung. Ap dung cho MOI scraper vi deu di qua dataclass nay.
        self.acronym = _norm_acronym(self.acronym)

    @property
    def key(self) -> str:
        # Tu ve them lan nua phong khi acronym bi gan lai sau khi khoi tao
        return "{}::{}".format(
            _norm_acronym(self.acronym).upper(), self.year or "")

    @property
    def best_deadline(self) -> str:
        """Deadline gan nhat de sap xep: uu tien paper, roi abstract."""
        return self.paper_deadline or self.abstract_deadline or ""

    def to_dict(self) -> dict:
        d = asdict(self)
        d["key"] = self.key
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Conference":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


# Thu tu tier de sap xep: cang nho cang tot
TIER_ORDER = {"A*": 0, "A": 1, "B": 2, "C": 3}


def tier_sort_value(conf: "Conference") -> int:
    rank = (conf.rank_core or conf.rank_ccf or "").strip().upper()
    return TIER_ORDER.get(rank, 4)
