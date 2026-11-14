from __future__ import annotations

import pytest

from src.common.config.settings import AppSettings, Environment, Settings, WebhookSettings
from src.common.errors.exceptions import BadRequestError
from src.webhooks.signing import new_signing_secret, signature_header, verify_signature
from src.webhooks.targets import UnsafeTargetError, assert_public_target, validate_endpoint_url


def test_signature_round_trip_and_tamper():
    secret = new_signing_secret()
    body = b'{"id":"evt_1"}'
    header = signature_header(secret, body, timestamp=1_700_000_000)
    assert header.startswith("t=1700000000,v1=")
    assert verify_signature(secret, body, header, now=1_700_000_100)
    assert not verify_signature(secret, body + b" ", header, now=1_700_000_100)
    assert not verify_signature("whsec_other", body, header, now=1_700_000_100)
    # Too old: a replayed request is refused.
    assert not verify_signature(secret, body, header, now=1_700_001_000)
    assert not verify_signature(secret, body, "garbage")


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/hook",
        "https://user:pw@example.com/hook",
        "https://127.0.0.1/hook",
        "https://10.1.2.3/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/hook",
        "https://db.internal/hook",
        "https:///nohost",
    ],
)
def test_unsafe_urls_are_refused(url):
    with pytest.raises(BadRequestError):
        validate_endpoint_url(url, WebhookSettings())


def test_public_url_is_accepted():
    assert validate_endpoint_url(" https://hooks.example.com/x ", WebhookSettings()) == "https://hooks.example.com/x"


async def test_delivery_refuses_private_resolution():
    with pytest.raises(UnsafeTargetError):
        await assert_public_target("https://127.0.0.1/hook", WebhookSettings())
    await assert_public_target("https://127.0.0.1/hook", WebhookSettings(allow_private_targets=True))


def test_production_forces_safe_webhooks():
    settings = Settings(
        app=AppSettings(environment=Environment.PRODUCTION),
        auth={"jwt_secret": "x" * 40, "api_key_pepper": "y" * 40},
        webhooks=WebhookSettings(allow_private_targets=True, allow_http=True),
    )
    assert settings.webhooks.allow_private_targets is False and settings.webhooks.allow_http is False
    with pytest.raises(BadRequestError):
        validate_endpoint_url("http://hooks.example.com/x", settings.webhooks)
