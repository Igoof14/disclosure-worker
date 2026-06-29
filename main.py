import logging

from fastapi import FastAPI

from service.client import DisclosureClient, ProxyRotator
from service.config import settings
from service.gemini import LLMService
from service.parsing import HtmlParser
from service.schemas import DisclosureEventItem

logger = logging.getLogger(__name__)

app = FastAPI()
llm = LLMService()
proxy_rotator = ProxyRotator(settings.proxy_urls)
client = DisclosureClient()
parser = HtmlParser()


@app.post("/pars-payment")
async def tasks(payload: DisclosureEventItem):
    """Обработчик /pars-payment."""
    event_url = "https://e-disclosure.ru/portal/event.aspx?EventId=" + payload.pseudo_guid
    proxy = proxy_rotator.next_proxy()
    print(event_url)

    response = await client.get_page(url=event_url, proxy_url=proxy)
    print(response)
    text = None
    if isinstance(response, str):
        text = parser.parse_event(response)

    print(f"request: {payload}")
    result = None
    print(text)
    if text:
        result = await llm.pars_payment(response)

    print(f"response: {result}")
    return {"ok": True}
