"""Authenticated AES-256-GCM secret encryption helper for DB-stored integration credentials."""

from __future__ import annotations

import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

MIN_ENCRYPTION_KEY_LENGTH = 32
_ENVELOPE_PREFIX = "enc:v1:"
_NONCE_BYTES = 12
_HKDF_SALT = b"alfheim-task:secret-cipher:v1"
_HKDF_INFO = b"aes-256-gcm"


class SecretCipherError(Exception):
    """Base error raised when encrypting or decrypting stored application secrets."""


class EncryptionNotConfiguredError(SecretCipherError):
    """Raised when an encrypted secret operation requires APP_ENCRYPTION_KEY."""


class SecretDecryptionError(SecretCipherError):
    """Raised when a stored ciphertext is malformed, tampered, or bound to a different key/AAD."""


class SecretCipher:
    """HKDF-SHA256 + AES-256-GCM cipher with per-record nonce and AAD context binding."""

    def __init__(self, master_key: str | None) -> None:
        normalized = (master_key or "").strip()
        if not normalized:
            self._aesgcm: AESGCM | None = None
            return
        if len(normalized) < MIN_ENCRYPTION_KEY_LENGTH:
            raise ValueError(
                f"APP_ENCRYPTION_KEY must be at least {MIN_ENCRYPTION_KEY_LENGTH} characters"
            )
        # Derive a fixed 256-bit key so operators may provide hex, base64, or passphrase strings.
        derived_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=_HKDF_SALT,
            info=_HKDF_INFO,
        ).derive(normalized.encode("utf-8"))
        self._aesgcm = AESGCM(derived_key)

    @property
    def is_configured(self) -> bool:
        """Return True when a valid server-side encryption key is loaded."""
        return self._aesgcm is not None

    def encrypt(self, plaintext: str, *, aad: str) -> str:
        """Encrypt plaintext with a random 96-bit nonce and associated authenticated data."""
        if self._aesgcm is None:
            raise EncryptionNotConfiguredError(
                "APP_ENCRYPTION_KEY must be configured before saving encrypted secrets"
            )
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = self._aesgcm.encrypt(
            nonce,
            plaintext.encode("utf-8"),
            aad.encode("utf-8"),
        )
        encoded = base64.urlsafe_b64encode(nonce + ciphertext).decode("ascii")
        return f"{_ENVELOPE_PREFIX}{encoded}"

    def decrypt(self, token: str, *, aad: str) -> str:
        """Verify and decrypt a versioned ciphertext envelope against the expected AAD."""
        if self._aesgcm is None:
            raise EncryptionNotConfiguredError(
                "APP_ENCRYPTION_KEY must be configured to decrypt stored secrets"
            )
        if not token.startswith(_ENVELOPE_PREFIX):
            raise SecretDecryptionError("Unsupported or malformed encrypted secret format")

        payload_b64 = token[len(_ENVELOPE_PREFIX) :]
        try:
            raw = base64.urlsafe_b64decode(payload_b64.encode("ascii"))
        except Exception as exc:
            raise SecretDecryptionError("Stored secret payload is not valid base64") from exc

        if len(raw) <= _NONCE_BYTES:
            raise SecretDecryptionError("Stored secret payload is truncated")

        nonce = raw[:_NONCE_BYTES]
        ciphertext = raw[_NONCE_BYTES:]
        try:
            plaintext_bytes = self._aesgcm.decrypt(nonce, ciphertext, aad.encode("utf-8"))
        except InvalidTag as exc:
            raise SecretDecryptionError(
                "Failed to authenticate stored secret; verify APP_ENCRYPTION_KEY"
            ) from exc

        try:
            return plaintext_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SecretDecryptionError("Decrypted secret is not valid UTF-8") from exc
