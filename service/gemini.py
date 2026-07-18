from __future__ import annotations

import logging

from google.genai import Client
from google.genai.types import GenerateContentConfig, GenerateContentResponse

from .schemas import CollectionSecuritiesPaymentDisclosureLLM

logger = logging.getLogger(__name__)

PAYMENT_PROMPT = """
Ты — эксперт по анализу раскрытия платежной информации облигаций эмитентов.

Твоя задача — извлечь структурированные данные из сообщений о выплатах.

Правила:

- Используй только информацию из документа.
- Не придумывай значения.
- Не делай предположений.
- Если поле отсутствует — верни null.
- Все даты возвращай в формате YYYY-MM-DD.
- Для payment_categories используй только значения enum.
- Для payment_form используй только значения enum.
- Все денежные суммы возвращай числом без валюты.
- Если документ не относится к выплатам, верни пустые поля.
- Если документ содержит несколько выплат, извлеки сведения, для каждой, отдельными структурами, согласно этим правилам.
- Обрабатывай только выплаты по облигациям, выплаты дивидинтов по акция и прочее обрабатывать не нужно.
"""


class LLMService:
    """Сервис для работы с LLM."""

    def __init__(self):
        """Инициализация клиента."""
        self.client: Client = Client(
            enterprise=True,
            project="bond-invest",
            location="europe-west3",
        )

    async def pars_payment(self, text) -> CollectionSecuritiesPaymentDisclosureLLM | None:
        """Асинхронная функция для структуризации текстового документа."""
        logger.info(f"Получен текст длинной: {len(text)}")
        response: GenerateContentResponse = self.client.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=GenerateContentConfig(
                system_instruction=PAYMENT_PROMPT,
                response_mime_type="application/json",
                response_schema=CollectionSecuritiesPaymentDisclosureLLM,
                temperature=0,
            ),
        )

        llm_response = response.parsed
        print(llm_response)
        if isinstance(llm_response, CollectionSecuritiesPaymentDisclosureLLM):
            return llm_response
        return None
