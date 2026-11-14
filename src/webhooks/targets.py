"""
Where a webhook may be sent.

Registration checks the URL's shape (scheme, host, no credentials). Every
delivery then resolves the host and refuses private, loopback, link-local,
multicast and reserved addresses, so a tenant cannot point the platform at
its own internal network (SSRF). Development and tests can relax both checks
through WEBHOOKS__ALLOW_PRIVATE_TARGETS and WEBHOOKS__ALLOW_HTTP.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from src.common.config.settings import WebhookSettings
from src.common.errors.exceptions import BadRequestError


class UnsafeTargetError(Exception):
    """The endpoint resolves to an address the platform will not call."""


def validate_endpoint_url(url: str, settings: WebhookSettings) -> str:
    parts = urlsplit(url.strip())
    allowed = {"https", "http"} if settings.allow_http else {"https"}
    if parts.scheme not in allowed:
        raise BadRequestError("The webhook URL must use https.")
    if not parts.hostname:
        raise BadRequestError("The webhook URL needs a host name.")
    if parts.username or parts.password:
        raise BadRequestError("The webhook URL must not contain credentials.")
    if len(url) > 2048:
        raise BadRequestError("The webhook URL is too long.")
    if not settings.allow_private_targets:
        try:
            address = ipaddress.ip_address(parts.hostname)
        except ValueError:
            if parts.hostname in ("localhost",) or parts.hostname.endswith((".localhost", ".internal", ".local")):
                raise BadRequestError("The webhook URL must be publicly reachable.") from None
        else:
            if not address.is_global:
                raise BadRequestError("The webhook URL must be publicly reachable.")
    return url.strip()


async def assert_public_target(url: str, settings: WebhookSettings) -> None:
    if settings.allow_private_targets:
        return
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeTargetError(f"could not resolve {host}") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise UnsafeTargetError(f"{host} resolves to a non-public address")
