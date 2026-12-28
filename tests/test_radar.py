from __future__ import annotations

import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pytest

from jobwatch.config import Source
from jobwatch.radar import run_once
from jobwatch.state import State, load_state, save_state
from jobwatch.transport import FetchError, HttpTransport
from tests.helpers import FakeTransport

A = Source("A", "greenhouse", "a")
B = Source("B", "lever", "b")


def gh(*ids: int) -> dict[str, object]:
    return {"jobs": [{"id": i, "title": f"T{i}", "location": {"name": "Remote"},
                      "absolute_url": f"https://x.test/{i}"} for i in ids]}  # fmt: skip


def lv(*ids: str) -> list[dict[str, object]]:
    return [{"id": i, "text": f"T{i}", "workplaceType": "remote",
             "hostedUrl": f"https://x.test/{i}"} for i in ids]  # fmt: skip


def test_first_run_reports_nothing_and_baselines(tmp_path: Path) -> None:
    report = run_once(
        (A,), FakeTransport({"greenhouse": gh(1, 2)}), tmp_path / "s.json", date(2026, 11, 1)
    )
    assert report.new == () and report.baselined == ("A",) and report.total == 2


def test_second_run_reports_only_new_roles(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    run_once((A,), FakeTransport({"greenhouse": gh(1)}), path, date(2026, 11, 1))
    report = run_once((A,), FakeTransport({"greenhouse": gh(1, 2)}), path, date(2026, 11, 2))
    assert [j.id for j in report.new] == ["greenhouse:a:2"] and report.baselined == ()
    again = run_once((A,), FakeTransport({"greenhouse": gh(1, 2)}), path, date(2026, 11, 3))
    assert again.new == ()


def test_a_source_down_on_first_run_is_baselined_later_not_flooded(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    down = FakeTransport({"greenhouse": gh(1), "lever": FetchError("http status 503")})
    first = run_once((A, B), down, path, date(2026, 11, 1))
    assert first.errors == ("B: http status 503",) and first.answered == 1
    up = FakeTransport({"greenhouse": gh(1), "lever": lv("x", "y")})
    second = run_once((A, B), up, path, date(2026, 11, 2))
    assert second.new == () and second.baselined == ("B",)


def test_partial_failure_does_not_forget_a_sources_roles(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    run_once((A,), FakeTransport({"greenhouse": gh(1)}), path, date(2026, 11, 1))
    run_once(
        (A,), FakeTransport({"greenhouse": FetchError("http status 500")}), path, date(2026, 11, 2)
    )
    back = run_once((A,), FakeTransport({"greenhouse": gh(1)}), path, date(2026, 11, 3))
    assert back.new == () and back.errors == ()


def test_total_outage_does_not_write_state(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    report = run_once(
        (A,), FakeTransport({"greenhouse": FetchError("http status 500")}), path, date(2026, 11, 1)
    )
    assert report.answered == 0 and not path.exists()


def test_corrupt_state_is_reported_and_kept(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    path.write_text("garbage", encoding="utf-8")
    report = run_once((A,), FakeTransport({"greenhouse": gh(1)}), path, date(2026, 11, 1))
    assert "unreadable" in report.errors[0] and (tmp_path / "s.json.corrupt").exists()
    assert report.new == ()


def test_exhausted_retries_do_not_touch_existing_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = tmp_path / "state.json"
    run_once((A,), FakeTransport({"/a/": gh(1)}), state, date(2026, 11, 1))
    before = state.read_bytes()
    calls: list[int] = []

    def down(request: urllib.request.Request, timeout: float) -> object:
        calls.append(1)
        raise urllib.error.HTTPError(request.full_url, 503, "x", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", down)
    transport = HttpTransport(max_attempts=3, sleep=lambda _s: None)
    report = run_once((A,), transport, state, date(2026, 11, 2))
    assert report.answered == 0 and len(calls) == 3
    assert state.read_bytes() == before


def test_more_live_roles_than_the_retention_limit_are_not_reported_again(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    board = FakeTransport({"greenhouse": gh(*range(5001))})
    run_once((A,), board, path, date(2026, 11, 1))
    for day in (2, 3):
        assert run_once((A,), board, path, date(2026, 11, day)).new == ()


def test_a_failed_large_source_is_not_evicted_by_a_large_healthy_one(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    b_roles = lv(*(f"b{i}" for i in range(5001)))
    healthy = gh(*range(10))
    run_once(
        (A, B), FakeTransport({"greenhouse": healthy, "lever": b_roles}), path, date(2026, 11, 1)
    )
    churned = gh(*range(10_000, 15_001))
    down = FakeTransport({"greenhouse": churned, "lever": FetchError("http status 503")})
    run_once((A, B), down, path, date(2026, 11, 2))
    up = FakeTransport({"greenhouse": churned, "lever": b_roles})
    assert run_once((A, B), up, path, date(2026, 11, 3)).new == ()


def test_only_the_failed_source_protects_its_absent_ids(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    healthy = Source("H", "greenhouse", "acme-2")
    down = Source("D", "lever", "acme")
    old = {f"greenhouse:acme-2:old{i}": "2026-01-01" for i in range(5001)}
    kept = {"lever:acme:x": "2025-01-01"}
    save_state(path, State({**old, **kept}, {"H", "D"}))
    transport = FakeTransport({"greenhouse": gh(1), "lever": FetchError("http status 503")})
    run_once((healthy, down), transport, path, date(2026, 11, 1))
    seen = load_state(path)[0].seen
    assert "lever:acme:x" in seen
    assert sum(job_id in old for job_id in seen) == 5000
