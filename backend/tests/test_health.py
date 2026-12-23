"""Phase 1 API tests: health endpoint and static frontend."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.config import STORAGE_SUBDIRS
from backend.main import app
from run import load_env


ENV_NEW = "IMAGE3D_T7_NEW"
ENV_KEEP = "IMAGE3D_T7_KEEP"


def _forget_after_test(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Make monkeypatch restore the variable's original state at teardown.

    load_env sets os.environ directly, so this setenv/delenv pair records
    the original state; the teardown then removes whatever the test left.
    """
    monkeypatch.setenv(name, "placeholder")
    monkeypatch.delenv(name)


def test_load_env_sets_missing_and_keeps_existing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _forget_after_test(monkeypatch, ENV_NEW)
    _forget_after_test(monkeypatch, ENV_KEEP)
    monkeypatch.setenv(ENV_KEEP, "from-environment")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "IMAGE3D_T7_NEW=from-file\nIMAGE3D_T7_KEEP=from-file\n", encoding="utf-8"
    )

    assert load_env(env_file) is True

    assert os.environ["IMAGE3D_T7_NEW"] == "from-file"
    assert os.environ["IMAGE3D_T7_KEEP"] == "from-environment"


def test_load_env_returns_false_for_missing_file(tmp_path: Path) -> None:
    assert load_env(tmp_path / "missing.env") is False


def test_health_reports_ok_and_storage() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "Image3D Studio"
    assert set(body["storage"]) == set(STORAGE_SUBDIRS)
    assert all(body["storage"].values())
    assert body["system"]["cpu_count"] >= 1


def test_frontend_is_served_at_root() -> None:
    with TestClient(app) as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Image3D Studio" in response.text


def test_vendored_three_js_is_served() -> None:
    with TestClient(app) as client:
        response = client.get("/vendor/three/three.module.js")

    assert response.status_code == 200
    assert "three" in response.text.lower()


def test_unknown_api_route_returns_404() -> None:
    with TestClient(app) as client:
        response = client.get("/api/does-not-exist")

    assert response.status_code == 404
