"""Scaffold smoke test: the package is importable and the test client works warning-free.

Replaced by real tests in later milestones.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

import waitlist


def test_package_imports() -> None:
    assert waitlist.__doc__


def test_testclient_runs_without_deprecation_warnings() -> None:
    app = FastAPI()

    @app.get("/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    assert TestClient(app).get("/ping").json() == {"ok": True}
