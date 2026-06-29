from functools import cached_property

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфиг сервиса."""

    proxy: str
    database_url: str

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
    )

    @cached_property
    def proxy_urls(self) -> tuple[str, ...]:
        """Return proxies normalized to URLs accepted by curl_cffi."""
        if not self.proxy:
            return ()
        return tuple(
            proxy_url
            for raw_proxy in self.proxy.split(",")
            if (proxy_url := normalize_proxy_url(raw_proxy.strip()))
        )


def normalize_proxy_url(raw_proxy: str) -> str | None:
    """Normalize proxy from host:port:user:password or URL format."""
    if not raw_proxy:
        return None
    if "://" in raw_proxy:
        return raw_proxy

    parts = raw_proxy.split(":")
    if len(parts) == 4:
        host, port, username, password = parts
        return f"http://{username}:{password}@{host}:{port}"
    if len(parts) == 2:
        host, port = parts
        return f"http://{host}:{port}"

    raise ValueError(
        f"Proxy must be URL, host:port or host:port:username:password; got {raw_proxy!r}",
    )


settings = Settings()  # type: ignore
