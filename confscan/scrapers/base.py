"""Lop co so cho moi scraper + registry plugin."""
from typing import Dict, List, Type

from ..models import Conference

SCRAPERS: Dict[str, Type["BaseScraper"]] = {}


def register(cls: Type["BaseScraper"]) -> Type["BaseScraper"]:
    SCRAPERS[cls.name] = cls
    return cls


class BaseScraper:
    name = "base"
    description = ""

    def scrape(self, **kwargs) -> List[Conference]:
        raise NotImplementedError
