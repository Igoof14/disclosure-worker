import logging
from collections.abc import AsyncGenerator

from fastapi import Depends, FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from service.client import DisclosureClient, ProxyRotator
from service.config import settings
from service.database import create_engine, create_session_factory, create_tables
from service.gemini import LLMService
from service.models import Company, Payment
from service.parsing import HtmlParser
from service.repository import CompanyRepository, PaymentRepository
from service.schemas import DisclosureEventItem

logger = logging.getLogger(__name__)

app = FastAPI()

llm = LLMService()
proxy_rotator = ProxyRotator(settings.proxy_urls)
client = DisclosureClient()
parser = HtmlParser()

engine = create_engine(settings.database_url)
session_factory = create_session_factory(engine)


async def get_session() -> AsyncGenerator[AsyncSession]:
    """Зависимость FastAPI: одна сессия и одна транзакция на запрос.

    Commit — при успешном завершении блока, rollback — при исключении.
    Репозитории больше не создаются на уровне модуля (как было раньше,
    без session), а получают сессию текущего запроса через DI.
    """
    async with session_factory() as session:
        async with session.begin():
            yield session


@app.post("/pars-payment")
async def tasks(
    payload: DisclosureEventItem,
    session: AsyncSession = Depends(get_session),
) -> dict[str, bool]:
    """Обработчик /pars-payment."""
    event_url = "https://e-disclosure.ru/portal/event.aspx?EventId=" + payload.pseudo_guid

    proxy = proxy_rotator.next_proxy()
    response = await client.get_page(url=event_url, proxy_url=proxy)
    await create_tables(engine)
    text = None
    if isinstance(response, str):
        text = parser.parse_event(response)

    logger.info("request: %s", payload)

    result = None
    if text:
        result = await llm.pars_payment(text)

    print(result)
    if result:
        company_repo = CompanyRepository(session)
        payment_repo = PaymentRepository(session)

        companies_cache: dict[str, Company] = {}
        payments_to_save: list[Payment] = []

        for item in result.SecuritiesPayments:
            inn = item.issuer.inn

            if inn not in companies_cache:
                companies_cache[inn] = await company_repo.upsert_from_llm(item.issuer)

            company = companies_cache[inn]
            payment = payment_repo.build_from_llm(item, company_id=company.id)
            payments_to_save.append(payment)

        await payment_repo.save_many(payments_to_save)

    logger.info("response: %s", result)
    return {"ok": True}
