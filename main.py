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
LINE_NUM_RE = re.compile(r"^\s*(\d+(?:\.\d+)*)(?:\.)?\s+", re.MULTILINE)


def extract_isin(text: str) -> list[str]:
    if not text:
        return []
    return list(dict.fromkeys(ISIN_RE.findall(text)))


def parse_fields(raw_text: str) -> dict:
    fields = {}
    if not raw_text:
        return fields
    matches = list(LINE_NUM_RE.finditer(raw_text))
    for i, m in enumerate(matches):
        num = m.group(1)
        if "." not in num:
            continue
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

def fetch_event_details(event_url: str, session) -> dict | None:
    for attempt in range(3):
        try:
            response = session.get(event_url, impersonate="chrome", timeout=30)
            response.raise_for_status()
            if "Не найдено" in response.text[:500]:
                logger.warning(f"Страница не найдена: {event_url}")
                return None

            event_data = parse_event(response.text)
            if event_data.get("message_id"):
                return event_data
            else:
                logger.warning(f"Не удалось извлечь message_id из {event_url}")
        except requests.RequestException as e:
            logger.warning(
                f"Попытка {attempt + 1}/{3} для {event_url} ошибка: {e}"
            )
            if attempt < 3 - 1:
                time.sleep(2 * (attempt + 1))
            else:
                logger.error(f"Все попытки для {event_url} провалились")
        except Exception as e:
            logger.error(f"Неожиданная ошибка при парсинге {event_url}: {e}")
            break
    return None

@app.post("/pars-payment")
async def tasks(payload: dict):

    request_session = requests.Session()
    request_session.proxies.update(
        {"http": "http://zqWPwa8t:KhRH5Sq1@85.142.81.192:63356"}
    )
    event_url =  urljoin("https://e-disclosure.ru/portal/event.aspx?EventId=3vJiWeF4QkC8D7R8aoAMmw-B-B", payload.get("pseudo_guid"))
    print(event_url)
    event_data =  fetch_event_details(event_url=event_url, session=request_session)
    print(event_data)
    return {"ok": True}