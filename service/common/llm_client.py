from __future__ import annotations

import logging
from typing import TypeVar

from google.genai import Client
from google.genai.types import (
    GenerateContentConfig,
    GenerateContentResponse,
    HttpOptions,
    HttpRetryOptions,
)
from pydantic import BaseModel

from service.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

# Ретрай транзиентных ошибок Vertex (502 Bad Gateway, 429, 503 и пр.)
# с экспоненциальным бэкоффом и джиттером.
_RETRY_OPTIONS = HttpRetryOptions(
    attempts=5,
    initial_delay=1.0,
    max_delay=30.0,
    exp_base=2.0,
    jitter=1.0,
    http_status_codes=[429, 500, 502, 503, 504],
)


class LLMClient:
    """Клиент для структуризации текстовых раскрытий через LLM."""

    def __init__(self) -> None:
        """Инициализация клиента из конфига."""
        self.client: Client = Client(
            enterprise=True,
            project=settings.llm_project,
            location=settings.llm_location,
            http_options=HttpOptions(retry_options=_RETRY_OPTIONS),
        )

    async def parse(self, text: str, *, prompt: str, schema: type[T]) -> T | None:
        """Извлекает структуру `schema` из текста согласно `prompt`."""
        logger.info("LLM parse: schema=%s, len=%d", schema.__name__, len(text))
        response: GenerateContentResponse = await self.client.aio.models.generate_content(
            model=settings.llm_model,
            contents=text,
            config=GenerateContentConfig(
                system_instruction=prompt,
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0,
            ),
        )

        parsed = response.parsed
        print(parsed)
        if isinstance(parsed, schema):
            return parsed
        return None
