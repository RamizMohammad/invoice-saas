"""
Application-level encryption at rest (AES-256-GCM).

What is encrypted
    stored files      every object written through EncryptedStorage (originals, page images)
    secrets in Mongo  encrypt_text / decrypt_text, for any secret stored in a document

Extraction results and logs in MongoDB rely on the database's own
encryption at rest (Atlas, or WiredTiger encrypted storage), which is a
deployment setting, not code.

Keys
    SECURITY__ENCRYPTION_KEYS  {"k1": "<base64 32 bytes>", "k2": "..."}
    SECURITY__ACTIVE_KEY_ID    "k2"   new writes use this key

Each ciphertext names its key id, so rotating means adding a key and moving
ACTIVE_KEY_ID; old objects still decrypt with the old key. Without keys the
cipher passes data through unchanged, and anything stored before
encryption was turned on keeps reading as plaintext.

Blob layout: b"EPX1" | len(kid) | kid | 12-byte nonce | ciphertext+tag.
The storage key is the associated data, so an object copied under another
tenant's key fails to decrypt.
"""

from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.common.storage.base import StorageBackend

MAGIC = b"EPX1"
TEXT_PREFIX = "enc:v1:"


class DecryptionError(Exception):
    pass


def generate_key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


class Cipher:
    def __init__(self, keys: dict[str, str], active_key_id: str | None) -> None:
        self._keys: dict[str, AESGCM] = {}
        for kid, encoded in keys.items():
            raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            if len(raw) != 32:
                raise ValueError(f"encryption key '{kid}' must be 32 bytes (base64)")
            if not kid or len(kid.encode()) > 255:
                raise ValueError("encryption key ids must be 1-255 bytes")
            self._keys[kid] = AESGCM(raw)
        if active_key_id is not None and active_key_id not in self._keys:
            raise ValueError(f"SECURITY__ACTIVE_KEY_ID '{active_key_id}' is not in SECURITY__ENCRYPTION_KEYS")
        self._active = active_key_id

    @property
    def enabled(self) -> bool:
        return self._active is not None

    def encrypt(self, data: bytes, aad: bytes = b"") -> bytes:
        if self._active is None:
            return data
        kid = self._active.encode()
        nonce = os.urandom(12)
        return MAGIC + bytes([len(kid)]) + kid + nonce + self._keys[self._active].encrypt(nonce, data, aad)

    def decrypt(self, blob: bytes, aad: bytes = b"") -> bytes:
        if not blob.startswith(MAGIC):
            return blob  # written before encryption was enabled
        try:
            kid_len = blob[4]
            kid = blob[5 : 5 + kid_len].decode()
            nonce = blob[5 + kid_len : 17 + kid_len]
            ciphertext = blob[17 + kid_len :]
            return self._keys[kid].decrypt(nonce, ciphertext, aad)
        except KeyError as exc:
            raise DecryptionError(f"unknown encryption key id {exc}") from None
        except Exception as exc:
            raise DecryptionError("ciphertext is corrupt or was moved") from exc

    def encrypt_text(self, value: str, aad: str = "") -> str:
        if self._active is None:
            return value
        return TEXT_PREFIX + base64.b64encode(self.encrypt(value.encode(), aad.encode())).decode()

    def decrypt_text(self, value: str, aad: str = "") -> str:
        if not value.startswith(TEXT_PREFIX):
            return value
        return self.decrypt(base64.b64decode(value[len(TEXT_PREFIX) :]), aad.encode()).decode()


class EncryptedStorage(StorageBackend):
    """Encrypts on put and decrypts on get; everything else passes to the wrapped backend."""

    def __init__(self, inner: StorageBackend, cipher: Cipher) -> None:
        self._inner = inner
        self._cipher = cipher

    async def put(self, key: str, data: bytes, content_type: str | None = None) -> None:
        # The content type is hidden too: the object is opaque bytes at rest.
        await self._inner.put(key, self._cipher.encrypt(data, key.encode()), "application/octet-stream")

    async def get(self, key: str) -> bytes:
        return self._cipher.decrypt(await self._inner.get(key), key.encode())

    async def delete(self, key: str) -> None:
        await self._inner.delete(key)

    async def delete_prefix(self, prefix: str) -> int:
        return await self._inner.delete_prefix(prefix)

    async def exists(self, key: str) -> bool:
        return await self._inner.exists(key)

    async def ping(self) -> None:
        await self._inner.ping()

    async def close(self) -> None:
        await self._inner.close()

    def __getattr__(self, name: str):  # e.g. LocalStorage.list_keys used by retention
        return getattr(self._inner, name)
