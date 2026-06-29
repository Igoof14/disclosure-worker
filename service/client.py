import logging
from collections.abc import Sequence
from itertools import cycle
from typing import cast
from urllib.parse import urlsplit

from curl_cffi import requests
from curl_cffi.requests import ProxySpec

logger = logging.getLogger(__name__)


class ProxyRotator:
    """Round-robin proxy provider."""

    def __init__(self, proxy_urls: Sequence[str]) -> None:
        """Create rotator from normalized proxy URLs."""
        self._proxy_urls: tuple[str, ...] = tuple(proxy_urls)
        self._proxy_cycle: cycle[str] | None = cycle(self._proxy_urls) if self._proxy_urls else None

    def next_proxy(self) -> str | None:
        """Return the next proxy URL, or None for direct connection."""
        if self._proxy_cycle is None:
            return None
        return next(self._proxy_cycle)


class DisclosureClient:
    """Клиент Disclosure."""

    def __init__(self):
        """Инициализация."""
        pass

    async def get_page(self, url, proxy_url):
        """Получает страницу для парсинга."""
        proxies = make_proxy_spec(proxy_url)
        try:
            async with requests.AsyncSession() as session:
                response = await session.get(
                    url,
                    impersonate="chrome136",
                    proxies=proxies,  # type: ignore
                )

            logger.info(f"Requests successful with proxy: %s", redact_proxy(proxy_url))
            response.raise_for_status()
            return response.text
        except Exception as exc:
            logger.warning(
                "e-disclosure request failed, proxy: %s, error: %s, url: %s",
                redact_proxy(proxy_url),
                exc,
                url,
            )


def make_proxy_spec(proxy_url: str | None) -> dict[str, str] | None:
    """Return curl_cffi proxy mapping for HTTP and HTTPS requests."""
    if proxy_url is None:
        return None
    return {"http": proxy_url, "https": proxy_url}


def redact_proxy(proxy_url: str | None) -> str:
    """Return a proxy URL safe for logs."""
    if proxy_url is None:
        return "direct connection"
    parsed = urlsplit(proxy_url)
    host = parsed.hostname or "unknown-host"
    port = f":{parsed.port}" if parsed.port else ""
    scheme = parsed.scheme or "http"
    return f"{scheme}://***@{host}{port}"
