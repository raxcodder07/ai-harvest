"""Integration and security tests for Milestone 1 FastAPI API and DB layer."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.main import create_app
from backend.config import Settings


@pytest.fixture
async def client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    db_file = tmp_path / "test_ai_harvest.db"
    settings = Settings(
        ai_harvest_env="testing",
        ai_harvest_profile="lite",
        database_url=f"sqlite+aiosqlite:///{db_file}",
    )
    settings.resolve_secrets()
    app = create_app(settings=settings, init_db_on_startup=True)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


async def test_health_ready_and_resources(client: AsyncClient) -> None:
    h = await client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.headers.get("X-Request-ID", "").startswith("req_")

    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json()["status"] == "ready"
    assert r.json()["checks"]["database"]["ok"] is True

    res = await client.get("/api/v1/system/resources")
    assert res.status_code == 200
    assert res.json()["profile"] == "lite"
    assert res.json()["memory"]["total_mib"] > 0


async def test_auth_lifecycle_and_token_revocation(client: AsyncClient) -> None:
    # Unauthenticated request denied
    unauth = await client.get("/api/v1/auth/me")
    assert unauth.status_code == 401
    assert unauth.json()["error"]["code"] == "AUTH_REQUIRED"

    # Register bootstraps user + default workspace
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "display_name": "Alice",
            "password": "StrongPassword!123",
            "organization_name": "Alice Labs",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["user"]["is_superadmin"] is True
    assert body["default_workspace"]["role"] == "owner"
    assert "password_hash" not in body["user"]

    token = body["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # Logout revokes token immediately
    out = await client.post("/api/v1/auth/logout", headers=headers)
    assert out.status_code == 200

    after_logout = await client.get("/api/v1/auth/me", headers=headers)
    assert after_logout.status_code == 401

    # Login issues a fresh valid token
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword!123"},
    )
    assert login.status_code == 200
    new_token = login.json()["access_token"]
    me_after_login = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"}
    )
    assert me_after_login.status_code == 200

    # Refresh slides the session forward and returns a valid token
    refreshed = await client.post(
        "/api/v1/auth/refresh", headers={"Authorization": f"Bearer {new_token}"}
    )
    assert refreshed.status_code == 200
    assert refreshed.json()["access_token"] != new_token
    me_after_refresh = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"},
    )
    assert me_after_refresh.status_code == 200


async def test_workspace_isolation_and_audit_log(client: AsyncClient) -> None:
    alice = (
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "alice2@example.com",
                "display_name": "Alice Two",
                "password": "StrongPassword!123",
            },
        )
    ).json()
    bob = (
        await client.post(
            "/api/v1/auth/register",
            json={
                "email": "bob@example.com",
                "display_name": "Bob",
                "password": "StrongPassword!456",
            },
        )
    ).json()

    alice_headers = {"Authorization": f"Bearer {alice['access_token']}"}
    bob_headers = {"Authorization": f"Bearer {bob['access_token']}"}
    alice_ws_id = alice["default_workspace"]["id"]

    # Bob cannot read Alice's workspace, update policy, or read her audit logs
    bob_get = await client.get(f"/api/v1/workspaces/{alice_ws_id}", headers=bob_headers)
    assert bob_get.status_code == 404
    assert (
        await client.patch(
            f"/api/v1/workspaces/{alice_ws_id}/policy",
            headers=bob_headers,
            json={"privacy_policy": "local_only"},
        )
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/workspaces/{alice_ws_id}/audit-logs", headers=bob_headers)
    ).status_code == 404

    # Alice can update her policy and see immutable audit entry
    upd = await client.patch(
        f"/api/v1/workspaces/{alice_ws_id}/policy",
        headers=alice_headers,
        json={"privacy_policy": "local_only", "routing_mode": "local_first"},
    )
    assert upd.status_code == 200
    assert upd.json()["privacy_policy"] == "local_only"

    logs = await client.get(f"/api/v1/workspaces/{alice_ws_id}/audit-logs", headers=alice_headers)
    assert logs.status_code == 200
    actions = [row["action"] for row in logs.json()]
    assert "workspace.policy.update" in actions
    assert "auth.register" in actions
