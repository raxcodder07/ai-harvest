"""Unit & lightweight app tests for security hardening additions."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.config import Settings
from backend.security.rate_limit import SlidingWindowRateLimiter


def test_sliding_window_rate_limiter_enforces_and_resets() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.allow("login:1.2.3.4:a@example.com", now=100.0) == (True, 0)
    assert limiter.allow("login:1.2.3.4:a@example.com", now=101.0) == (True, 0)
    allowed, retry_after = limiter.allow("login:1.2.3.4:a@example.com", now=102.0)
    assert allowed is False
    assert retry_after >= 1
    # Different key is unaffected
    assert limiter.allow("login:5.6.7.8:a@example.com", now=102.0) == (True, 0)
    # After window expires, allowed again
    assert limiter.allow("login:1.2.3.4:a@example.com", now=111.0) == (True, 0)


def test_security_headers_and_request_id_sanitization() -> None:
    settings = Settings(
        ai_harvest_env="testing",
        database_url="sqlite+aiosqlite:///:memory:",
    )
    app = create_app(settings=settings, init_db_on_startup=False)
    client = TestClient(app)

    res = client.get("/api/v1/health", headers={"X-Request-ID": "bad id; drop table"})
    assert res.status_code == 200
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "geolocation=()" in res.headers["permissions-policy"]
    assert res.headers["x-request-id"].startswith("req_")

    ok_res = client.get("/api/v1/health", headers={"X-Request-ID": "trace-abc_123.9"})
    assert ok_res.headers["x-request-id"] == "trace-abc_123.9"


def test_production_hides_openapi_docs() -> None:
    from cryptography.fernet import Fernet

    settings = Settings(
        ai_harvest_env="production",
        database_url="sqlite+aiosqlite:///:memory:",
        ai_harvest_master_key=Fernet.generate_key().decode(),
        ai_harvest_jwt_secret="x" * 48,
    )
    app = create_app(settings=settings, init_db_on_startup=False)
    client = TestClient(app)

    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/v1/health").status_code == 200
