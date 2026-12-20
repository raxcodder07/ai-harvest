"""Unit tests for config, secret redaction, vault, auth, and host telemetry."""

from __future__ import annotations

import pytest

from backend.config import Settings
from backend.monitoring.logging import REDACTED, redact_data, redact_text
from backend.monitoring.resources import collect_system_resources
from backend.security.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from backend.security.vault import SecretVault, mask_secret


def test_production_rejects_missing_secrets() -> None:
    cfg = Settings(
        ai_harvest_env="production",
        ai_harvest_master_key="",
        ai_harvest_jwt_secret="CHANGE_ME_BEFORE_USE",
    )
    with pytest.raises(RuntimeError, match="Production mode requires explicit"):
        cfg.resolve_secrets()


def test_redaction_strips_tokens_and_sensitive_keys() -> None:
    sample = "Authorization: Bearer abc123def456 key=sk-proj_1234567890abcdef"
    redacted = redact_text(sample)
    assert "abc123def456" not in redacted
    assert "sk-proj_1234567890abcdef" not in redacted
    assert REDACTED in redacted

    payload = {"api_key": "supersecret", "password": "pw", "model": "qwen3.5:0.8b"}
    sanitized = redact_data(payload)
    assert sanitized["api_key"] == REDACTED
    assert sanitized["password"] == REDACTED
    assert sanitized["model"] == "qwen3.5:0.8b"


def test_password_hash_and_verify() -> None:
    hashed = hash_password("StrongPass!2026")
    assert hashed != "StrongPass!2026"
    assert verify_password("StrongPass!2026", hashed) is True
    assert verify_password("WrongPass!", hashed) is False


def test_vault_roundtrip_and_wrong_key() -> None:
    vault = SecretVault("my-master-secret-value")
    ciphertext, hint = vault.encrypt("sk-1234567890abcdef")
    assert b"sk-1234567890abcdef" not in ciphertext
    assert hint == "sk-...cdef"
    assert vault.decrypt(ciphertext) == "sk-1234567890abcdef"
    assert mask_secret("short") == "****"

    other_vault = SecretVault("different-master-key")
    with pytest.raises(ValueError, match="Unable to decrypt"):
        other_vault.decrypt(ciphertext)


def test_jwt_create_and_decode() -> None:
    cfg = Settings(ai_harvest_env="testing")
    cfg.resolve_secrets()
    token, jti, _exp = create_access_token(user_id="usr-1", email="a@example.com", settings=cfg)
    decoded = decode_access_token(token, cfg)
    assert decoded["sub"] == "usr-1"
    assert decoded["jti"] == jti
    assert decoded["iss"] == "ai-harvest"


def test_collect_system_resources_reports_real_values() -> None:
    cfg = Settings(ai_harvest_env="testing")
    res = collect_system_resources(cfg)
    assert res["memory"]["total_mib"] > 0
    assert res["memory"]["available_mib"] >= 0
    assert res["disk"]["total_gib"] > 0
    assert res["cpu"]["logical_cores"] >= 1
    assert isinstance(res["guards"]["can_launch_browser"], bool)
    assert isinstance(res["guards"]["can_launch_local_model"], bool)
