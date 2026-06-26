import logging

from curl_cffi import requests
from fastapi import FastAPI

from service.gemini import LLMService
from service.parsing import parse_event

app = FastAPI()
logger = logging.getLogger(__name__)
ml_model = LLMService()

session = requests.Session()
session.proxies.update(
    {
        "http": "http://zqWPwa8t:KhRH5Sq1@85.142.81.192:63356",
        "https": "http://zqWPwa8t:KhRH5Sq1@85.142.81.192:63356",
    }
)


@app.post("/pars-payment")
async def tasks(payload: dict):

    event_url = "https://e-disclosure.ru/portal/event.aspx?EventId=" + payload["pseudo_guid"]
    event = session.get(
        event_url,
        impersonate="chrome136",
    )

    event_data = parse_event(event.text)
    text = event_data.get("raw_text")
    result = await ml_model.pars_payment(text)
    print(result)
    return {"ok": True}


async def run():
    event_url = "https://e-disclosure.ru/portal/event.aspx?EventId=wJPQBVpGXkyHQW44qlbO1g-B-B"
    event = session.get(
        event_url,
        impersonate="chrome136",
    )

    event_data = parse_event(event.text)
    text = event_data.get("raw_text")
    result = await ml_model.pars_payment(text)
    from pprint import pprint

    print(type(result))
    pprint(result)


if __name__ == "__main__":
    import asyncio

    asyncio.run(run())
