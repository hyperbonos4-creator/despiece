"""Fixtures globales: clave HMAC de aprobación + servidor Playwright."""

from __future__ import annotations

import os
import socket
import threading
import time

import pytest

from despiece.validation.approval_seal import APPROVAL_SECRET_ENV

TEST_APPROVAL_SECRET = "despiece-test-approval-secret-do-not-use-in-prod"


@pytest.fixture(scope="session", autouse=True)
def _approval_secret_for_session() -> None:
    """Visible antes de los fixtures de módulo, que ya arman cartillas."""
    os.environ.setdefault(APPROVAL_SECRET_ENV, TEST_APPROVAL_SECRET)


@pytest.fixture(autouse=True)
def _approval_secret_for_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(APPROVAL_SECRET_ENV, TEST_APPROVAL_SECRET)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def browser_server():
    """Uvicorn + Chromium. Omite si falta Playwright/Chromium."""
    pytest.importorskip("playwright")
    from playwright.sync_api import sync_playwright

    try:
        import uvicorn

        from despiece.web.app import app
    except ImportError as exc:
        pytest.skip(f"deps: {exc}")

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.05)
    else:
        pytest.skip("uvicorn no arrancó")

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(headless=True)
        except Exception as exc:  # noqa: BLE001
            server.should_exit = True
            pytest.skip(f"Chromium no disponible: {exc}")
        yield {
            "browser": browser,
            "base": f"http://127.0.0.1:{port}",
        }
        browser.close()
    server.should_exit = True

