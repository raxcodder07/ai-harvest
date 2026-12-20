"""Encrypted credential vault for API keys and external integration tokens."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


def _derive_fernet_key(master_key: str) -> bytes:
    """Accept a valid Fernet key directly or deterministically derive a 32-byte key."""
    raw = master_key.encode("utf-8")
    try:
        decoded = base64.urlsafe_b64decode(raw)
        if len(decoded) == 32:
            return raw
    except Exception:
        pass
    digest = hashlib.sha256(raw).digest()
    return base64.urlsafe_b64encode(digest)


def mask_secret(plaintext: str) -> str:
    """Generate a non-reversible masked hint suitable for UI display."""
    cleaned = plaintext.strip()
    if len(cleaned) <= 8:
        return "****"
    return f"{cleaned[:3]}...{cleaned[-4:]}"


class SecretVault:
    """Encrypts and decrypts workspace secrets with a process master key."""

    def __init__(self, master_key: str) -> None:
        if not master_key:
            raise ValueError("Master key must not be empty.")
        self._fernet = Fernet(_derive_fernet_key(master_key))

    def encrypt(self, plaintext: str) -> tuple[bytes, str]:
        if not plaintext or not plaintext.strip():
            raise ValueError("Secret value must not be empty.")
        ciphertext = self._fernet.encrypt(plaintext.encode("utf-8"))
        return ciphertext, mask_secret(plaintext)

    def decrypt(self, ciphertext: bytes) -> str:
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Unable to decrypt secret with the configured master key.") from exc
