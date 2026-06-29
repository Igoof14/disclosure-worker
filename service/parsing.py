import logging
import re

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


class HtmlParser:
    """Достает текст из html."""

    def __init__(self):
        """Инициализацию парсера."""
        pass

    ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")

    def extract_isin(self, text: str) -> list[str]:
        """Находит все ISIN-коды в тексте, без дублей, в порядке появления."""
        if not text:
            return []
        return list(dict.fromkeys(self.ISIN_RE.findall(text)))

    def parse_event(self, html: str) -> dict:
        """Парсер."""
        soup = BeautifulSoup(html, "html.parser")

        def text(sel):
            el = soup.select_one(sel)
            return el.get_text(strip=True) if el else None

        published_at = text(".time.left .date")

        message_id = None
        id_block = soup.select_one(".event-identifier")
        if id_block:
            m = re.search(r"\d+", id_block.get_text())
            message_id = m.group() if m else None

        company = text("h2")
        event_type = text("h4")

        body_div = soup.select_one("#cont_wrap div[style*='pre-wrap']")
        raw_text = body_div.get_text("\n", strip=True) if body_div else None

        logger.info(f"Parsed text: {raw_text[:50] if raw_text else None}")

        return {
            "published_at": published_at,
            "message_id": message_id,
            "company": company,
            "event_type": event_type,
            "isin_codes": self.extract_isin(text=raw_text) if raw_text else None,
            "raw_text": raw_text,
        }
