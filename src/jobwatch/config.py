from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from jobwatch.filters import Filter, normalize

Kind = Literal["greenhouse", "ashby", "lever"]
KINDS: tuple[Kind, ...] = ("greenhouse", "ashby", "lever")
TOKEN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_SOURCES = 50
FILTER_KEYS = ("title_include", "title_exclude", "location_include", "location_exclude")
MAX_KEYWORDS = 100
MAX_KEYWORD_LENGTH = 80


class ConfigError(ValueError):
    """The configuration is unusable. Messages name the problem, never echo file contents."""


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    kind: Kind
    token: str


def parse_config(data: Mapping[str, object]) -> tuple[Source, ...]:
    raw = data.get("source")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("config needs at least one [[source]] table")
    entries = cast(list[object], raw)
    if len(entries) > MAX_SOURCES:
        raise ConfigError(f"at most {MAX_SOURCES} sources are supported")
    sources: list[Source] = []
    seen: set[str] = set()
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            raise ConfigError(f"source #{index} must be a table")
        table = cast(dict[str, object], entry)
        unknown = sorted(set(table) - {"name", "kind", "token"})
        if unknown:
            raise ConfigError(f"source #{index} has unknown keys: {', '.join(unknown)}")
        name, kind, token = table.get("name"), table.get("kind"), table.get("token")
        name = name.strip() if isinstance(name, str) else name
        if not isinstance(name, str) or not name or len(name) > 80:
            raise ConfigError(f"source #{index} needs a name of 1-80 characters")
        if kind not in KINDS:
            raise ConfigError(f"source #{index} kind must be one of {', '.join(KINDS)}")
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise ConfigError(f"source #{index} token must match [A-Za-z0-9_-]{{1,64}}")
        if name in seen:
            raise ConfigError(f"duplicate source name: {name}")
        seen.add(name)
        sources.append(Source(name, kind, token))
    return tuple(sources)


def _keywords(key: str, value: object) -> tuple[str, ...]:
    problem = (
        f"filter.{key} must be a list of at most {MAX_KEYWORDS} strings "
        f"of 1-{MAX_KEYWORD_LENGTH} characters"
    )
    if not isinstance(value, list):
        raise ConfigError(problem)
    words = cast(list[object], value)
    if len(words) > MAX_KEYWORDS:
        raise ConfigError(problem)
    result: list[str] = []
    for word in words:
        if not isinstance(word, str) or len(word) > MAX_KEYWORD_LENGTH or not normalize(word):
            raise ConfigError(problem)
        result.append(normalize(word))
    return tuple(result)


def parse_filter(data: Mapping[str, object]) -> Filter | None:
    """Return the optional [filter] table, or None if the config has none."""
    if "filter" not in data:
        return None
    raw = data["filter"]
    if not isinstance(raw, dict):
        raise ConfigError("filter must be a table")
    table = cast(dict[str, object], raw)
    unknown = sorted(set(table) - set(FILTER_KEYS))
    if unknown:
        raise ConfigError(f"filter has unknown keys: {', '.join(unknown)}")
    return Filter(**{key: _keywords(key, value) for key, value in table.items()})


def load_config(path: Path) -> tuple[Source, ...]:
    return load_settings(path)[0]


def load_settings(path: Path) -> tuple[tuple[Source, ...], Filter | None]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ConfigError(f"cannot read config file: {type(error).__name__}") from error
    except UnicodeDecodeError as error:
        raise ConfigError(f"config file {path.name} is not valid UTF-8") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError("config is not valid TOML") from error
    return parse_config(data), parse_filter(data)
