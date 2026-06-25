from fastapi import FastAPI
import logging
from curl_cffi import requests
from bs4 import BeautifulSoup
import re
import time
from urllib.parse import urljoin



app = FastAPI()
logger = logging.getLogger(__name__)

ISIN_RE = re.compile(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b")
LINE_NUM_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)*)(?:\.)?\s+",
    re.MULTILINE,
)






def extract_isin(text: str) -> list[str]:
    """Находит все ISIN-коды в тексте, без дублей, в порядке появления."""
    if not text:
        return []
    return list(dict.fromkeys(ISIN_RE.findall(text)))


def parse_fields(raw_text: str) -> dict:
    """Разбивает текст сообщения на пункты по номерам в начале строки
    (а не построчно), потому что значение поля может идти:
      - сразу после двоеточия на той же строке: "2.4. ...: 123 рубля"
      - и/или начинаться с новой строки:        "2.1. ...:\n Биржевые облигации..."
    Граница label/value — первое двоеточие внутри блока пункта.
    Заголовки разделов ("1. Общие сведения", "3. Подпись") распознаются
    как границы блоков, но не попадают в результат как поля.
    """
    fields = {}
    if not raw_text:
        return fields

    matches = list(LINE_NUM_RE.finditer(raw_text))
    for i, m in enumerate(matches):
        num = m.group(1)
        if "." not in num:
            continue  # это заголовок раздела, а не пункт — просто граница

        start = m.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw_text)
        block = raw_text[start:end]

        label, sep, value = block.partition(":")
        fields[num] = {"label": label.strip(), "value": value.strip() if sep else ""}

    return fields


def parse_event(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")

    def text(sel):
        el = soup.select_one(sel)
        return el.get_text(strip=True) if el else None

    # дата и время публикации
    published_at = text(".time.left .date")

    # код сообщения, например "код сообщения: 3772199"
    message_id = None
    id_block = soup.select_one(".event-identifier")
    if id_block:
        m = re.search(r"\d+", id_block.get_text())
        message_id = m.group() if m else None

    company = text("h2")  # "АО ГК "Азот""
    event_type = text("h4")  # заголовок типа сообщения

    # основной текст сообщения лежит в div внутри #cont_wrap
    # со стилем white-space: pre-wrap
    body_div = soup.select_one("#cont_wrap div[style*='pre-wrap']")
    raw_text = body_div.get_text("\n", strip=True) if body_div else None

    fields = parse_fields(raw_text)

    return {
        "published_at": published_at,
        "message_id": message_id,
        "company": company,
        "event_type": event_type,
        "isin_codes": extract_isin(raw_text),
        "fields": fields,
        "raw_text": raw_text,
    }


def sort_key(num: str):
    return tuple(int(p) for p in num.split("."))



@app.post("/pars-payment")
async def tasks(payload: dict):

    session = requests.Session()
    session.proxies.update({"http": "http://zqWPwa8t:KhRH5Sq1@85.142.81.192:63356",
                            "https": "http://zqWPwa8t:KhRH5Sq1@85.142.81.192:63356"})


    event_url = (
        "https://e-disclosure.ru/portal/event.aspx?EventId=" + payload["pseudo_guid"]
    )
    # event_url = "https://e-disclosure.ru/portal/event.aspx?EventId=hs-AIJkE5qEKgPb8jQTAX3g-B-B"
    event = session.get(
        event_url,
        impersonate="chrome136",
    )
    print(event.status_code)
    print(event.url)
    print(event.cookies)
    print(event.headers)
    event_data = parse_event(event.text)
    print({**event_data})

    return {"ok": True}
