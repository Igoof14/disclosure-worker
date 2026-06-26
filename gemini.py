from __future__ import annotations
from google import genai

from google.genai import types
from schemas import SecuritiesPaymentDisclosureLLM

SYSTEM_PROMPT = """
Ты — эксперт по анализу раскрытия информации эмитентов.

Твоя задача — извлечь сведения о выплатах владельцам ценных бумаг.

Правила:

- Используй только информацию из документа.
- Не придумывай значения.
- Если поле отсутствует — верни null.
- Все даты возвращай в формате YYYY-MM-DD.
- Все денежные суммы возвращай числом без валюты.
- Если документ не относится к выплатам, верни пустые поля.
"""

class MLmodel:
    def __init__(self):
        self.client = client = genai.Client(
        vertexai=True,
        project="bond-invest",
        location="europe-west3",
    )



    async def pars_payment(self, text):


        response = self.client.models.generate_content(
            model="gemini-2.5-flash",
            contents=text,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                response_schema=SecuritiesPaymentDisclosureLLM,
                temperature=0,
           )
        )
        payment = response.parsed
        print(payment)