"""Plugin registry cho scrapers - them nguon moi chi can them 1 file + @register."""
from .base import SCRAPERS, register, BaseScraper  # noqa: F401

# Import de cac scraper tu dang ky vao registry
from . import ccfddl  # noqa: F401
from . import wikicfp  # noqa: F401
from . import conferenceindex  # noqa: F401
from . import university  # noqa: F401
