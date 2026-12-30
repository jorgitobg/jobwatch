from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from jobwatch.cli import main
from jobwatch.config import ConfigError, parse_filter
from jobwatch.filters import Filter, normalize
from jobwatch.model import Job
from tests.helpers import FakeTransport

SOURCE = '[[source]]\nname = "A"\nkind = "greenhouse"\ntoken = "a"\n'
EMPTY: dict[str, object] = {"jobs": []}


def job(title: str = "Engineer", location: str = "Remote") -> Job:
    return Job("i", "A", "A", title, location, "https://x.test/1")


def rules(**table: object) -> Filter:
    found = parse_filter({"filter": table})
    assert found is not None
    return found


def board(*roles: tuple[int, str, str]) -> FakeTransport:
    jobs = [
        {"id": i, "title": t, "location": {"name": where}, "absolute_url": f"https://x.test/{i}"}
        for i, t, where in roles
    ]
    return FakeTransport({"greenhouse": {"jobs": jobs}})


def args_for(tmp_path: Path, extra: str = "") -> list[str]:
    (tmp_path / "s.toml").write_text(SOURCE + extra, encoding="utf-8")
    return ["--config", str(tmp_path / "s.toml"), "--state", str(tmp_path / "state.json")]


@pytest.mark.parametrize("field", ["title", "location"])
def test_include_keeps_only_matching_roles(field: str) -> None:
    keep = rules(**{f"{field}_include": ["berlin", "madrid"]})
    assert keep.keeps(job(**{field: "Remote, Madrid"}))
    assert not keep.keeps(job(**{field: "Remote, Paris"}))


@pytest.mark.parametrize("field", ["title", "location"])
def test_exclude_drops_matching_roles(field: str) -> None:
    keep = rules(**{f"{field}_exclude": ["manager"]})
    assert not keep.keeps(job(**{field: "Office MANAGER"}))
    assert keep.keeps(job(**{field: "Engineer"}))


def test_exclude_wins_over_include() -> None:
    keep = rules(title_include=["engineer"], title_exclude=["staff"])
    assert keep.keeps(job("Data Engineer"))
    assert not keep.keeps(job("Staff Engineer"))


def test_title_and_location_must_both_pass() -> None:
    keep = rules(title_include=["engineer"], location_include=["europe"])
    assert keep.keeps(job("Engineer", "Remote - Europe"))
    assert not keep.keeps(job("Engineer", "Remote - US"))
    assert not keep.keeps(job("Designer", "Remote - Europe"))


@pytest.mark.parametrize(
    ("keyword", "title"),
    [
        ("ingenieria", "Ingenier\u00eda de datos"),
        ("Ingenier\u00eda", "INGENIERIA de datos"),
        ("m\u00e1laga", "MALAGA"),
        ("malaga", "Ma\u0301laga"),  # decomposed accent
        ("strasse", "Stra\u00dfe"),
        ("data engineer", "Senior  Data\u00a0Engineer"),
        ("c++", "C++ Developer"),
        (".net", "Senior .NET Developer"),
        ("engineer", "Engineer, Platform"),
        ("engineer", "Soft\u00adware Engi\u00adneer"),  # invisible characters
    ],
)
def test_matching_ignores_case_accents_and_spacing(keyword: str, title: str) -> None:
    assert rules(title_include=[keyword]).keeps(job(title))


@pytest.mark.parametrize(
    ("keyword", "title"),
    [
        ("intern", "Internal Tools Engineer"),
        ("ai", "Maintainer"),
        ("java", "JavaScript Developer"),
        ("data engineer", "Data Platform Engineer"),
        ("c++", "Objective-C Developer"),
    ],
)
def test_keywords_match_whole_words_only(keyword: str, title: str) -> None:
    assert not rules(title_include=[keyword]).keeps(job(title))


def test_no_filter_table_means_no_filter() -> None:
    assert parse_filter({}) is None


def test_empty_lists_keep_everything() -> None:
    assert rules(title_include=[], location_exclude=[]).keeps(job())


@pytest.mark.parametrize(
    "value",
    [
        "engineer",
        7,
        [],
        [{"title_include": ["a"]}],
        {"title_include": "engineer"},
        {"title_include": [1]},
        {"title_exclude": [""]},
        {"title_exclude": ["   "]},
        {"location_include": ["\u0301"]},
        {"location_include": ["x" * 81]},
        {"location_exclude": ["x"] * 101},
        {"titel_include": ["a"]},
    ],
)
def test_invalid_filters_are_rejected(value: object) -> None:
    with pytest.raises(ConfigError):
        parse_filter({"filter": value})


@pytest.mark.parametrize("extra", ["[filter]\ntitle_include = 3\n", "[[filter]]\n"])
def test_invalid_filter_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: str
) -> None:
    assert main(args_for(tmp_path, extra), FakeTransport({})) == 2
    err = capsys.readouterr().err
    assert "filter" in err and "Traceback" not in err


def test_filtered_roles_are_counted_seen_and_never_reported_later(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    strict = '[filter]\ntitle_exclude = ["manager"]\n'
    args = args_for(tmp_path, strict)
    roles = board((1, "Engineer", "Remote"), (2, "Manager", "Remote"))
    assert main(args, FakeTransport({"greenhouse": EMPTY})) == 0
    capsys.readouterr()

    assert main(args, roles) == 0
    out = capsys.readouterr().out
    assert "New remote roles (1)" in out and "Engineer" in out and "Manager" not in out
    assert "1 new role hidden by [filter]" in out
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert set(state["seen"]) == {"greenhouse:a:1", "greenhouse:a:2"}

    assert main(args_for(tmp_path), roles) == 0  # filter removed
    assert capsys.readouterr().out == ""


def test_count_is_shown_when_everything_is_filtered(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = args_for(tmp_path, '[filter]\nlocation_include = ["europe"]\n')
    assert main(args, FakeTransport({"greenhouse": EMPTY})) == 0
    capsys.readouterr()
    assert main(args, board((1, "A", "Remote US"), (2, "B", "Remote US"))) == 0
    out = capsys.readouterr().out
    assert "2 new roles hidden by [filter]" in out and "New remote roles" not in out


@pytest.mark.parametrize(("extra", "expected"), [("", None), ("[filter]\n", 0)])
def test_json_has_the_count_only_when_a_filter_is_configured(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra: str, expected: int | None
) -> None:
    assert main([*args_for(tmp_path, extra), "--json"], board((1, "A", "Remote"))) == 0
    body = json.loads(capsys.readouterr().out)
    assert body.get("filtered") == expected
    assert ("filtered" in body) is (expected is not None)


def test_the_commented_example_filter_is_valid() -> None:
    text = Path(__file__).parents[1].joinpath("sources.example.toml").read_text(encoding="utf-8")
    block = text[text.index("# [filter]") :]
    data = tomllib.loads("\n".join(line.removeprefix("# ") for line in block.splitlines()))
    assert parse_filter(data) is not None


@pytest.mark.parametrize("separator", ["\u200b", "\ufeff"])
def test_zero_width_separator_splits_words_like_the_report_does(separator: str) -> None:
    assert normalize(f"Data{separator}Engineer") == "data engineer"
