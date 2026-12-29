from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

from jobwatch.cli import main
from tests.helpers import FakeTransport

TOML = '[[source]]\nname = "A"\nkind = "greenhouse"\ntoken = "a"\n'
JOB = {
    "id": 1,
    "title": "Caf\u00e9 Engineer \U0001f680",
    "location": {"name": "Remote"},
    "absolute_url": "https://x.test/1",
}


@pytest.mark.parametrize(
    ("encoding", "title"),
    [
        ("cp1252", "Caf\u00e9 Engineer \\U0001f680"),
        ("ascii", "Caf\\xe9 Engineer \\U0001f680"),
        ("utf-8", "Caf\u00e9 Engineer \U0001f680"),
    ],
)
def test_new_roles_are_reported_whatever_stdout_can_encode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, encoding: str, title: str
) -> None:
    (tmp_path / "s.toml").write_text(TOML, encoding="utf-8")
    args = ["--config", str(tmp_path / "s.toml"), "--state", str(tmp_path / "state.json")]
    raw = io.BytesIO()
    stdout = io.TextIOWrapper(raw, encoding=encoding)
    monkeypatch.setattr(sys, "stdout", stdout)
    assert main(args, FakeTransport({"greenhouse": {"jobs": []}})) == 0

    assert main(args, FakeTransport({"greenhouse": {"jobs": [JOB]}})) == 0

    stdout.flush()
    out = raw.getvalue().decode(encoding)
    assert "New remote roles (1)" in out and title in out


def test_missing_stdout_does_not_crash(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "s.toml").write_text(TOML, encoding="utf-8")
    args = ["--config", str(tmp_path / "s.toml"), "--state", str(tmp_path / "state.json")]
    monkeypatch.setattr(sys, "stdout", None)
    assert main(args, FakeTransport({"greenhouse": {"jobs": []}})) == 0

    assert main(args, FakeTransport({"greenhouse": {"jobs": [JOB]}})) == 0
