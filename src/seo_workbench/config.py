"""Site registry and the thresholds every finding is measured against."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .errors import WorkbenchError


@dataclass(frozen=True)
class Site:
    key: str
    domain: str
    gsc_property: str
    brand_terms: tuple[str, ...]

    @property
    def home_url(self) -> str:
        return f"https://{self.domain}/"


def load_sites(path: Path) -> dict[str, Site]:
    """Read ``sites.json``: ``{"sites": {key: {domain, gsc, brand: [...]}}}``."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))["sites"]
    except FileNotFoundError:
        raise WorkbenchError(f"site registry not found: {path} (see sites.example.json)") from None
    except (KeyError, json.JSONDecodeError) as exc:
        raise WorkbenchError(f"site registry {path} is not valid: {exc}") from None
    return {
        key: Site(
            key=key,
            domain=entry["domain"],
            gsc_property=entry.get("gsc", ""),
            brand_terms=tuple(term.lower() for term in entry.get("brand", [])),
        )
        for key, entry in raw.items()
    }


def find_site(sites: dict[str, Site], name: str) -> Site:
    """Look a site up by registry key or by domain."""
    for site in sites.values():
        if name in (site.key, site.domain):
            return site
    raise WorkbenchError(f"unknown site '{name}'. Known: {', '.join(sites)}")


@dataclass(frozen=True)
class Thresholds:
    """Starting values taken from public CTR studies and experience; tune them here.

    Field names are written to ``wins.json`` as they are, so a report records the values it
    was computed with.
    """

    # Queries need min_impr impressions; if fewer than min_rows qualify, min_impr_fallback is
    # used instead. Question queries always use the fallback: they live in the long tail.
    min_impr: int = 100
    min_impr_fallback: int = 20
    min_rows: int = 30
    # Above this share of brand impressions the non-brand numbers say little about content.
    brand_stop_share: float = 0.20
    # Striking distance: positions 8-20 valued as if they reached the median CTR of 3-5.
    striking: tuple[int, int] = (8, 20)
    target_band: tuple[int, int] = (3, 5)
    low_ctr_top: int = 5
    low_ctr_ratio: float = 0.5
    page_low_ctr_top: int = 10
    page_low_ctr_ratio: float = 1 / 3
    decay_drop: float = 0.30
    decay_min_prev_clicks: int = 10
    decay_pos_worse: float = 1.0
    # Impressions below this share of the previous period mean demand fell.
    decay_demand_ratio: float = 0.8
    dropped_prev_impr: int = 100
    dropped_now_impr: int = 5
    cannibal_share: float = 0.10
    cannibal_min_impr: int = 20
    # The GSC snapshot covers 90 days; estimates are reported per month.
    months: int = 3
    # Share of common 4-word runs in the body text; pages with shorter signatures are skipped.
    near_dup: float = 0.5
    near_dup_min_sig: int = 64
    update_days: int = 7
    update_step_days: int = 3
    update_drop: float = 0.30
    update_min_impr: int = 300
    title_max: int = 60
    desc_max: int = 155
    thin_words: int = 250
    snippet_min: int = 160

    def as_dict(self) -> dict:
        return asdict(self)


DEFAULT_THRESHOLDS = Thresholds()

# First words that make a query a question. Several languages on purpose: the tool was used on
# English, Russian and Estonian sites, and these words are data, not interface text.
QUESTION_WORDS = frozenset(
    {
        "how", "what", "why", "when", "where", "who", "can", "is", "are", "does", "do", "should",
        "which",
        "как", "что", "почему", "зачем", "когда", "где", "кто", "можно", "сколько", "какой",
        "какая", "какие", "чем",
        "kuidas", "mis", "miks", "millal", "kus", "kes", "kas", "milline", "palju",
    }
)  # fmt: skip
# The Russian interrogative particle "li" marks a question anywhere in the query.
QUESTION_PARTICLE = " ли "

# Crawlers whose access to the home page the audit reports.
AI_BOTS = (
    "GPTBot",
    "OAI-SearchBot",
    "ChatGPT-User",
    "ClaudeBot",
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Google-Extended",
    "Googlebot",
    "Bingbot",
    "Applebot-Extended",
    "CCBot",
)

# Rough effort per finding, shown next to the estimated gain.
EFFORT = {
    "low_ctr": "15 min",
    "page_low_ctr": "15 min",
    "question": "1 h",
    "striking": "1 h",
    "decay": "half day",
    "dropped": "15 min",
    "cannibal": "1 h",
}
