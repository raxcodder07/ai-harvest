"""Tests for PDF ingestion, .env provider import, and project file read."""

from __future__ import annotations

import base64
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend.api.main import create_app
from backend.config import Settings

# Minimal valid single-page PDF bytes (standard blank PDF skeleton)
_MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
    b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
    b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n0000000009 00000 n \n"
    b"0000000058 00000 n \n0000000115 00000 n \n"
    b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n182\n%%EOF\n"
)


@pytest.fixture
async def w_client(tmp_path: Path) -> AsyncGenerator[AsyncClient, None]:
    db_file = tmp_path / "wiring.db"
    settings = Settings(
        ai_harvest_env="testing",
        ai_harvest_profile="lite",
        database_url=f"sqlite+aiosqlite:///{db_file}",
        ai_harvest_workspace_root=str(tmp_path / "ws"),
        nvidia_api_key="nvapi-test_placeholder_not_real_1234567890",
    )
    settings.resolve_secrets()
    app = create_app(settings=settings, init_db_on_startup=True)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac,
    ):
        yield ac


async def test_env_import_pdf_ingest_and_project_read(w_client: AsyncClient) -> None:
    reg = (
        await w_client.post(
            "/api/v1/auth/register",
            json={
                "email": "wire@example.com",
                "display_name": "Wire",
                "password": "StrongPassword!123",
            },
        )
    ).json()
    h = {"Authorization": f"Bearer {reg['access_token']}"}
    ws = reg["default_workspace"]["id"]

    # Import configured .env providers into encrypted Vault (never returns raw key)
    imp = await w_client.post(f"/api/v1/providers/import-env?workspace_id={ws}", headers=h)
    assert imp.status_code == 200
    assert "NVIDIA NIM" in imp.json()["imported"]
    assert "not_real_1234567890" not in imp.text

    # Second import skips already-existing provider
    imp2 = await w_client.post(f"/api/v1/providers/import-env?workspace_id={ws}", headers=h)
    assert "NVIDIA NIM" in imp2.json()["skipped_existing"]

    # PDF ingestion rejects non-PDF and accepts valid PDF
    bad_pdf = await w_client.post(
        "/api/v1/knowledge/ingest-pdf",
        headers=h,
        json={
            "workspace_id": ws,
            "filename": "fake.pdf",
            "content_base64": base64.b64encode(b"not a pdf").decode(),
        },
    )
    assert bad_pdf.status_code == 400

    good_pdf = await w_client.post(
        "/api/v1/knowledge/ingest-pdf",
        headers=h,
        json={
            "workspace_id": ws,
            "filename": "sample.pdf",
            "content_base64": base64.b64encode(_MINIMAL_PDF).decode(),
        },
    )
    assert good_pdf.status_code == 201
    assert good_pdf.json()["pages"] == 1

    # Project file read + path jail
    proj = (
        await w_client.post(
            "/api/v1/projects", headers=h, json={"workspace_id": ws, "name": "Wire Proj"}
        )
    ).json()
    await w_client.post(
        f"/api/v1/projects/{proj['id']}/files",
        headers=h,
        json={"rel_path": "notes.md", "content": "# Hello"},
    )
    read_ok = await w_client.get(
        f"/api/v1/projects/{proj['id']}/files?rel_path=notes.md", headers=h
    )
    assert read_ok.status_code == 200
    assert read_ok.json()["content"] == "# Hello"

    read_bad = await w_client.get(
        f"/api/v1/projects/{proj['id']}/files?rel_path=../../etc/passwd", headers=h
    )
    assert read_bad.status_code == 400
