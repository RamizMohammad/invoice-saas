from __future__ import annotations

import logging

import pytest

from src.common.security.crypto import Cipher, DecryptionError, EncryptedStorage, generate_key
from src.common.security.redaction import RedactionFilter, redact
from src.common.storage.local import LocalStorage


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("GSTIN 27AAPFU0939F1ZV repaired", "GSTIN 27*********1ZV repaired"),
        ("pan=AAPFU0939F", "pan=AA*******F"),
        ("user rohan.c@example.com signed up", "user r***@example.com signed up"),
        ("aadhaar 2345 6789 0123", "aadhaar ********0123"),
        ("phone +91 98765 43210", "phone ******3210"),
        ("account 123456789012", "account ******9012"),
    ],
)
def test_redaction_masks_pii(raw, masked):
    assert redact(raw) == masked


def test_redaction_keeps_operational_values():
    line = "document=doc_6736a0f1c2e4b5a9d8f7e6c1 | size=20480B | pages=12 | total=11800.50 | took 152ms | 2026-11-14"
    assert redact(line) == line


def test_redaction_filter_covers_args_and_exceptions():
    record = logging.LogRecord("x", logging.ERROR, __file__, 1, "GSTIN %s", ("27AAPFU0939F1ZV",), None)
    try:
        raise ValueError("bad pan AAPFU0939F")
    except ValueError:
        import sys

        record.exc_info = sys.exc_info()
    RedactionFilter().filter(record)
    assert record.getMessage() == "GSTIN 27*********1ZV"
    assert "AAPFU0939F" not in record.exc_text and "AA*******F" in record.exc_text


def test_cipher_round_trip_rotation_and_binding():
    k1, k2 = generate_key(), generate_key()
    old = Cipher({"k1": k1}, "k1")
    blob = old.encrypt(b"%PDF-1.4 secret", b"tenants/t1/doc")
    assert blob.startswith(b"EPX1") and b"secret" not in blob

    rotated = Cipher({"k1": k1, "k2": k2}, "k2")
    assert rotated.decrypt(blob, b"tenants/t1/doc") == b"%PDF-1.4 secret"  # old key still reads
    assert rotated.encrypt(b"x")[5:7] == b"k2"
    with pytest.raises(DecryptionError):
        rotated.decrypt(blob, b"tenants/t2/doc")  # moved to another key
    with pytest.raises(DecryptionError):
        Cipher({"k2": k2}, "k2").decrypt(blob, b"tenants/t1/doc")  # key removed
    assert rotated.decrypt(b"plain legacy bytes") == b"plain legacy bytes"

    text = rotated.encrypt_text("whsec_abc", "ten_1")
    assert text.startswith("enc:v1:") and rotated.decrypt_text(text, "ten_1") == "whsec_abc"
    assert Cipher({}, None).encrypt_text("whsec_abc") == "whsec_abc"


def test_cipher_rejects_bad_config():
    with pytest.raises(ValueError):
        Cipher({"k1": "c2hvcnQ="}, "k1")
    with pytest.raises(ValueError):
        Cipher({"k1": generate_key()}, "k9")


async def test_encrypted_storage(tmp_path):
    inner = LocalStorage(tmp_path)
    storage = EncryptedStorage(inner, Cipher({"k1": generate_key()}, "k1"))
    await storage.put("tenants/t1/documents/d1/original.pdf", b"%PDF-1.4 body", "application/pdf")
    assert (await inner.get("tenants/t1/documents/d1/original.pdf")).startswith(b"EPX1")
    assert await storage.get("tenants/t1/documents/d1/original.pdf") == b"%PDF-1.4 body"
    assert await storage.delete_prefix("tenants/t1/documents/d1/") == 1
