from __future__ import annotations

import logging
from typing import TypeVar

from google.genai import Client
from google.genai.types import GenerateContentConfig, GenerateContentResponse
from pydantic import BaseModel

from service.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMClient:
    """Клиент для структуризации текстовых раскрытий через LLM."""

    def __init__(self) -> None:
        """Инициализация клиента из конфига."""
        self.client: Client = Client(
            enterprise=True,
            project=settings.llm_project,
            location=settings.llm_location,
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
        if isinstance(parsed, schema):
            return parsed
        return None
