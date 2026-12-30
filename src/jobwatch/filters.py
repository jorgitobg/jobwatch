"""Keyword filters for the report: whole words, ignoring case and accents."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from jobwatch.model import Job


def normalize(text: str) -> str:
    """Casefold, drop accents and invisible format characters, collapse whitespace."""
    # The report shows these as a gap, so they must separate words here too.
    text = text.replace("\u200b", " ").replace("\ufeff", " ")
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    kept = "".join(
        c for c in decomposed if not unicodedata.combining(c) and unicodedata.category(c) != "Cf"
    )
    return " ".join(kept.split())


def _matches(keywords: tuple[str, ...], text: str) -> bool:
    """True if any normalized keyword appears in ``text`` with no word character beside it."""
    return any(re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text) for k in keywords)


def _passes(text: str, include: tuple[str, ...], exclude: tuple[str, ...]) -> bool:
    text = normalize(text)
    if _matches(exclude, text):
        return False
    return not include or _matches(include, text)


@dataclass(frozen=True, slots=True)
class Filter:
    """Normalized keywords. Exclude wins over include; title and location must both pass."""

    title_include: tuple[str, ...] = ()
    title_exclude: tuple[str, ...] = ()
    location_include: tuple[str, ...] = ()
    location_exclude: tuple[str, ...] = ()

    def keeps(self, job: Job) -> bool:
        return _passes(job.title, self.title_include, self.title_exclude) and _passes(
            job.location, self.location_include, self.location_exclude
        )
