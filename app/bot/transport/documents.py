import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from config import settings


class MediaDownloadError(RuntimeError):
    """Media URL or response failed security validation."""


def validate_media_url(url: str) -> httpx.URL:
    if not isinstance(url, str) or not url or len(url) > settings.MAX_MEDIA_URL_LENGTH:
        raise MediaDownloadError("Invalid media URL length")
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        raise MediaDownloadError("Invalid media URL") from exc
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password:
        raise MediaDownloadError("Media URL must be HTTPS without credentials")
    if parsed.port not in (None, 443):
        raise MediaDownloadError("Media URL port is not allowed")
    if host not in settings.media_allowed_hosts:
        raise MediaDownloadError("Media host is not allowed")
    if not settings.media_allowed_hosts:
        raise MediaDownloadError("Media host allowlist is empty")
    return httpx.URL(url)


async def _validate_dns(host: str, port: int) -> None:
    addresses = await asyncio.to_thread(socket.getaddrinfo, host, port, type=socket.SOCK_STREAM)
    if not addresses:
        raise MediaDownloadError("Media host did not resolve")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if not ip.is_global:
            raise MediaDownloadError("Media host resolves to a non-public address")


async def download_file(url: str) -> bytes:
    validated = validate_media_url(url)
    port = validated.port or 443
    await _validate_dns(validated.host, port)
    async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
        try:
            async with asyncio.timeout(settings.MEDIA_DOWNLOAD_TIMEOUT):
                async with client.stream(
                    "GET",
                    validated,
                    headers={"Accept-Encoding": "identity"},
                ) as response:
                    if response.is_redirect:
                        raise MediaDownloadError("Media redirects are not allowed")
                    response.raise_for_status()
                    encoding = response.headers.get("content-encoding", "identity").lower()
                    if encoding != "identity":
                        raise MediaDownloadError("Compressed media responses are not allowed")
                    content_length = response.headers.get("content-length")
                    if content_length and int(content_length) > settings.MEDIA_MAX_BYTES:
                        raise MediaDownloadError("Media file is too large")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > settings.MEDIA_MAX_BYTES:
                            raise MediaDownloadError("Media file is too large")
                    return bytes(body)
        except (httpx.HTTPError, OSError, ValueError) as exc:
            raise MediaDownloadError("Media download failed") from exc
